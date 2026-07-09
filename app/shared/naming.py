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

"""Artifact naming and GCS path/URI construction ({username}/{date} paths, descriptive filenames)."""

from __future__ import annotations

import re
from pathlib import Path

from app.shared.identity import compact_timestamp_utc

_SLUG_DISALLOWED = re.compile(r"[^a-z0-9._-]")
_SLUG_COLLAPSE = re.compile(r"-{2,}")

_EXTENSION_BY_MIME = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "video/mp4": "mp4",
    "text/html": "html",
    "text/plain": "txt",
    "application/json": "json",
}


def slugify(text: str, max_len: int = 40) -> str:
    """Convert arbitrary text into a clean kebab-case slug.

    Lowercases, replaces any character outside ``[a-z0-9._-]`` with ``-``,
    collapses runs of ``-`` into a single ``-``, trims leading/trailing
    ``-._`` characters, and truncates to ``max_len``.

    Args:
        text: The source text to slugify.
        max_len: Maximum length of the resulting slug.

    Returns:
        The slugified string (may be empty if the input has no usable chars).
    """
    lowered = (text or "").strip().lower()
    replaced = _SLUG_DISALLOWED.sub("-", lowered)
    collapsed = _SLUG_COLLAPSE.sub("-", replaced)
    trimmed = collapsed.strip("-._")
    return trimmed[:max_len].strip("-._")


def source_stem(original_filename: str | None) -> str | None:
    """Derive a slugified source stem from an original upload filename.

    Args:
        original_filename: The original uploaded file name, or ``None``.

    Returns:
        The slug of the filename stem, or ``None`` when the input is falsy.
    """
    if not original_filename:
        return None

    stem = Path(original_filename).stem
    slug = slugify(stem)
    return slug or None


def artifact_filename(
    slug: str,
    source: str | None = None,
    ext: str = "png",
    timestamp: str | None = None,
) -> str:
    """Build a descriptive artifact filename.

    Pattern: ``<slug>[_<source>]_<timestamp>.<ext>``. Every segment is
    sanitized and lowercased.

    Args:
        slug: Short kebab-case description derived from the user's intent.
        source: Optional source stem (e.g. uploaded file stem). Omitted if falsy.
        ext: File extension (without the dot).
        timestamp: Optional compact UTC timestamp; generated if not provided.

    Returns:
        The composed, sanitized filename.

    Example:
        ``"summer-promo_logo-resized_20260622T141503.png"``.
    """
    slug_part = slugify(slug)
    ts = (timestamp or compact_timestamp_utc()).strip()
    ext_part = slugify(ext) or "bin"

    name = slug_part
    if source:
        source_part = slugify(source)
        if source_part:
            name = f"{name}_{source_part}"
    return f"{name}_{ts}.{ext_part}"


def object_path(username: str, date: str, filename: str) -> str:
    """Build the GCS object path ``{username}/{date}/{filename}``.

    Args:
        username: Sanitized username.
        date: ISO-8601 request date.
        filename: Artifact filename.

    Returns:
        The relative object path inside a bucket.
    """
    return f"{username}/{date}/{filename}"


def gs_uri(bucket: str, path: str) -> str:
    """Build a ``gs://bucket/path`` URI.

    Args:
        bucket: Bucket name (no scheme).
        path: Object path inside the bucket.

    Returns:
        The fully-qualified ``gs://`` URI.
    """
    return f"gs://{bucket}/{path}"


def authenticated_url(bucket: str, path: str) -> str:
    """Build the authenticated (sign-in) console URL for a private object.

    Args:
        bucket: Bucket name (no scheme).
        path: Object path inside the bucket.

    Returns:
        A ``https://storage.cloud.google.com/...`` URL that loads with the
        viewer's Google sign-in session.
    """
    return f"https://storage.cloud.google.com/{bucket}/{path}"


def guess_extension(mime_type: str) -> str:
    """Map a MIME type to a file extension.

    Args:
        mime_type: A MIME type such as ``"image/png"``.

    Returns:
        The matching extension (no dot), or ``"bin"`` when unknown.
    """
    if not mime_type:
        return "bin"
    return _EXTENSION_BY_MIME.get(mime_type.split(";", 1)[0].strip().lower(), "bin")
