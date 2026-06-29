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

"""Dynamic enumeration of image aspect ratios supported by the genai SDK.

The supported aspect-ratio set is NOT hardcoded; it is parsed from the
``types.ImageConfig.aspect_ratio`` field description so coverage stays in sync as
the SDK evolves (PRD §3). A static fallback is used if parsing yields nothing.
"""

from __future__ import annotations

import re

#: Static fallback used only when the SDK field description cannot be parsed.
_FALLBACK = ["1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9", "21:9"]

_RATIO_PATTERN = re.compile(r"\b\d{1,2}:\d{1,2}\b")


def supported_aspect_ratios() -> list[str]:
    """Return the aspect ratios accepted by ``types.ImageConfig.aspect_ratio``.

    Parses the ratios out of the SDK field's ``.description``, preserving order
    and removing duplicates. Falls back to a static list if parsing fails.

    Returns:
        A list of aspect-ratio strings such as ``["1:1", "16:9", ...]``.
    """
    try:
        from google.genai import types

        description = types.ImageConfig.model_fields["aspect_ratio"].description or ""
    except Exception:
        return list(_FALLBACK)

    seen: set[str] = set()
    ratios: list[str] = []
    for match in _RATIO_PATTERN.findall(description):
        if match not in seen:
            seen.add(match)
            ratios.append(match)

    return ratios or list(_FALLBACK)
