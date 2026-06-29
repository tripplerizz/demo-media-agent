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

"""Google Cloud Storage helpers: upload, download, list, and signed URLs.

All clients are constructed lazily and cached so importing this module performs
no network or credential work.
"""

from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
from typing import TYPE_CHECKING

from app.shared.naming import gs_uri

if TYPE_CHECKING:
    from google.cloud import storage


@lru_cache(maxsize=1)
def storage_client() -> storage.Client:
    """Return a cached Cloud Storage client.

    Constructed lazily (call at request time, never at import time).

    Returns:
        A ``google.cloud.storage.Client``.
    """
    from google.cloud import storage

    return storage.Client()


def _parse_gcs_uri(uri: str) -> tuple[str, str]:
    """Split a ``gs://bucket/object`` URI into ``(bucket, object_name)``.

    Args:
        uri: A ``gs://`` URI.

    Returns:
        A ``(bucket, object_name)`` tuple.

    Raises:
        ValueError: If the URI is not a valid ``gs://bucket/object`` URI.
    """
    if not uri or not uri.startswith("gs://"):
        raise ValueError(f"Not a gs:// URI: {uri!r}")

    remainder = uri[len("gs://") :]
    bucket, _, object_name = remainder.partition("/")
    if not bucket or not object_name:
        raise ValueError(f"Malformed gs:// URI (need bucket and object): {uri!r}")
    return bucket, object_name


def upload_bytes(bucket: str, path: str, data: bytes, content_type: str) -> str:
    """Upload raw bytes to a GCS object.

    Args:
        bucket: Destination bucket name.
        path: Destination object path inside the bucket.
        data: The bytes to upload.
        content_type: MIME type for the stored object.

    Returns:
        The ``gs://bucket/path`` URI of the uploaded object.
    """
    blob = storage_client().bucket(bucket).blob(path)
    blob.upload_from_string(data, content_type=content_type)
    return gs_uri(bucket, path)


def upload_text(
    bucket: str,
    path: str,
    text: str,
    content_type: str = "text/html; charset=utf-8",
) -> str:
    """Upload a text string to a GCS object.

    Args:
        bucket: Destination bucket name.
        path: Destination object path inside the bucket.
        text: The text content to upload.
        content_type: MIME type for the stored object (default HTML).

    Returns:
        The ``gs://bucket/path`` URI of the uploaded object.
    """
    blob = storage_client().bucket(bucket).blob(path)
    blob.upload_from_string(text, content_type=content_type)
    return gs_uri(bucket, path)


def download_bytes(gcs_uri: str) -> bytes:
    """Download an object's bytes given its ``gs://`` URI.

    Args:
        gcs_uri: A ``gs://bucket/object`` URI.

    Returns:
        The object's raw bytes.
    """
    bucket, object_name = _parse_gcs_uri(gcs_uri)
    blob = storage_client().bucket(bucket).blob(object_name)
    return blob.download_as_bytes()


def list_objects(bucket: str, prefix: str = "") -> list[str]:
    """List object names in a bucket, optionally filtered by prefix.

    Args:
        bucket: Bucket name to list.
        prefix: Optional object-name prefix filter.

    Returns:
        A list of object names (not URIs).
    """
    blobs = storage_client().list_blobs(bucket, prefix=prefix)
    return [blob.name for blob in blobs]


def signed_url_v4(
    bucket: str,
    path: str,
    minutes: int = 60,
    method: str = "GET",
) -> str:
    """Mint a short-lived V4 signed URL for a private object.

    Useful for sharing with principals outside the viewer group or for no-sign-in
    downloads (PRD §7.4 optional external sharing).

    Args:
        bucket: Bucket name.
        path: Object path inside the bucket.
        minutes: Validity window in minutes.
        method: HTTP method the URL authorizes (e.g. ``"GET"``).

    Returns:
        A V4 signed URL string.
    """
    blob = storage_client().bucket(bucket).blob(path)
    return blob.generate_signed_url(
        version="v4",
        expiration=timedelta(minutes=minutes),
        method=method,
    )
