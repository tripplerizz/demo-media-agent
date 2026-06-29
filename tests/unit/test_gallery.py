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

"""Unit tests for the gallery HTML generation."""

from app.shared.gallery import GalleryImage, build_gallery_html


def test_build_gallery_html() -> None:
    original = GalleryImage(
        label="Original",
        authenticated_url="https://storage.cloud.google.com/test-bucket/original.png",
        gs_uri="gs://test-bucket/original.png",
    )
    variants = [
        GalleryImage(
            label="16:9",
            authenticated_url="https://storage.cloud.google.com/test-bucket/variant-16x9.png",
            gs_uri="gs://test-bucket/variant-16x9.png",
        )
    ]

    html_content = build_gallery_html(
        title="Test Gallery Title",
        original=original,
        variants=variants,
    )

    # Basic page properties
    assert "<!DOCTYPE html>" in html_content
    assert "Test Gallery Title" in html_content

    # Check "googly" features
    assert "google-bar" in html_content
    assert "bar-blue" in html_content
    assert "bar-red" in html_content
    assert "bar-yellow" in html_content
    assert "bar-green" in html_content

    # Original card and variant presence
    assert "card original" in html_content
    assert "Original Source" in html_content
    assert "16:9" in html_content
