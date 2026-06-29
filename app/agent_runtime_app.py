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
import logging
import os
from typing import Any

import vertexai
from dotenv import load_dotenv
from google.adk.artifacts import GcsArtifactService, InMemoryArtifactService
from google.cloud import logging as google_cloud_logging
from vertexai.agent_engines.templates.adk import AdkApp

# Load environment variables from .env file (local dev). On Agent Engine these
# come from the platform. Do this BEFORE importing app.agent, whose settings
# snapshot (app/shared/config.py) freezes config at import time.
load_dotenv()

# Agent Engine reserves GOOGLE_CLOUD_LOCATION and injects the *deploy region*
# (e.g. us-central1). Our Gemini/Veo calls must target the location chosen at
# deploy time, passed under the non-reserved GEMINI_LOCATION var (typically
# "global"). Re-point GOOGLE_CLOUD_LOCATION at it BEFORE importing app.agent so
# the frozen settings.location picks up the intended value.
gemini_location = os.environ.get("GEMINI_LOCATION") or os.environ.get(
    "GOOGLE_CLOUD_LOCATION"
)
if gemini_location:
    os.environ["GOOGLE_CLOUD_LOCATION"] = gemini_location

from app.agent import app as adk_app  # noqa: E402
from app.app_utils.telemetry import setup_telemetry  # noqa: E402
from app.app_utils.typing import Feedback  # noqa: E402


class AgentEngineApp(AdkApp):
    def set_up(self) -> None:
        """Initialize the agent engine app with logging and telemetry."""
        vertexai.init()
        setup_telemetry()
        super().set_up()
        logging.basicConfig(level=logging.INFO)
        logging_client = google_cloud_logging.Client()
        self.logger = logging_client.logger(__name__)
        if gemini_location:
            os.environ["GOOGLE_CLOUD_LOCATION"] = gemini_location

    def register_feedback(self, feedback: dict[str, Any]) -> None:
        """Collect and log feedback."""
        feedback_obj = Feedback.model_validate(feedback)
        self.logger.log_struct(feedback_obj.model_dump(), severity="INFO")

    def register_operations(self) -> dict[str, list[str]]:
        """Registers the operations of the Agent."""
        operations = super().register_operations()
        operations[""] = [*operations.get("", []), "register_feedback"]
        return operations


# The artifact service must be GCS-backed in the deployed (multi-instance) runtime
# so Gemini Enterprise file uploads — delivered as `start_of_user_uploaded_file:`
# markers and resolved via `load_artifact` — survive across instances. An
# in-memory service is per-process: the instance GE saved the upload on and the
# instance that later reads it differ, so `load_artifact` returns None and the
# upload is silently dropped. Source the bucket from ARTIFACT_BUCKET, falling back
# to the uploads bucket (always present in the deploy env). InMemory remains only
# as a local-dev fallback when no bucket is configured. NOTE: do NOT reuse
# LOGS_BUCKET_NAME here — telemetry treats it as a gs://-prefixed OTEL path, a
# different format than GcsArtifactService's plain bucket name.
artifact_bucket = (
    os.environ.get("ARTIFACT_BUCKET")
    or os.environ.get("MEDIA_UPLOADS_BUCKET")
    or ""
).strip()
agent_runtime = AgentEngineApp(
    app=adk_app,
    artifact_service_builder=lambda: (
        GcsArtifactService(bucket_name=artifact_bucket)
        if artifact_bucket
        else InMemoryArtifactService()
    ),
)
