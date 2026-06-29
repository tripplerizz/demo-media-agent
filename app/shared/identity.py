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

"""Identity sanitization and UTC timestamp helpers for storage path building."""

from __future__ import annotations

import re
from datetime import UTC, datetime

_USERNAME_DISALLOWED = re.compile(r"[^a-z0-9._-]")


def sanitize_username(identity: str | None) -> str:
    """Sanitize a user identity into a filesystem/GCS-safe local-part.

    Takes the local-part before any ``@``, lowercases it, replaces any character
    outside ``[a-z0-9._-]`` with ``-``, strips surrounding whitespace, and
    truncates to 64 characters.

    Args:
        identity: A raw identity such as an email address, or ``None``.

    Returns:
        The sanitized username, or ``"anonymous"`` when the input is empty/None.

    Example:
        ``"Jane.Doe@corp.com"`` -> ``"jane.doe"``.
    """
    if not identity:
        return "anonymous"

    local_part = identity.split("@", 1)[0].strip().lower()
    sanitized = _USERNAME_DISALLOWED.sub("-", local_part).strip()
    sanitized = sanitized[:64]
    return sanitized or "anonymous"


def request_date_utc() -> str:
    """Return the current UTC date as an ISO-8601 ``YYYY-MM-DD`` string."""
    return datetime.now(UTC).strftime("%Y-%m-%d")


def compact_timestamp_utc() -> str:
    """Return a compact UTC timestamp as ``YYYYMMDDThhmmss``."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
