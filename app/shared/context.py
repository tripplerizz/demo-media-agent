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

"""Session-state bridge between the orchestrator callback and worker tools.

State keys:
    ``username`` (str): sanitized requesting-user local-part.
    ``request_date`` (str): ISO-8601 UTC request date.
    ``uploads`` (list[dict]): each ``{"gcs_uri": str, "source_stem": str | None,
        "mime_type": str, "filename": str}``.

State is accessed via the dict-like ``callback_context.state`` /
``tool_context.state`` provided by ADK.
"""

from __future__ import annotations

from typing import Any

from app.shared.identity import request_date_utc, sanitize_username


def set_identity_context(
    callback_context: Any,
    identity: str | None,
) -> tuple[str, str]:
    """Seed the username and request date into session state (idempotent).

    Sets ``state["username"]`` to the sanitized identity and
    ``state["request_date"]`` to the current UTC date, each only if not already
    present, so identity is stable across turns within a session.

    Args:
        callback_context: The ADK callback context exposing ``.state``.
        identity: The raw requesting identity (e.g. email), or ``None``.

    Returns:
        A ``(username, request_date)`` tuple reflecting the resolved values.
    """
    state = callback_context.state

    username = state.get("username")
    if not username:
        username = sanitize_username(identity)
        state["username"] = username

    date = state.get("request_date")
    if not date:
        date = request_date_utc()
        state["request_date"] = date

    return username, date


def record_upload(
    callback_context: Any,
    gcs_uri: str,
    source_stem: str | None,
    mime_type: str,
    filename: str,
) -> None:
    """Append an upload record to ``state["uploads"]``.

    A fresh list is assigned back to state so ADK change-tracking observes the
    mutation.

    Args:
        callback_context: The ADK callback context exposing ``.state``.
        gcs_uri: The ``gs://`` URI where the original upload was stored.
        source_stem: Slugified stem of the original filename, or ``None``.
        mime_type: MIME type of the uploaded file.
        filename: The stored object filename.
    """
    state = callback_context.state
    uploads = list(state.get("uploads") or [])
    uploads.append(
        {
            "gcs_uri": gcs_uri,
            "source_stem": source_stem,
            "mime_type": mime_type,
            "filename": filename,
        }
    )
    state["uploads"] = uploads


def get_username(tool_context: Any) -> str:
    """Return the sanitized username from state, defaulting to ``"anonymous"``.

    Args:
        tool_context: The ADK tool/callback context exposing ``.state``.

    Returns:
        The username string.
    """
    return tool_context.state.get("username", "anonymous")


def get_request_date(tool_context: Any) -> str:
    """Return the request date from state, defaulting to today's UTC date.

    Args:
        tool_context: The ADK tool/callback context exposing ``.state``.

    Returns:
        The ISO-8601 request date string.
    """
    return tool_context.state.get("request_date") or request_date_utc()


def get_latest_upload(tool_context: Any) -> dict | None:
    """Return the most recently recorded upload, or ``None`` if there are none.

    Args:
        tool_context: The ADK tool/callback context exposing ``.state``.

    Returns:
        The latest upload record dict, or ``None``.
    """
    uploads = tool_context.state.get("uploads") or []
    return uploads[-1] if uploads else None
