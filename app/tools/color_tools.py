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
"""Color correction tools for the marketing media agent.

This module exposes two ADK tools:

* :func:`color_correct_image` applies brand-guideline color correction and
  adjustment to the user's most recently uploaded image using
  ``gemini-3.1-flash-image`` in the ``global`` location, optionally grounded on a
  reference image pulled from the (read-only) brand-assets bucket. The corrected
  result is uploaded privately to the outputs bucket under the
  ``{username}/{date}/`` convention and an authenticated link is returned.
* :func:`list_brand_assets` lists objects in the read-only brand bucket so the
  agent (or a human) can see which grounding assets are available.

The brand bucket is treated as strictly READ-ONLY: this module only ever lists
and downloads from it, never writes.
"""

import logging

from google.adk.tools import ToolContext
from google.genai import types

from app.shared.config import genai_client, settings
from app.shared.context import (
    get_latest_upload,
    get_request_date,
    get_username,
)
from app.shared.gcs import download_bytes, list_objects, upload_bytes
from app.shared.identity import compact_timestamp_utc
from app.shared.naming import (
    artifact_filename,
    authenticated_url,
    gs_uri,
    object_path,
    slugify,
    source_stem,
)

logger = logging.getLogger(__name__)

_OUTPUT_CONTENT_TYPE = "image/png"

#: Object-name suffixes treated as brand reference images for grounding.
_IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif")

#: Mapping from a brand-asset extension to its MIME type for the grounding Part.
_MIME_BY_SUFFIX = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


def list_brand_assets() -> dict:
    """List objects in the (read-only) brand bucket for grounding.

    The brand-assets bucket holds shared grounding data (brand logos, color
    palettes, fonts) in a flat layout. This tool only reads from it.

    Returns:
        A dict ``{"assets": [names...]}`` listing the brand object names. If the
        brand bucket is not configured or cannot be listed, the dict also
        carries a ``status``/``message`` describing the situation.
    """
    bucket = settings.brand_bucket
    if not bucket:
        return {
            "status": "error",
            "message": "No brand-assets bucket is configured.",
            "assets": [],
        }

    try:
        names = list_objects(bucket)
    except Exception as exc:
        logger.exception("Failed to list brand assets in bucket %s", bucket)
        return {
            "status": "error",
            "message": f"Could not list brand assets: {exc}",
            "assets": [],
        }

    # Exclude "directory placeholder" objects that end with a slash.
    assets = [name for name in names if name and not name.endswith("/")]
    return {"status": "success", "assets": assets}


def _select_brand_reference() -> tuple[bytes, str] | None:
    """Download the first usable brand reference image for grounding.

    Scans the read-only brand bucket for the first image-typed object and
    downloads its bytes. Any failure (no bucket, no images, download error) is
    treated as "no grounding available" and returns ``None`` so color correction
    can still proceed without a reference.

    Returns:
        A ``(image_bytes, mime_type)`` tuple for the selected reference image,
        or ``None`` when no brand reference could be obtained.
    """
    bucket = settings.brand_bucket
    if not bucket:
        return None

    try:
        names = list_objects(bucket)
    except Exception:
        logger.exception("Failed to list brand bucket %s for grounding", bucket)
        return None

    for name in names:
        if not name or name.endswith("/"):
            continue
        lowered = name.lower()
        if not lowered.endswith(_IMAGE_SUFFIXES):
            continue
        suffix = lowered[lowered.rfind(".") :]
        mime = _MIME_BY_SUFFIX.get(suffix)
        if mime is None:
            continue
        try:
            data = download_bytes(gs_uri(bucket, name))
        except Exception:
            logger.exception("Failed to download brand asset %s", name)
            continue
        if data:
            return data, mime
    return None


def _correction_prompt(instructions: str, grounded: bool) -> str:
    """Build the color-correction edit prompt.

    Args:
        instructions: The user's color-correction instructions (e.g. "match our
            brand teal and warm up the highlights").
        grounded: Whether a brand reference image is included as an additional
            grounding Part in the request.

    Returns:
        A natural-language prompt instructing the model to recolor the image.
    """
    instruction_text = instructions.strip() or (
        "Correct the colors to align with the brand guidelines."
    )
    grounding_clause = (
        " A brand reference image is provided as additional context: match its "
        "color palette, tone, and overall look as closely as possible while "
        "keeping this image's own composition and subject."
        if grounded
        else ""
    )
    return (
        "Apply professional, brand-consistent color correction to this image. "
        "Adjust color balance, saturation, contrast, and tone to follow the "
        "guidance below, while preserving the original composition, subject, "
        "framing, and fine detail. Do not add, remove, crop, or reposition any "
        "content; only adjust color and tone. "
        f"Color guidance: {instruction_text}.{grounding_clause}"
    )


def _extract_image_bytes(response: types.GenerateContentResponse) -> bytes | None:
    """Extract the first inline image payload from a generate_content response.

    Args:
        response: The response returned by ``client.models.generate_content``.

    Returns:
        The raw image bytes if present, otherwise ``None``.
    """
    candidates = response.candidates or []
    for candidate in candidates:
        content = candidate.content
        if content is None:
            continue
        for part in content.parts or []:
            inline = part.inline_data
            if inline is not None and inline.data:
                return inline.data
    return None


def color_correct_image(
    instructions: str,
    intent: str,
    tool_context: ToolContext,
) -> dict:
    """Apply brand-guideline color correction to the latest uploaded image.

    Apply brand-guideline color correction / adjustment to the uploaded image
    using gemini-3.1-flash-image, optionally grounded on brand assets from the
    brand bucket. Store the result under {username}/{date}/ in outputs; return an
    authenticated link.

    Args:
        instructions: The user's color-correction instructions (e.g. "match our
            brand teal and warm up the highlights"), used to build the edit
            prompt.
        intent: A short, natural-language description of the user's intent, used
            to derive a human-readable artifact slug.
        tool_context: The ADK tool context carrying session state (username,
            request date, and recorded uploads).

    Returns:
        On success, a dict with keys ``status``, ``image_url``, ``image_gs_uri``,
        and ``grounded`` (whether a brand reference was used). If no upload is
        available or correction fails, a dict with ``status="error"`` and a
        human-readable ``message``.
    """
    upload = get_latest_upload(tool_context)
    if upload is None:
        return {
            "status": "error",
            "message": (
                "No uploaded image found. Please upload an image before "
                "requesting color correction."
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
                "The most recent upload is not an image, so color correction "
                "cannot be applied."
            ),
        }

    try:
        source_bytes = download_bytes(source_gs_uri)
    except Exception as exc:
        logger.exception("Failed to download source image: %s", source_gs_uri)
        return {
            "status": "error",
            "message": f"Could not read the uploaded image: {exc}",
        }

    # Optionally pull a brand reference image from the read-only brand bucket.
    reference = _select_brand_reference()
    grounded = reference is not None

    contents: list = [types.Part.from_bytes(data=source_bytes, mime_type=source_mime)]
    if reference is not None:
        ref_bytes, ref_mime = reference
        contents.append(types.Part.from_bytes(data=ref_bytes, mime_type=ref_mime))
    contents.append(_correction_prompt(instructions, grounded))

    client = genai_client()
    try:
        response = client.models.generate_content(
            model=settings.image_model,
            contents=contents,
            config=types.GenerateContentConfig(
                response_modalities=["IMAGE"],
            ),
        )
    except Exception as exc:
        logger.exception("Color correction generation failed")
        return {
            "status": "error",
            "message": f"Color correction failed: {exc}",
        }

    out_bytes = _extract_image_bytes(response)
    if not out_bytes:
        return {
            "status": "error",
            "message": (
                "Color correction completed but no image was returned. Please "
                "try again."
            ),
        }

    username = get_username(tool_context)
    date = get_request_date(tool_context)
    stem = upload.get("source_stem") or source_stem(upload.get("filename"))
    base_slug = slugify(intent, max_len=40) or "color-correction"
    timestamp = compact_timestamp_utc()
    bucket = settings.outputs_bucket

    filename = artifact_filename(
        slug=f"{base_slug}-color-corrected",
        source=stem,
        ext="png",
        timestamp=timestamp,
    )
    path = object_path(username, date, filename)

    try:
        image_gs_uri = upload_bytes(
            bucket,
            path,
            out_bytes,
            content_type=_OUTPUT_CONTENT_TYPE,
        )
    except Exception as exc:
        logger.exception("Failed to upload corrected image %s", path)
        return {
            "status": "error",
            "message": (
                f"The image was color-corrected but the upload failed: {exc}"
            ),
        }

    return {
        "status": "success",
        "image_url": authenticated_url(bucket, path),
        "image_gs_uri": image_gs_uri,
        "grounded": grounded,
    }
