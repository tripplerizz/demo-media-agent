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

"""Self-contained HTML result gallery for image aspect-ratio variants (PRD §7.4).

Renders a single ``.html`` document with ALL CSS + JavaScript inlined — no
external fonts, CSS frameworks, or CDN dependencies — because separate assets do
not load reliably when an HTML object is served from GCS behind authentication.
The page shows the original image plus every generated variant in a responsive
grid; each card offers a "Copy link" button (``navigator.clipboard``) and an
"Open / download" anchor for that image's authenticated GCS URL.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from html import escape


@dataclass
class GalleryImage:
    """One image to render as a card in the result gallery.

    Attributes:
        label: Human-readable label, e.g. ``"Original"`` or an aspect ratio
            like ``"16:9"``.
        authenticated_url: The ``https://storage.cloud.google.com/...`` URL that
            loads with the viewer's Google sign-in session.
        gs_uri: Optional ``gs://`` URI for provenance; never surfaced in the UI.
    """

    label: str
    authenticated_url: str
    gs_uri: str | None = None


def _js_string(value: str) -> str:
    """Return a JavaScript string literal that is safe to embed in ``<script>``.

    Uses ``json.dumps`` to escape quotes/backslashes/control chars, then escapes
    ``<`` and ``/`` so the literal can never terminate the enclosing ``</script>``
    tag or open a new tag inside the inline script.

    Args:
        value: The raw string to embed.

    Returns:
        A quoted, fully-escaped JavaScript string literal.
    """
    literal = json.dumps(value)
    return literal.replace("<", "\\u003c").replace("/", "\\/")


def _render_card(image: GalleryImage, index: int) -> str:
    """Render a single image card.

    Args:
        image: The image to render.
        index: Zero-based card index; used to wire up the copy button.

    Returns:
        The card's HTML fragment with all interpolated text HTML-escaped.
    """
    label = escape(image.label or "")
    # The href attribute value is HTML-escaped (quotes/&/<); the JS-facing copy
    # of the URL is handled separately in the inline script via data wiring.
    href = escape(image.authenticated_url or "", quote=True)
    alt = escape(f"{image.label or 'Image'} variant", quote=True)

    is_original = (index == 0)
    card_class = "card original" if is_original else "card"
    badge_html = '<span class="badge">Original Source</span>' if is_original else ""

    return f"""      <figure class="{card_class}">
        <div class="thumb">
          <a href="{href}" target="_blank" rel="noopener noreferrer">
            <img src="{href}" alt="{alt}" loading="lazy" />
          </a>
        </div>
        <figcaption class="meta">
          <div class="label-row">
            <span class="label">{label}</span>
            {badge_html}
          </div>
          <div class="actions">
            <button type="button" class="btn copy-btn" data-index="{index}">
              Copy link
            </button>
            <a class="btn open-btn" href="{href}" target="_blank"
               rel="noopener noreferrer">Open / download</a>
          </div>
        </figcaption>
      </figure>"""


def build_gallery_html(
    title: str,
    original: GalleryImage,
    variants: list[GalleryImage],
) -> str:
    """Build a single self-contained HTML gallery document.

    The returned string is one complete ``.html`` document with all CSS and
    JavaScript inlined and no external dependencies. The ``original`` image is
    shown first, followed by each variant. Each card exposes a "Copy link"
    button (with a transient "Copied!" confirmation) and an "Open / download"
    anchor pointing at the image's authenticated GCS URL.

    Args:
        title: Page/heading title (HTML-escaped before rendering).
        original: The source/original image, rendered as the first card.
        variants: The generated aspect-ratio variants, in display order.

    Returns:
        A self-contained HTML document string.
    """
    images: list[GalleryImage] = [original, *variants]
    safe_title = escape(title or "Result Gallery")
    count = len(images)
    variant_count = len(variants)
    subtitle = escape(
        f"Original image plus {variant_count} aspect-ratio "
        f"{'variant' if variant_count == 1 else 'variants'}."
    )

    cards_html = "\n".join(
        _render_card(image, index) for index, image in enumerate(images)
    )

    # URLs are JS-escaped and embedded as a JSON-like array literal so the inline
    # script can copy each image's authenticated URL without ever breaking out of
    # the string or the <script> element.
    urls_js = (
        "[\n        "
        + ",\n        ".join(
            _js_string(image.authenticated_url or "") for image in images
        )
        + "\n      ]"
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="referrer" content="no-referrer" />
  <title>{safe_title}</title>
  <style>
    :root {{
      --bg: #f8f9fa;
      --fg: #202124;
      --muted: #5f6368;
      --line: #dadce0;
      --accent: #1a73e8;
      --accent-hover: #1557b0;
      --accent-fg: #ffffff;
      --ok: #137333;
      --card-bg: #ffffff;
      --shadow: 0 1px 3px rgba(60, 64, 67, 0.15), 0 4px 8px 3px rgba(60, 64, 67, 0.05);
      --card-radius: 16px;
      /* Original highlight hue (Googly soft blue/indigo) */
      --orig-bg: #e8f0fe;
      --orig-border: #1a73e8;
      --orig-badge-bg: #1a73e8;
      --orig-badge-fg: #ffffff;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{
      background: var(--bg);
      color: var(--fg);
      font-family: "Google Sans", "Product Sans", "Roboto", -apple-system, BlinkMacSystemFont, sans-serif;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
      padding-top: 4px;
    }}
    .google-bar {{
      display: flex;
      height: 4px;
      width: 100%;
      position: fixed;
      top: 0;
      left: 0;
      z-index: 1000;
    }}
    .google-bar span {{
      flex: 1;
      height: 100%;
    }}
    .bar-blue {{ background-color: #4285F4; }}
    .bar-red {{ background-color: #EA4335; }}
    .bar-yellow {{ background-color: #FBBC05; }}
    .bar-green {{ background-color: #34A853; }}

    header {{
      padding: 40px 24px 24px;
      border-bottom: 1px solid var(--line);
      max-width: 1280px;
      margin: 0 auto;
      text-align: center;
    }}
    h1 {{
      margin: 0 0 12px;
      font-size: 2.25rem;
      font-weight: 500;
      letter-spacing: -0.02em;
      color: #202124;
    }}
    .subtitle {{
      margin: 0;
      color: var(--muted);
      font-size: 1.1rem;
      font-weight: 400;
    }}
    main {{
      max-width: 1280px;
      margin: 0 auto;
      padding: 32px 24px;
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
      gap: 24px;
    }}
    .card {{
      margin: 0;
      background: var(--card-bg);
      border: 1px solid var(--line);
      border-radius: var(--card-radius);
      overflow: hidden;
      box-shadow: var(--shadow);
      display: flex;
      flex-direction: column;
      transition: transform 0.2s ease, box-shadow 0.2s ease;
    }}
    .card:hover {{
      transform: translateY(-4px);
      box-shadow: 0 6px 12px rgba(60, 64, 67, 0.2);
    }}

    .card.original {{
      border: 2px solid var(--orig-border);
      background: var(--orig-bg);
      box-shadow: 0 4px 20px rgba(26, 115, 232, 0.15);
      transform: scale(1.02);
    }}
    .card.original:hover {{
      transform: scale(1.04) translateY(-4px);
      box-shadow: 0 8px 24px rgba(26, 115, 232, 0.25);
    }}
    .card.original .thumb {{
      background: repeating-conic-gradient(#d2e3fc 0% 25%, #ffffff 0% 50%) 50% / 20px 20px;
    }}

    .thumb {{
      background:
        repeating-conic-gradient(#f1f3f4 0% 25%, #ffffff 0% 50%) 50% / 20px 20px;
      display: flex;
      align-items: center;
      justify-content: center;
      min-height: 200px;
      border-top-left-radius: var(--card-radius);
      border-top-right-radius: var(--card-radius);
    }}
    .thumb a {{ display: block; width: 100%; line-height: 0; }}
    .thumb img {{
      display: block;
      width: 100%;
      height: auto;
      max-height: 420px;
      object-fit: contain;
    }}
    .meta {{
      padding: 18px 20px 20px;
      border-top: 1px solid var(--line);
      display: flex;
      flex-direction: column;
      gap: 16px;
    }}
    .card.original .meta {{
      border-top: 1px solid rgba(26, 115, 232, 0.2);
    }}
    .label-row {{
      display: flex;
      justify-content: space-between;
      align-items: center;
    }}
    .label {{
      font-weight: 500;
      font-size: 1.1rem;
      word-break: break-word;
      color: #202124;
    }}
    .badge {{
      background-color: var(--orig-badge-bg);
      color: var(--orig-badge-fg);
      font-size: 0.75rem;
      font-weight: 600;
      padding: 4px 10px;
      border-radius: 12px;
      text-transform: uppercase;
      letter-spacing: 0.5px;
    }}
    .actions {{ display: flex; gap: 10px; flex-wrap: wrap; }}
    .btn {{
      appearance: none;
      border: 1px solid var(--line);
      background: #ffffff;
      color: #3c4043;
      font: inherit;
      font-size: 0.875rem;
      font-weight: 500;
      padding: 8px 16px;
      border-radius: 20px;
      cursor: pointer;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      transition: background-color 0.15s, border-color 0.15s, box-shadow 0.15s;
    }}
    .btn:hover {{
      background-color: #f8f9fa;
      border-color: #bdc1c6;
    }}
    .copy-btn {{
      background: var(--accent);
      border-color: var(--accent);
      color: var(--accent-fg);
    }}
    .copy-btn:hover {{
      background-color: var(--accent-hover);
      border-color: var(--accent-hover);
    }}
    .copy-btn.copied {{
      background: var(--ok);
      border-color: var(--ok);
    }}
    .open-btn {{
      color: var(--accent);
      border-color: var(--line);
    }}
    .open-btn:hover {{
      background-color: #e8f0fe;
      border-color: #8ab4f8;
    }}
    footer {{
      max-width: 1280px;
      margin: 0 auto;
      padding: 24px 24px 48px;
      color: var(--muted);
      font-size: 0.875rem;
      text-align: center;
      border-top: 1px solid var(--line);
    }}
    @media (max-width: 520px) {{
      .grid {{ grid-template-columns: 1fr; }}
      header {{ padding: 32px 16px 16px; }}
      main {{ padding: 16px; }}
    }}
  </style>
</head>
<body>
  <div class="google-bar">
    <span class="bar-blue"></span>
    <span class="bar-red"></span>
    <span class="bar-yellow"></span>
    <span class="bar-green"></span>
  </div>
  <header>
    <h1>{safe_title}</h1>
    <p class="subtitle">{subtitle}</p>
  </header>
  <main>
    <section class="grid">
{cards_html}
    </section>
  </main>
  <footer>
    Private gallery &middot; links open with your Google sign-in. {count} images.
  </footer>
  <script>
    (function () {{
      "use strict";
      var urls = {urls_js};
      var DEFAULT_LABEL = "Copy link";
      function flash(button) {{
        var original = button.getAttribute("data-label") || DEFAULT_LABEL;
        button.textContent = "Copied!";
        button.classList.add("copied");
        window.setTimeout(function () {{
          button.textContent = original;
          button.classList.remove("copied");
        }}, 1500);
      }}
      function fallbackCopy(text) {{
        var area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        area.style.position = "absolute";
        area.style.left = "-9999px";
        document.body.appendChild(area);
        area.select();
        try {{
          document.execCommand("copy");
        }} catch (err) {{
          /* best-effort fallback */
        }}
        document.body.removeChild(area);
      }}
      function copy(text, button) {{
        if (navigator.clipboard && navigator.clipboard.writeText) {{
          navigator.clipboard.writeText(text).then(
            function () {{ flash(button); }},
            function () {{ fallbackCopy(text); flash(button); }}
          );
        }} else {{
          fallbackCopy(text);
          flash(button);
        }}
      }}
      var buttons = document.querySelectorAll(".copy-btn");
      Array.prototype.forEach.call(buttons, function (button) {{
        button.setAttribute("data-label", button.textContent.trim());
        button.addEventListener("click", function () {{
          var index = parseInt(button.getAttribute("data-index"), 10);
          var url = urls[index];
          if (typeof url === "string" && url.length) {{
            copy(url, button);
          }}
        }});
      }});
    }})();
  </script>
</body>
</html>
"""
