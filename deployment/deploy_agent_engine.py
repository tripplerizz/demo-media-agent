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

"""Deploy the Marketing Media ADK app to Vertex AI Agent Engine, privately.

This is the deploy entrypoint invoked by Terraform's ``agent_engine`` module
(``null_resource`` + ``local-exec``) — see ``terraform/modules/agent_engine``.
It packages the ADK project under ``./app`` and deploys it to Vertex AI Agent
Engine behind a **Private Service Connect (PSC) interface** so the runtime has
**no public endpoint** (PRD §4.2, §5.3, §10).

Key behaviour:

* Imports the agent instance (``app.agent_runtime_app:agent_runtime``) and
  generates ``class_methods`` from its ``register_operations()`` using the
  ``vertexai._genai._agent_engines_utils`` helpers (same approach as the
  genmedia-for-commerce sample).
* Deploys via ``vertexai.Client(project, location).agent_engines.create`` /
  ``.update`` with an :class:`AgentEngineConfig`. The agent runs AS a dedicated
  service account (``IdentityType.SERVICE_ACCOUNT``) and, when a network
  attachment is supplied, is wired to a PSC interface via
  :class:`PscInterfaceConfig`.
* Update-if-exists keyed on ``--display-name``; otherwise create.
* Writes ``deployment_metadata.json`` with the deployed resource id, which the
  README's *register-in-Gemini-Enterprise* step consumes.

Run directly::

    python3 deployment/deploy_agent_engine.py \\
        --project my-proj --location us-central1 \\
        --display-name marketing-media-orchestrator \\
        --service-account my-agent-sa@my-proj.iam.gserviceaccount.com \\
        --network-attachment projects/my-proj/regions/us-central1/networkAttachments/agent-psc \\
        --staging-bucket my-proj-agent-engine-staging \\
        --requirements-file deployment/requirements.txt \\
        --env-vars 'GEMINI_LOCATION=global,MEDIA_OUTPUTS_BUCKET=...,...'
"""

from __future__ import annotations

import asyncio
import datetime
import importlib
import inspect
import json
import logging
import os
import sys
import warnings
from typing import Any

# Terraform's local-exec runs this as `python3 deployment/deploy_agent_engine.py`
# from the project root, so sys.path[0] is deployment/ — not the root — and the
# dynamic import of the local `app` package fails with ModuleNotFoundError.
# Prepend the working directory so `app` resolves regardless of invocation dir.
sys.path.insert(0, os.getcwd())

import click
import google.auth
import vertexai
from vertexai._genai import _agent_engines_utils
from vertexai._genai.types import (
    AgentEngine,
    AgentEngineConfig,
    IdentityType,
    PscInterfaceConfig,
)

# The deployed package lives at ./app (relative to the apply / working dir).
SOURCE_PACKAGES = ["./app"]
# Entrypoint module + module-level object that exposes the Agent Engine app.
ENTRYPOINT_MODULE = "app.agent_runtime_app"
ENTRYPOINT_OBJECT = "agent_runtime"
AGENT_FRAMEWORK = "google-adk"
METADATA_FILE = "deployment_metadata.json"

# Suppress the google-cloud-storage version-compatibility FutureWarning emitted
# by aiplatform so the deploy log stays readable.
warnings.filterwarnings(
    "ignore", category=FutureWarning, module="google.cloud.aiplatform"
)


# Env var names Agent Engine reserves and injects itself. Passing any of these
# in spec.deployment_spec.env fails the create with 400 FAILED_PRECONDITION, so
# we strip them (with a warning) rather than let the deploy blow up. The runtime
# receives the project + deploy region from the platform automatically.
RESERVED_ENV_VARS = frozenset({"GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION"})


def parse_env_vars(kv_string: str | None) -> dict[str, str]:
    """Parse a comma-separated ``KEY=VALUE`` string into a dict.

    Malformed fragments (no ``=``) are skipped with a warning. Reserved keys
    (see ``RESERVED_ENV_VARS``) are dropped with a warning. Empty / ``None``
    input yields an empty dict.
    """
    result: dict[str, str] = {}
    if not kv_string:
        return result
    for pair in kv_string.split(","):
        pair = pair.strip()
        if not pair:
            continue
        if "=" not in pair:
            logging.warning("Skipping malformed KEY=VALUE pair: %r", pair)
            continue
        key, value = pair.split("=", 1)
        key = key.strip()
        if not key:
            continue
        if key in RESERVED_ENV_VARS:
            logging.warning(
                "Dropping reserved env var %r: Agent Engine injects this itself "
                "(passing it triggers 400 FAILED_PRECONDITION).",
                key,
            )
            continue
        result[key] = value.strip()
    return result


def generate_class_methods_from_agent(agent_instance: Any) -> list[dict[str, Any]]:
    """Generate Agent Engine method specs from the agent's registered operations.

    Uses the same ``vertexai._genai._agent_engines_utils`` helpers as the
    genmedia-for-commerce sample so the deployed agent exposes the correct
    operation schemas (e.g. ``query``, ``stream_query``, ``register_feedback``).

    See: https://docs.cloud.google.com/agent-builder/agent-engine/use/custom#supported-operations
    """
    registered_operations = _agent_engines_utils._get_registered_operations(
        agent=agent_instance
    )
    class_methods_spec = _agent_engines_utils._generate_class_methods_spec_or_raise(
        agent=agent_instance,
        operations=registered_operations,
    )
    return [
        _agent_engines_utils._to_dict(method_spec)
        for method_spec in class_methods_spec
    ]


def load_agent_instance(
    entrypoint_module: str, entrypoint_object: str
) -> Any:
    """Import ``<module>.<object>``, awaiting it if it is a coroutine."""
    logging.info("Importing %s.%s", entrypoint_module, entrypoint_object)
    module = importlib.import_module(entrypoint_module)
    agent_instance = getattr(module, entrypoint_object)
    if inspect.iscoroutine(agent_instance):
        logging.info("Detected coroutine, awaiting %s ...", entrypoint_object)
        agent_instance = asyncio.run(agent_instance)
    return agent_instance


def write_deployment_metadata(
    remote_agent: Any,
    display_name: str,
    location: str,
    project: str,
    metadata_file: str = METADATA_FILE,
) -> str:
    """Write deployment metadata (resource id, etc.) to ``metadata_file``.

    The ``remote_agent_engine_id`` written here is the resource consumed by the
    *register-in-Gemini-Enterprise* step (``agents-cli publish
    gemini-enterprise``). Returns the resource name.
    """
    resource_name = remote_agent.api_resource.name
    metadata = {
        "remote_agent_engine_id": resource_name,
        "display_name": display_name,
        "project": project,
        "location": location,
        "deployment_target": "agent_engine",
        "is_a2a": False,
        "deployment_timestamp": datetime.datetime.now(
            datetime.UTC
        ).isoformat(),
    }
    with open(metadata_file, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    logging.info("Wrote %s (resource id: %s)", metadata_file, resource_name)
    return resource_name


def print_deployment_success(
    remote_agent: Any, location: str, project: str
) -> None:
    """Print a success banner with the resource id and console playground URL."""
    resource_name = remote_agent.api_resource.name
    agent_engine_id = resource_name.split("/")[-1]
    print("\nDeployment successful.")
    print(f"  Resource id: {resource_name}")
    service_account = getattr(remote_agent.api_resource.spec, "service_account", None)
    if service_account:
        print(f"  Service account: {service_account}")
    playground_url = (
        "https://console.cloud.google.com/vertex-ai/agents/agent-engines/"
        f"locations/{location}/agent-engines/{agent_engine_id}/playground"
        f"?project={project}"
    )
    print(f"  Console playground: {playground_url}\n")


@click.command()
@click.option(
    "--project",
    default=None,
    help="GCP project ID (defaults to application default credentials).",
)
@click.option(
    "--location",
    default="us-central1",
    help="Agent Engine region (e.g. us-central1).",
)
@click.option(
    "--display-name",
    default="marketing-media-orchestrator",
    help="Display name for the Agent Engine. Update-if-exists is keyed on this.",
)
@click.option(
    "--description",
    default="Marketing Media Agentic System orchestrator (ADK on Agent Engine).",
    help="Human-readable description of the agent.",
)
@click.option(
    "--service-account",
    default=None,
    help=(
        "Service account email the agent runs AS. Sets "
        "IdentityType.SERVICE_ACCOUNT so service-to-service calls are "
        "IAM-authenticated (PRD §4.1)."
    ),
)
@click.option(
    "--network-attachment",
    default=None,
    help=(
        "Full PSC network attachment id "
        "(projects/<p>/regions/<r>/networkAttachments/<n>). When set, the "
        "agent is deployed behind a PSC interface — no public endpoint "
        "(PRD §4.2). Output of the Terraform network module."
    ),
)
@click.option(
    "--staging-bucket",
    default=None,
    help="GCS bucket (name or gs:// URI) used to stage the packaged agent.",
)
@click.option(
    "--requirements-file",
    default="deployment/requirements.txt",
    help="Path to the runtime requirements.txt for the deployed agent.",
)
@click.option(
    "--env-vars",
    "env_vars_str",
    default=None,
    help=(
        "Comma-separated KEY=VALUE runtime environment variables "
        "(e.g. GOOGLE_CLOUD_PROJECT=...,MEDIA_OUTPUTS_BUCKET=...)."
    ),
)
@click.option(
    "--entrypoint-module",
    default=ENTRYPOINT_MODULE,
    help="Python module path for the agent entrypoint.",
)
@click.option(
    "--entrypoint-object",
    default=ENTRYPOINT_OBJECT,
    help="Module-level object name of the Agent Engine app.",
)
@click.option(
    "--python-version",
    default="3.12",
    help="Python version for the deployed Agent Engine runtime.",
)
@click.option(
    "--min-instances",
    type=int,
    default=1,
    help="Minimum number of instances (default: 1).",
)
@click.option(
    "--max-instances",
    type=int,
    default=10,
    help="Maximum number of instances (default: 10).",
)
@click.option(
    "--metadata-file",
    default=METADATA_FILE,
    help="Path to write the deployment metadata JSON.",
)
def deploy(
    project: str | None,
    location: str,
    display_name: str,
    description: str,
    service_account: str | None,
    network_attachment: str | None,
    staging_bucket: str | None,
    requirements_file: str,
    env_vars_str: str | None,
    entrypoint_module: str,
    entrypoint_object: str,
    python_version: str,
    min_instances: int,
    max_instances: int,
    metadata_file: str,
) -> AgentEngine:
    """Deploy (create or update) the ADK app to Vertex AI Agent Engine.

    The agent is deployed privately: when ``--network-attachment`` is provided
    the runtime is placed behind a PSC interface with no public endpoint, and
    it runs AS the supplied service account (IAM-authenticated).
    """
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)

    env_vars = parse_env_vars(env_vars_str)

    if not project:
        _, project = google.auth.default()
    if not project:
        raise click.ClickException(
            "No project supplied and none found in application default "
            "credentials. Pass --project."
        )

    # The Agent Engine build installs runtime deps with
    #   pip install -r <CODE_ROOT>/<requirements_file>     (CODE_ROOT=".")
    # against the UPLOADED source tarball. Only `source_packages` get tarred, so
    # the requirements file MUST be one of them — otherwise the build logs
    # "User requirements file ... not found", installs NOTHING, and the runtime
    # dies on the first third-party import (e.g. `import vertexai`). Include it
    # here (tar arcname preserves the relative path the build looks for).
    source_packages = list(SOURCE_PACKAGES)
    if requirements_file not in source_packages:
        if not os.path.isfile(requirements_file):
            raise click.ClickException(
                f"Requirements file not found: {requirements_file!r} "
                "(path is relative to the project root the deploy runs from)."
            )
        source_packages.append(requirements_file)

    # --- Log deployment parameters -------------------------------------------
    click.echo("Deploying agent to Vertex AI Agent Engine")
    click.echo("Deployment parameters:")
    params: list[tuple[str, Any]] = [
        ("Project", project),
        ("Location", location),
        ("Display name", display_name),
        ("Entrypoint", f"{entrypoint_module}:{entrypoint_object}"),
        ("Source packages", source_packages),
        ("Service account", service_account or "(default Agent Engine SA)"),
        (
            "Network attachment",
            network_attachment or "(none — WARNING: public endpoint)",
        ),
        ("Staging bucket", staging_bucket or "(SDK default)"),
        ("Requirements file", requirements_file),
        ("Python version", python_version),
        ("Min/Max instances", f"{min_instances}/{max_instances}"),
    ]
    for name, value in params:
        click.echo(f"  {name}: {value}")
    if env_vars:
        click.echo("Environment variables:")
        for key, value in sorted(env_vars.items()):
            click.echo(f"  {key}: {value}")

    if not network_attachment:
        logging.warning(
            "No --network-attachment supplied: the agent will NOT be behind a "
            "PSC interface and may have a public endpoint. PRD §4.2/§10 require "
            "a private runtime — pass the network attachment id in production."
        )

    # --- Initialise the Vertex AI client -------------------------------------
    client = vertexai.Client(project=project, location=location)
    vertexai.init(project=project, location=location)

    # --- Import the agent + generate class methods ---------------------------
    agent_instance = load_agent_instance(entrypoint_module, entrypoint_object)
    class_methods_list = generate_class_methods_from_agent(agent_instance)

    # --- Build the deploy config ---------------------------------------------
    psc_config = (
        PscInterfaceConfig(network_attachment=network_attachment)
        if network_attachment
        else None
    )
    identity_type = (
        IdentityType.SERVICE_ACCOUNT if service_account else None
    )

    config = AgentEngineConfig(
        display_name=display_name,
        description=description,
        source_packages=source_packages,
        entrypoint_module=entrypoint_module,
        entrypoint_object=entrypoint_object,
        class_methods=class_methods_list,
        agent_framework=AGENT_FRAMEWORK,
        service_account=service_account,
        identity_type=identity_type,
        psc_interface_config=psc_config,
        staging_bucket=staging_bucket,
        requirements_file=requirements_file,
        env_vars=env_vars,
        python_version=python_version,
        min_instances=min_instances,
        max_instances=max_instances,
    )

    # --- Update-if-exists (by display name) else create ----------------------
    existing_agents = list(client.agent_engines.list())
    matching_agents = [
        agent
        for agent in existing_agents
        if agent.api_resource.display_name == display_name
    ]

    action = "Updating" if matching_agents else "Creating"
    click.echo(f"{action} agent: {display_name} (this can take 3-5 minutes)...")

    if matching_agents:
        remote_agent = client.agent_engines.update(
            name=matching_agents[0].api_resource.name, config=config
        )
    else:
        remote_agent = client.agent_engines.create(config=config)

    write_deployment_metadata(
        remote_agent, display_name, location, project, metadata_file
    )
    print_deployment_success(remote_agent, location, project)

    return remote_agent


if __name__ == "__main__":
    deploy()
