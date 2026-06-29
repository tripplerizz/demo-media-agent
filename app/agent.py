# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Main Orchestrator agent for the Marketing Media Agentic System.

This module wires the root orchestrator agent together with its three worker
sub-agents (image manipulation, video processing, color correction) and a
``before_model_callback`` that, on every model turn:

1. Resolves and sanitizes the requesting user's identity from the session and
   seeds it (plus the UTC request date) into session state.
2. Captures any media uploaded in the latest user message -- both native ADK
   ``inline_data`` parts and Gemini Enterprise
   ``start_of_user_uploaded_file: <name>`` text markers (resolved via
   ``load_artifact``) -- persists each ORIGINAL file to the uploads bucket under
   the ``{username}/{date}/`` convention, records it in session state for the
   worker tools, and replaces the inline/marker part with a compact text marker
   so the model is aware of the upload without re-ingesting the raw bytes.

Uploads are stored at most once: a part is only persisted when it carries new
inline data (or an unresolved marker) on the current turn, so replayed history
on later turns is not re-stored.
"""

from __future__ import annotations

import logging
import mimetypes
import re

from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.models.llm_request import LlmRequest
from google.genai import types

from app.shared import gcs, naming
from app.shared.config import settings
from app.shared.context import record_upload, set_identity_context
from app.sub_agents.color_agent import color_correction_agent as color_agent
from app.sub_agents.image_agent import image_agent
from app.sub_agents.video_agent import video_processing_agent as video_agent

logger = logging.getLogger(__name__)

#: Gemini Enterprise emits an upload as a text part of the form
#: ``<start_of_user_uploaded_file: NAME>`` (wrapped in angle brackets), where
#: ``NAME`` is the artifact filename to resolve via ``load_artifact``.
_GE_UPLOAD_MARKER_PREFIX = "start_of_user_uploaded_file:"


def _marker_artifact_name(text: str | None) -> str | None:
    """Extract the artifact filename from a GE upload marker.

    The marker is ``<start_of_user_uploaded_file: NAME>``. We split on the
    prefix, then take everything up to the closing ``>`` and strip whitespace and
    stray angle brackets, so the result matches the saved artifact name (e.g.
    ``dog.jpg``) rather than including the trailing delimiter (``dog.jpg>``),
    which would make ``load_artifact`` miss.

    Args:
        text: The candidate text part, or ``None``.

    Returns:
        The cleaned artifact filename, or ``None`` if no marker is present.
    """
    if not text or _GE_UPLOAD_MARKER_PREFIX not in text:
        return None
    tail = text.split(_GE_UPLOAD_MARKER_PREFIX, 1)[1]
    name = tail.split(">", 1)[0].strip().strip("<>").strip()
    return name or None


def _is_capturable_upload(mime_type: str | None) -> bool:
    """Return whether a MIME type is an image or video we should persist.

    Args:
        mime_type: The candidate MIME type, or ``None``.

    Returns:
        ``True`` for ``image/*`` and ``video/*`` types, else ``False``.
    """
    if not mime_type:
        return False
    primary = mime_type.split("/", 1)[0].strip().lower()
    return primary in {"image", "video"}


def _store_upload(
    callback_context: CallbackContext,
    username: str,
    date: str,
    data: bytes,
    mime_type: str,
    original_name: str | None,
) -> str:
    """Persist one original upload to the uploads bucket and record it in state.

    Args:
        callback_context: The ADK callback context (exposes ``.state``).
        username: Sanitized requesting username (path prefix).
        date: ISO-8601 UTC request date (path prefix).
        data: Raw bytes of the original uploaded file.
        mime_type: MIME type of the uploaded file.
        original_name: Original filename from upload metadata, if available.

    Returns:
        The ``gs://`` URI of the stored original.
    """
    stem = naming.source_stem(original_name)
    ext = naming.guess_extension(mime_type)
    filename = naming.artifact_filename(slug=stem or "upload", source=None, ext=ext)
    path = naming.object_path(username, date, filename)
    uri = gcs.upload_bytes(settings.uploads_bucket, path, data, mime_type)
    record_upload(
        callback_context,
        gcs_uri=uri,
        source_stem=stem,
        mime_type=mime_type,
        filename=filename,
    )
    return uri


def _upload_marker_text(uri: str, stem: str | None, mime_type: str) -> str:
    """Build the text marker that replaces a captured upload part.

    Args:
        uri: The ``gs://`` URI of the stored original.
        stem: Slugified source stem, or ``None``.
        mime_type: MIME type of the uploaded file.

    Returns:
        A single-line marker string for the model.
    """
    return f"[user_upload | gs_uri: {uri} | source: {stem} | type: {mime_type}]"


def _latest_user_content(llm_request: LlmRequest) -> types.Content | None:
    """Return the most recent user-role content in the request, if any.

    Args:
        llm_request: The outgoing LLM request.

    Returns:
        The last ``user`` content, or ``None`` when none is present.
    """
    for content in reversed(llm_request.contents or []):
        if getattr(content, "role", None) == "user":
            return content
    return None


async def _capture_inline_part(
    callback_context: CallbackContext,
    part: types.Part,
    username: str,
    date: str,
) -> tuple[str, str, str] | None:
    """Persist a native ADK ``inline_data`` upload part.

    Args:
        callback_context: The ADK callback context.
        part: A content part that may carry ``inline_data``.
        username: Sanitized username (path prefix).
        date: ISO-8601 UTC request date (path prefix).

    Returns:
        A tuple of (replacement_marker, gcs_uri, mime_type) if captured, else ``None``.
    """
    inline = getattr(part, "inline_data", None)
    if not inline or not getattr(inline, "data", None):
        return None

    mime_type = getattr(inline, "mime_type", None) or ""
    if not _is_capturable_upload(mime_type):
        return None

    original_name = getattr(inline, "display_name", None)
    try:
        uri = _store_upload(
            callback_context,
            username,
            date,
            bytes(inline.data),
            mime_type,
            original_name,
        )
    except Exception:
        logger.exception("Failed to store inline upload to uploads bucket.")
        return None

    stem = naming.source_stem(original_name)
    marker = _upload_marker_text(uri, stem, mime_type)
    return marker, uri, mime_type


async def _capture_marker_part(
    callback_context: CallbackContext,
    part: types.Part,
    username: str,
    date: str,
) -> tuple[str, str, str] | None:
    """Persist a Gemini Enterprise ``start_of_user_uploaded_file`` marker part.

    Resolves the referenced artifact via ``load_artifact`` to obtain its inline
    bytes, then stores the original.

    Args:
        callback_context: The ADK callback context.
        part: A text part that may carry the GE upload marker.
        username: Sanitized username (path prefix).
        date: ISO-8601 UTC request date (path prefix).

    Returns:
        A tuple of (replacement_marker, gcs_uri, mime_type) if captured, else ``None``.
    """
    artifact_name = _marker_artifact_name(getattr(part, "text", None))
    if artifact_name is None:
        return None

    try:
        artifact = await callback_context.load_artifact(filename=artifact_name)
    except Exception:
        logger.exception("Failed to load GE artifact %r.", artifact_name)
        return None

    inline = getattr(artifact, "inline_data", None) if artifact else None
    if not inline or not getattr(inline, "data", None):
        logger.warning(
            "GE artifact %r did not resolve to inline bytes (artifact=%s). The "
            "artifact service may not hold this upload — check it is GCS-backed.",
            artifact_name,
            "None" if artifact is None else "present-but-empty",
        )
        return None

    mime_type = getattr(inline, "mime_type", None) or ""
    if not _is_capturable_upload(mime_type):
        return None

    try:
        uri = _store_upload(
            callback_context,
            username,
            date,
            bytes(inline.data),
            mime_type,
            artifact_name,
        )
    except Exception:
        logger.exception("Failed to store GE upload to uploads bucket.")
        return None

    stem = naming.source_stem(artifact_name)
    marker = _upload_marker_text(uri, stem, mime_type)
    return marker, uri, mime_type



_GCS_URL_PATTERN = re.compile(
    r'(?:https?://storage\.cloud\.google\.com/([^/]+)/([^\s?#"\'>\)]+)|'
    r'https?://storage\.googleapis\.com/([^/]+)/([^\s?#"\'>\)]+)|'
    r'gs://([^/]+)/([^\s?#"\'>\)]+))'
)


def _capture_pasted_urls(
    callback_context: CallbackContext,
    text: str,
) -> tuple[str, int]:
    """Find GCS URLs or gs:// URIs in text, register them as uploads, and replace with markers.

    Args:
        callback_context: The ADK callback context.
        text: The user text to parse.

    Returns:
        A tuple of (rewritten_text, number_of_captured_urls).
    """
    if not text:
        return text, 0

    captured_count = 0
    rewritten_text = text

    # Find all matches
    matches = list(_GCS_URL_PATTERN.finditer(text))
    # Process from last to first so indices don't shift when replacing
    for match in reversed(matches):
        if match.group(1) and match.group(2):
            bucket, path = match.group(1), match.group(2)
        elif match.group(3) and match.group(4):
            bucket, path = match.group(3), match.group(4)
        elif match.group(5) and match.group(6):
            bucket, path = match.group(5), match.group(6)
        else:
            continue

        filename = path.split("/")[-1]
        mime_type, _ = mimetypes.guess_type(filename)
        if not mime_type or not mime_type.startswith("image/"):
            continue

        gcs_uri = f"gs://{bucket}/{path}"
        stem = naming.source_stem(filename)

        record_upload(
            callback_context,
            gcs_uri=gcs_uri,
            source_stem=stem,
            mime_type=mime_type,
            filename=filename,
        )

        marker = _upload_marker_text(gcs_uri, stem, mime_type)
        start, end = match.span()
        rewritten_text = rewritten_text[:start] + marker + rewritten_text[end:]
        captured_count += 1

    return rewritten_text, captured_count


async def prepare_request(
    callback_context: CallbackContext,
    llm_request: LlmRequest,
) -> None:
    """Resolve identity and capture uploads before each model call.

    Seeds the sanitized username and UTC date into session state, then walks the
    latest user message capturing every new upload (ADK inline data and GE upload
    markers). Each captured original is persisted to the uploads bucket and its
    part is rewritten to a compact text marker. Already-stored history is left
    untouched, so replayed turns do not re-store uploads.

    Args:
        callback_context: The ADK callback context for this model turn.
        llm_request: The outgoing LLM request whose contents may be rewritten.

    Returns:
        ``None``. This callback mutates ``llm_request`` and session state in
        place rather than short-circuiting the model call.
    """
    user_id = None
    try:
        user_id = callback_context._invocation_context.session.user_id
    except Exception:
        logger.debug("Could not resolve session user_id; using anonymous.")

    username, date = set_identity_context(callback_context, user_id)

    content = _latest_user_content(llm_request)
    if content is None or not getattr(content, "parts", None):
        logger.info("prepare_request: no user content/parts to inspect.")
        return

    # Diagnostic: summarize the shape of the latest user message so we can see how
    # uploads are actually delivered (native inline_data vs GE upload marker) and
    # whether each part was captured. Logs metadata only — never raw bytes or full
    # user text.
    shapes: list[str] = []
    for part in content.parts:
        inline = getattr(part, "inline_data", None)
        text = getattr(part, "text", None)
        if inline is not None and getattr(inline, "data", None):
            shapes.append(f"inline_data(mime={getattr(inline, 'mime_type', None)})")
        elif text and _GE_UPLOAD_MARKER_PREFIX in text:
            shapes.append(f"ge_marker(artifact={_marker_artifact_name(text)!r})")
        elif text is not None:
            shapes.append("text")
        else:
            shapes.append("other")
    logger.info("prepare_request: %d part(s): %s", len(content.parts), shapes)

    new_parts: list[types.Part] = []
    captured = 0
    for part in content.parts:
        capture_result = await _capture_inline_part(callback_context, part, username, date)
        if capture_result is None:
            capture_result = await _capture_marker_part(callback_context, part, username, date)
        if capture_result is not None:
            marker, uri, mime_type = capture_result
            captured += 1
            new_parts.append(types.Part(text=marker))
            new_parts.append(
                types.Part(
                    file_data=types.FileData(
                        file_uri=uri,
                        mime_type=mime_type,
                    )
                )
            )
        else:
            text_val = getattr(part, "text", None)
            if text_val is not None:
                rewritten, count = _capture_pasted_urls(callback_context, text_val)
                if count > 0:
                    captured += count
                    new_parts.append(types.Part(text=rewritten))
                else:
                    new_parts.append(part)
            else:
                new_parts.append(part)

    content.parts = new_parts
    logger.info(
        "prepare_request: captured %d upload(s) to uploads bucket for user %r.",
        captured,
        username,
    )


ORCH_INSTRUCTION = """\
You are the Main Orchestrator for the Marketing Media Agentic System. You help \
marketing users process, edit, and generate marketing media (images and videos) \
grounded in their brand guidelines, through a conversational interface.

Your job is intent analysis and delegation. Inspect the user's request and route \
it to exactly one specialized worker agent by transferring to it:

- transfer to `image_manipulation_agent` for resizing, enhancing, or expanding \
  (outpainting) an uploaded image -- especially "fit this to every aspect ratio" \
  or "make versions for different placements". It produces all SDK-supported \
  aspect-ratio variants and a shareable result gallery.
- transfer to `video_processing_agent` to turn an uploaded starting image into a \
  short video. This agent collaborates with the user to craft and refine the \
  generation prompt before producing the video.
- transfer to `color_correction_agent` for brand-guideline color correction and \
  color adjustments, optionally grounded on brand assets.

Guidance:
- When a user uploads a file, acknowledge it naturally (e.g. "Got your image.") \
  before or while routing. Uploads are captured automatically; you do not store \
  them yourself.
- If the request is ambiguous, ask one brief clarifying question to pick the \
  right specialist; otherwise route directly.
- Never expose internal plumbing: do not print `gs://` URIs, bucket names, \
  artifact filenames, session or user IDs, or raw bytes. Share only the clean, \
  authenticated links the worker agents return, and ALWAYS format them as markdown \
  hyperlinks (e.g. `[link text](URL)`) instead of printing the whole raw URL.
- For anything outside media processing/generation, briefly explain what this \
  system does and invite a media request.
"""


for _sa in [image_agent, video_agent, color_agent]:
    _sa.parent_agent = None

root_agent = Agent(
    name="orchestrator",
    model=Gemini(
        model=settings.text_model,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=ORCH_INSTRUCTION,
    sub_agents=[image_agent, video_agent, color_agent],
    before_model_callback=prepare_request,
)

app = App(root_agent=root_agent, name="app")

__all__: list[str] = ["app", "prepare_request", "root_agent"]
