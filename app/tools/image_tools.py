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
"""Image manipulation tools for the marketing media agent.

This module exposes :func:`generate_aspect_ratio_variants`, the ADK tool that
resizes and outpaints the user's most recently uploaded image into every aspect
ratio supported by the image SDK (``gemini-3.1-flash-image`` in the ``global``
location). Each private variant and a self-contained HTML result gallery are
uploaded to the outputs bucket under the ``{username}/{date}/`` convention, and
authenticated links are returned to the agent.
"""

import logging

from google.adk.tools import ToolContext
from google.genai import types

from app.shared.aspect_ratios import supported_aspect_ratios
from app.shared.config import genai_client, settings
from app.shared.context import (
    get_latest_upload,
    get_request_date,
    get_username,
)
from app.shared.gallery import GalleryImage, build_gallery_html
from app.shared.gcs import download_bytes, upload_bytes, upload_text
from app.shared.identity import compact_timestamp_utc
from app.shared.naming import (
    artifact_filename,
    authenticated_url,
    guess_extension,
    object_path,
    slugify,
    source_stem,
)

logger = logging.getLogger(__name__)

_GALLERY_CONTENT_TYPE = "text/html; charset=utf-8"

#: Max length of a filename-safe ratio tag (e.g. ``16x9``). Used both to cap the
#: tag and to reserve room for it in the base slug so variants never collide.
_RATIO_TAG_MAX = 12


def _ratio_tag(aspect_ratio: str) -> str:
    """Convert an aspect ratio like ``16:9`` into a filename-safe tag ``16x9``.

    Args:
        aspect_ratio: An aspect ratio string such as ``"16:9"``.

    Returns:
        A sanitized, filename-safe tag (e.g. ``"16x9"``).
    """
    return slugify(aspect_ratio.replace(":", "x"), max_len=_RATIO_TAG_MAX)


def _outpaint_prompt(intent: str, aspect_ratio: str) -> str:
    """Build an outpaint/extend prompt for a target aspect ratio.

    Args:
        intent: The user's described task or intent for the resize.
        aspect_ratio: The target aspect ratio string (e.g. ``"16:9"``).

    Returns:
        A natural-language prompt instructing the model to outpaint the image.
    """
    intent_text = intent.strip() or "marketing image resize"

    # Map common aspect ratios to their ideal social media platform / use-case
    platforms = {
        "1:1": "Instagram (1:1 aspect ratio)",
        "16:9": "YouTube (16:9 widescreen format)",
        "9:16": "TikTok, Instagram Reels, or YouTube Shorts (9:16 vertical format)",
        "4:3": "Facebook (4:3 landscape format)",
        "3:4": "Pinterest or portrait Instagram (3:4 portrait format)",
        "3:2": "Classic landscape photographs (3:2 format)",
        "2:3": "Pinterest or vertical banner (2:3 format)",
        "21:9": "Ultra-wide cinematic headers (21:9 format)",
    }

    platform_desc = platforms.get(aspect_ratio, "general social media display")

    return (
        f"Resize and outpaint (extend) this image to fill a {aspect_ratio} aspect ratio. "
        f"The primary motive of this expansion is to make the image perfectly suitable for {platform_desc}. "
        "Your absolute top priority is to keep the original, main subject completely untouched, fully intact, "
        "centered, and uncropped. Do not distort, stretch, warp, or crop the main subject under any circumstance. "
        "When extending the background, be as realistic and high-fidelity as possible. "
        "Seamlessly generate new surrounding details that match the existing lighting, style, perspective, "
        "textures, and colors perfectly. The outpainted expansion must look incredibly realistic, high-fidelity, "
        "and indistinguishable from a genuine professional photograph. "
        f"Context for this resize: {intent_text}."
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


def generate_aspect_ratio_variants(intent: str, tool_context: ToolContext) -> dict:
    """Outpaint the latest upload into every supported aspect ratio.

    Resize & outpaint the user's most recently uploaded image into EVERY aspect
    ratio supported by the image SDK (gemini-3.1-flash-image, location=global),
    upload each private variant + a self-contained HTML gallery to the outputs
    bucket under {username}/{date}/, and return links.

    Args:
        intent: A short, natural-language description of the user's resize/outpaint
            intent, used to derive a human-readable artifact slug and to guide
            the generation prompt.
        tool_context: The ADK tool context carrying session state (username,
            request date, and recorded uploads).

    Returns:
        On success, a dict with keys ``status``, ``gallery_url``,
        ``gallery_gs_uri``, ``original_url``, ``ratios``, ``variants`` (each
        ``{"ratio", "url"}``), and ``count``. If no upload is available or no
        variants could be generated, a dict with ``status="error"`` and a
        human-readable ``message``.
    """
    upload = get_latest_upload(tool_context)
    if upload is None:
        return {
            "status": "error",
            "message": (
                "No uploaded image found. Please upload an image before "
                "requesting aspect-ratio variants."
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
                "The most recent upload is not an image, so aspect-ratio "
                "variants cannot be generated."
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

    username = get_username(tool_context)
    date = get_request_date(tool_context)
    stem = upload.get("source_stem") or source_stem(upload.get("filename"))
    # artifact_filename() re-slugifies the slug with a 40-char cap. If base_slug
    # is allowed to fill all 40 chars, appending "-<ratio_tag>" pushes the tag
    # past the cap and it gets truncated off -- making every aspect ratio collide
    # on ONE filename so the variants overwrite each other (all gallery tiles end
    # up pointing at the last-generated ratio). Reserve room so base + "-" +
    # ratio_tag (<= _RATIO_TAG_MAX) always fits and each ratio gets a distinct file.
    base_slug = slugify(intent, max_len=40 - 1 - _RATIO_TAG_MAX) or "image-resize"
    timestamp = compact_timestamp_utc()
    bucket = settings.outputs_bucket
    client = genai_client()

    ratios = supported_aspect_ratios()
    variants: list[dict] = []
    gallery_variants: list[GalleryImage] = []

    for aspect_ratio in ratios:
        try:
            response = client.models.generate_content(
                model=settings.image_model,
                contents=[
                    types.Part.from_bytes(
                        data=source_bytes, mime_type=source_mime
                    ),
                    _outpaint_prompt(intent, aspect_ratio),
                ],
                config=types.GenerateContentConfig(
                    response_modalities=["IMAGE"],
                    image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
                ),
            )
        except Exception:
            logger.exception(
                "Image generation failed for aspect ratio %s", aspect_ratio
            )
            continue

        out_bytes = _extract_image_bytes(response)
        if not out_bytes:
            logger.warning(
                "No image returned for aspect ratio %s", aspect_ratio
            )
            continue

        ratio_slug = f"{base_slug}-{_ratio_tag(aspect_ratio)}"
        filename = artifact_filename(
            slug=ratio_slug,
            source=stem,
            ext="png",
            timestamp=timestamp,
        )
        path = object_path(username, date, filename)
        try:
            upload_bytes(bucket, path, out_bytes, content_type="image/png")
        except Exception:
            logger.exception("Failed to upload variant %s", path)
            continue

        url = authenticated_url(bucket, path)
        variants.append({"ratio": aspect_ratio, "url": url})
        gallery_variants.append(
            GalleryImage(
                label=aspect_ratio,
                authenticated_url=url,
                gs_uri=f"gs://{bucket}/{path}",
            )
        )

    if not gallery_variants:
        return {
            "status": "error",
            "message": (
                "No aspect-ratio variants could be generated for the uploaded "
                "image. Please try again or upload a different image."
            ),
        }

    # Upload a copy of the original into the outputs bucket for the gallery.
    original_ext = guess_extension(source_mime)
    original_filename = artifact_filename(
        slug=f"{base_slug}-original",
        source=stem,
        ext=original_ext,
        timestamp=timestamp,
    )
    original_path = object_path(username, date, original_filename)
    try:
        upload_bytes(bucket, original_path, source_bytes, content_type=source_mime)
        original_url = authenticated_url(bucket, original_path)
    except Exception:
        logger.exception("Failed to upload original copy %s", original_path)
        original_path = None
        original_url = None

    original_image = GalleryImage(
        label="Original",
        authenticated_url=original_url or "",
        gs_uri=(f"gs://{bucket}/{original_path}" if original_path else source_gs_uri),
    )

    gallery_title = f"Aspect ratio variants — {base_slug.replace('-', ' ')}"
    gallery_html = build_gallery_html(
        title=gallery_title,
        original=original_image,
        variants=gallery_variants,
    )
    gallery_filename = artifact_filename(
        slug=f"gallery-{base_slug}",
        source=None,
        ext="html",
        timestamp=timestamp,
    )
    gallery_path = object_path(username, date, gallery_filename)
    try:
        gallery_gs_uri = upload_text(
            bucket,
            gallery_path,
            gallery_html,
            content_type=_GALLERY_CONTENT_TYPE,
        )
    except Exception as exc:
        logger.exception("Failed to upload gallery %s", gallery_path)
        return {
            "status": "error",
            "message": f"Variants were generated but the gallery upload failed: {exc}",
        }

    gallery_url = authenticated_url(bucket, gallery_path)

    return {
        "status": "success",
        "gallery_url": gallery_url,
        "gallery_gs_uri": gallery_gs_uri,
        "original_url": original_url,
        "ratios": [variant["ratio"] for variant in variants],
        "variants": variants,
        "count": len(variants),
    }
