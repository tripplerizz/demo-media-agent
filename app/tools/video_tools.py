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
"""Video generation tools for the marketing media agent.

This module exposes :func:`generate_video_from_image`, the ADK tool that turns
the user's most recently uploaded starting image plus a collaboratively crafted
prompt into a video using ``veo-3.1-generate-001`` in the ``global`` location.
The generated MP4 is uploaded privately to the outputs bucket under the
``{username}/{date}/`` convention and an authenticated link is returned.
"""

import logging
import time

from google.adk.tools import ToolContext
from google.genai import types

from app.shared.config import genai_client, settings
from app.shared.context import (
    get_latest_upload,
    get_request_date,
    get_username,
)
from app.shared.gcs import upload_bytes
from app.shared.identity import compact_timestamp_utc
from app.shared.naming import (
    artifact_filename,
    authenticated_url,
    object_path,
    slugify,
    source_stem,
)

logger = logging.getLogger(__name__)

_VIDEO_CONTENT_TYPE = "video/mp4"
_POLL_INTERVAL_SECONDS = 5
_MAX_POLL_SECONDS = 600


def _extract_video_bytes(operation: object) -> bytes | None:
    """Extract the first generated video's raw bytes from a finished operation.

    Args:
        operation: A completed ``generate_videos`` operation whose ``result``
            carries the generated videos.

    Returns:
        The MP4 bytes of the first generated video if present, otherwise
        ``None``.
    """
    result = getattr(operation, "result", None)
    if result is None:
        return None

    generated = getattr(result, "generated_videos", None) or []
    if not generated:
        return None

    video = getattr(generated[0], "video", None)
    if video is None:
        return None

    return getattr(video, "video_bytes", None)


def generate_video_from_image(
    prompt: str,
    intent: str,
    tool_context: ToolContext,
) -> dict:
    """Generate a video from the latest uploaded starting image and a prompt.

    Generate a video from the most recently uploaded starting image + the
    crafted prompt using veo-3.1-generate-001 (location=global). Store under
    {username}/{date}/ in the outputs bucket and return an authenticated link.

    Args:
        prompt: The collaboratively crafted, finalized generation prompt that
            describes the desired motion, mood, and content of the video.
        intent: A short, natural-language description of the user's intent, used
            to derive a human-readable artifact slug.
        tool_context: The ADK tool context carrying session state (username,
            request date, and recorded uploads).

    Returns:
        On success, a dict with keys ``status``, ``video_url``, and
        ``video_gs_uri``. If no upload is available or generation fails, a dict
        with ``status="error"`` and a human-readable ``message``.
    """
    upload = get_latest_upload(tool_context)
    if upload is None:
        return {
            "status": "error",
            "message": (
                "No uploaded starting image found. Please upload an image "
                "before requesting a video."
            ),
        }

    source_gs_uri = upload.get("gcs_uri")
    if not source_gs_uri:
        return {
            "status": "error",
            "message": "The most recent upload is missing a storage location.",
        }

    source_mime = upload.get("mime_type") or "image/png"
    if not source_mime.startswith("image/"):
        return {
            "status": "error",
            "message": (
                "The most recent upload is not an image, so it cannot be used "
                "as a starting image for video generation."
            ),
        }

    crafted_prompt = (prompt or "").strip()
    if not crafted_prompt:
        return {
            "status": "error",
            "message": (
                "A generation prompt is required. Craft a prompt with the user "
                "before generating the video."
            ),
        }

    client = genai_client()

    try:
        operation = client.models.generate_videos(
            model=settings.video_model,
            prompt=crafted_prompt,
            image=types.Image(
                gcs_uri=source_gs_uri,
                mime_type=source_mime,
            ),
            config=types.GenerateVideosConfig(
                number_of_videos=1,
                duration_seconds=8,
                generate_audio=True,
            ),
        )
    except Exception as exc:
        logger.exception("Failed to start video generation")
        return {
            "status": "error",
            "message": f"Could not start video generation: {exc}",
        }

    deadline = time.monotonic() + _MAX_POLL_SECONDS
    try:
        while not operation.done:
            if time.monotonic() > deadline:
                return {
                    "status": "error",
                    "message": (
                        "Video generation timed out. Please try again with a "
                        "simpler prompt or a different starting image."
                    ),
                }
            time.sleep(_POLL_INTERVAL_SECONDS)
            operation = client.operations.get(operation)
    except Exception as exc:
        logger.exception("Polling video generation operation failed")
        return {
            "status": "error",
            "message": f"Video generation failed while processing: {exc}",
        }

    video_bytes = _extract_video_bytes(operation)
    if not video_bytes:
        return {
            "status": "error",
            "message": (
                "Video generation completed but no video was returned. Please "
                "try again."
            ),
        }

    username = get_username(tool_context)
    date = get_request_date(tool_context)
    stem = upload.get("source_stem") or source_stem(upload.get("filename"))
    base_slug = slugify(intent, max_len=40) or "video"
    timestamp = compact_timestamp_utc()
    bucket = settings.outputs_bucket

    filename = artifact_filename(
        slug=base_slug,
        source=stem,
        ext="mp4",
        timestamp=timestamp,
    )
    path = object_path(username, date, filename)

    try:
        video_gs_uri = upload_bytes(
            bucket,
            path,
            video_bytes,
            content_type=_VIDEO_CONTENT_TYPE,
        )
    except Exception as exc:
        logger.exception("Failed to upload generated video %s", path)
        return {
            "status": "error",
            "message": f"The video was generated but the upload failed: {exc}",
        }

    return {
        "status": "success",
        "video_url": authenticated_url(bucket, path),
        "video_gs_uri": video_gs_uri,
    }
