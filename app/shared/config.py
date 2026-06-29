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

"""Runtime configuration: single source of truth for env vars and the genai client.

This module reads configuration from environment variables (set by Terraform's
Agent Engine ``env_vars``) and exposes a frozen :class:`Settings` singleton plus a
lazily-constructed, cached genai client. NO network calls or credential fetches
happen at import time; ``google.auth.default()`` is guarded so importing this
module can never raise.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from google import genai


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings sourced from environment variables.

    Attributes:
        project_id: GCP project ID used for Vertex AI and GCS.
        location: Vertex AI / Gemini location (default ``"global"``).
        uploads_bucket: Bucket for transient user-uploaded input files.
        brand_bucket: Read-only bucket holding brand grounding assets.
        outputs_bucket: Bucket for generated/modified output artifacts.
        image_model: Image edit/generate model id.
        video_model: Video generation model id.
        text_model: Text/orchestration Gemini model id.
    """

    project_id: str
    location: str
    uploads_bucket: str
    brand_bucket: str
    outputs_bucket: str
    image_model: str
    video_model: str
    text_model: str


def _resolve_project_id() -> str:
    """Resolve the GCP project id without raising at import time.

    Prefers the ``GOOGLE_CLOUD_PROJECT`` env var. Falls back to
    ``google.auth.default()`` guarded by try/except so that a missing
    credential environment never breaks import.

    Returns:
        The resolved project id, or an empty string if none is available.
    """
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT", "").strip()
    if project_id:
        return project_id

    try:
        import google.auth

        _, project_id = google.auth.default()
        return project_id or ""
    except Exception:
        return ""


def get_settings() -> Settings:
    """Build a :class:`Settings` instance by reading environment variables.

    Returns:
        A fully-populated, frozen :class:`Settings`.
    """
    return Settings(
        project_id=_resolve_project_id(),
        location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global").strip() or "global",
        uploads_bucket=os.environ.get("MEDIA_UPLOADS_BUCKET", "").strip(),
        brand_bucket=os.environ.get("MEDIA_BRAND_BUCKET", "").strip(),
        outputs_bucket=os.environ.get("MEDIA_OUTPUTS_BUCKET", "").strip(),
        image_model=os.environ.get("IMAGE_MODEL", "gemini-3.1-flash-image").strip(),
        video_model=os.environ.get("VIDEO_MODEL", "veo-3.1-generate-001").strip(),
        text_model=os.environ.get("GEMINI_TEXT_MODEL", "gemini-flash-latest").strip(),
    )


#: Module-level settings singleton, computed once at import from the environment.
settings: Settings = get_settings()


@lru_cache(maxsize=1)
def genai_client() -> genai.Client:
    """Return a cached Vertex AI genai client.

    Constructed lazily (call this only inside tools / at request time, never at
    import time) so importing this module performs no network or credential work.

    Returns:
        A ``genai.Client`` configured for Vertex AI in ``settings.location``.
    """
    from google import genai

    return genai.Client(
        vertexai=True,
        project=settings.project_id,
        location=settings.location,
    )
