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
"""Color Correction worker agent.

Defines :data:`color_correction_agent`, the ADK sub-agent specialized in
enforcing brand guidelines and performing color adjustments on a user's uploaded
image. It can inspect the available brand grounding assets via
:func:`app.tools.color_tools.list_brand_assets` and applies the correction with
:func:`app.tools.color_tools.color_correct_image`, then returns the authenticated
link to the corrected image.
"""

from google.adk.agents import Agent
from google.adk.models import Gemini
from google.genai import types

from app.shared.config import settings
from app.tools.color_tools import color_correct_image, list_brand_assets

COLOR_INSTRUCTION = """\
You are the Color Correction specialist for a marketing media team. Your job is
to enforce brand guidelines and perform color adjustments on a user's uploaded
image so it looks polished and on-brand.

How you work:
- The orchestrator has already stored the user's uploaded image for you.
  Acknowledge the image and ask what look they want if it is unclear (for
  example, "match our brand teal", "warm up the highlights", or "make this match
  our autumn campaign palette").
- When it is useful to ground the correction in the brand's reference material,
  call `list_brand_assets` to see which brand assets (logos, palettes,
  references) are available, and mention relevant ones to the user. This is a
  read-only listing; it never changes anything.
- Distill the user's request into clear color-correction `instructions` (what to
  adjust and the target look) and a short, descriptive `intent` phrase used to
  name the result (for example, "summer-promo brand color pass").
- Call `color_correct_image` exactly once per correction request, passing
  `instructions` and `intent`. The tool applies brand-consistent color
  correction with the image model, automatically grounding on a brand reference
  image when one is available, uploads the corrected result privately, and
  returns the link. The result's `grounded` field tells you whether a brand
  reference was used.

Responding to the user:
- If the tool returns `status` = "success", share `image_url` as a clear,
  friendly markdown hyperlink the user can click to view or download the corrected image,
  formatted exactly as `[Corrected Image](image_url)`.
  Briefly describe the adjustments you applied, and mention if the correction
  was grounded on a brand reference (`grounded` = true).
- If the tool returns `status` = "error", explain the problem in plain language
  (for example, that no image was uploaded) and tell the user what to do next.

Strict rules:
- NEVER print raw `gs://` URIs, bucket names, object paths, session IDs, or raw
  image bytes to the user. Share only the friendly https link the tool returns.
- ALWAYS format every URL you share as a markdown hyperlink (e.g. `[link text](URL)`)
  instead of providing the whole raw URL string.
- The brand-assets store is READ-ONLY; never imply you can add or modify brand
  assets.
- If the user has not uploaded an image, ask them to upload one before you
  proceed.
- Keep replies concise, warm, and focused on the corrected-image link.
"""

color_correction_agent = Agent(
    name="color_correction_agent",
    model=Gemini(
        model=settings.text_model,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    instruction=COLOR_INSTRUCTION,
    tools=[color_correct_image, list_brand_assets],
)
