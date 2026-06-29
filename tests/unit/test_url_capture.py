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

"""Unit tests for pasting GCS URL feature in the orchestrator callback."""

from app.agent import _capture_pasted_urls


class MockContext:
    def __init__(self):
        self.state = {}


def test_capture_pasted_urls() -> None:
    ctx = MockContext()
    text = "Check this image: https://storage.cloud.google.com/my-bucket/user/date/image.png"

    rewritten, count = _capture_pasted_urls(ctx, text)

    assert count == 1
    assert "[user_upload | gs_uri: gs://my-bucket/user/date/image.png" in rewritten
    assert ctx.state["uploads"][0]["gcs_uri"] == "gs://my-bucket/user/date/image.png"
    assert ctx.state["uploads"][0]["source_stem"] == "image"
    assert ctx.state["uploads"][0]["mime_type"] == "image/png"


def test_capture_pasted_urls_multiple_and_no_match() -> None:
    ctx = MockContext()
    text1 = "No urls here"
    rewritten1, count1 = _capture_pasted_urls(ctx, text1)
    assert count1 == 0
    assert rewritten1 == text1

    text2 = (
        "Here are two: https://storage.googleapis.com/b1/p1.jpg "
        "and gs://b2/p2.png"
    )
    rewritten2, count2 = _capture_pasted_urls(ctx, text2)
    assert count2 == 2
    assert "[user_upload | gs_uri: gs://b1/p1.jpg" in rewritten2
    assert "[user_upload | gs_uri: gs://b2/p2.png" in rewritten2
    assert len(ctx.state["uploads"]) == 2
