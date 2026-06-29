# Marketing Media Agentic System

A multi-agent system on Google Cloud that processes, edits, and generates
marketing media from user prompts + uploaded media + brand guidelines, served
through the **Gemini Enterprise** conversational UI. Built on Google **ADK**,
deployed to Vertex AI **Agent Engine** behind a **Private Service Connect (PSC)
interface** (no public endpoint). All infrastructure is **Terraform** — no
click-ops. See [`prd.md`](./prd.md) for the authoritative specification.

> **Secure by default.** Every service is IAM-authenticated (no API keys, no
> `allUsers`/`allAuthenticatedUsers`). All GCS buckets are private (UBLA on,
> public access prevention `enforced`). The Agent Engine runtime is off the
> public internet (PSC interface). See PRD §4, §8.

---

## What's in this repo

```
media-agent/
  app/                         # ADK project (orchestrator + 3 worker agents + shared utils)
    agent.py                   #   root_agent + App + upload/identity callback
    agent_runtime_app.py       #   Agent Engine entrypoint -> exposes `agent_runtime`
    shared/                    #   config, identity, naming, aspect_ratios, gcs, context, gallery
    sub_agents/                #   image / video / color agents
    tools/                     #   image / video / color tools
  deployment/
    deploy_agent_engine.py     # PRIVATE Agent Engine deploy wrapper (this doc's "deploy" step)
    requirements.txt           # runtime deps installed INTO the Agent Engine container
  terraform/                   # complete apply-able IaC tree (see PRD §5.2)
    versions.tf providers.tf variables.tf main.tf outputs.tf terraform.tfvars.example
    bootstrap/                 #   one-time remote-state bucket (local backend)
    modules/                   #   apis, network, storage, iam, agent_engine
    envs/dev/  envs/prod/      #   per-env *.tfvars + backend.tfvars
  pyproject.toml  uv.lock      # ADK project deps (dev/eval/lint tooling lives here)
  deployment_metadata.json     # WRITTEN BY the deploy step: holds the deployed resource id
```

---

## Prerequisites

| Tool | Why | Notes |
|------|-----|-------|
| **Terraform** `>= 1.5` | Provision all infra + trigger the agent deploy | `terraform version` |
| **gcloud** (authenticated) | ADC for Terraform + the deploy SDK | `gcloud auth application-default login` |
| **Python** `>=3.11,<3.14` + **uv** (or pip) | Run the deploy wrapper / install ADK deps | the deploy provisioner runs on the apply host |
| **agents-cli** (`acli`) | Register the deployed agent into Gemini Enterprise | `agents-cli --version` |

Before you start:

1. **Authenticate** so both Terraform and the deploy wrapper can use Application
   Default Credentials:
   ```bash
   gcloud auth login
   gcloud auth application-default login
   gcloud config set project <PROJECT_ID>
   ```
2. **Install the ADK project deps on the apply host.** The Terraform
   `agent_engine` module shells out to
   `python3 deployment/deploy_agent_engine.py`, which imports the agent
   (`app.agent_runtime_app:agent_runtime`) to generate its Agent Engine method
   schemas — so the project's dependencies must be importable where you run
   `terraform apply`:
   ```bash
   uv sync          # or: pip install -e . && pip install click
   ```
   (`click` + the `vertexai` deploy SDK come from
   `google-cloud-aiplatform[agent-engines]`, already in `pyproject.toml`.)
3. **Viewer Google Group** — the human-read group
   (e.g. `gcp-marketing-media-viewers@<domain>`) exists (created out-of-band per
   PRD §11). Its address is the `viewer_group_email` tfvar.
4. **Gemini Enterprise app** — a target GE app exists (Console → Gemini
   Enterprise → Apps). You'll need its full resource name for the register step.

---

## 1. Bootstrap the remote-state bucket

Terraform state lives in a versioned GCS bucket (PRD §5.1). The
`terraform/bootstrap/` config creates it using a **local** backend (run once),
after which the main tree uses it as its remote `gcs` backend.

```bash
cd terraform/bootstrap
terraform init
terraform apply \
  -var project_id=<PROJECT_ID> \
  -var state_bucket_name=<PROJECT_ID>-tfstate \
  -var location=<REGION>
```

This produces a bucket with versioning + UBLA + public access prevention
`enforced`. Record its name — it's the `bucket` value in the backend config
below. (See `terraform/bootstrap/README.md` for the run-once-then-migrate note.)

---

## 2. Provision infrastructure (`init` -> `plan` -> `apply`)

From `terraform/`, initialise with the **partial backend config** for your
environment (the `gcs` backend block in `versions.tf` is intentionally empty so
`bucket`/`prefix` come from `envs/<env>/backend.tfvars`):

```bash
cd terraform
terraform init -backend-config=envs/dev/backend.tfvars
```

Edit `envs/dev/dev.tfvars` to set at least `project_id`, `region`,
`viewer_group_email`, and `deployer_principal` (the user/SA running apply — it
gets `roles/iam.serviceAccountUser` on the agent SA so the deploy provisioner
can deploy AS the agent SA). Then:

```bash
terraform plan  -var-file=envs/dev/dev.tfvars
terraform apply -var-file=envs/dev/dev.tfvars
```

**Module ordering** (wired via `depends_on` + output references in `main.tf`,
PRD §9):

```
apis  ->  network (VPC, subnet, PSC network attachment)
      ->  iam     (agent SA + roles + actAs for the deployer)
      ->  storage (4 private buckets + member-level bucket IAM)
      ->  agent_engine (deploy wrapper — see step 3)
```

What apply creates:

- **apis** — enables `aiplatform`, `storage`, `discoveryengine`, `serviceusage`,
  `iamcredentials`, `compute`, `cloudresourcemanager` (PRD §6).
- **network** — one VPC, one regional subnet (`private_ip_google_access = true`),
  and a `google_compute_network_attachment` (`ACCEPT_AUTOMATIC`) — the **PSC
  interface target** that keeps Agent Engine off the public internet (PRD §4.2).
  Cloud NAT only if `enable_cloud_nat = true`.
- **storage** — `marketing-media-uploads`, `marketing-brand-assets`,
  `marketing-media-outputs`, and an `agent-engine-staging` bucket. Every bucket:
  `uniform_bucket_level_access = true`, `public_access_prevention = "enforced"`.
  Bucket IAM (member-level): agent SA gets `roles/storage.objectUser` on
  uploads/outputs/staging and `roles/storage.objectViewer` on brand; the viewer
  group gets `roles/storage.objectViewer` on outputs + uploads (PRD §4.3, §8).
- **iam** — the agent service account (`my-agent-sa`) with
  `roles/aiplatform.user`; optional deploy SA when `create_deploy_sa = true`.

---

## 3. Build & deploy the agent (keyed on `app/` source hash)

The `agent_engine` module wraps the SDK/ADK deploy in a `null_resource` +
`local-exec` provisioner — there is no GA-native Terraform resource for Agent
Engine (PRD §5.3). The provisioner is **keyed on a hash of the `app/` package**:

```hcl
# terraform/modules/agent_engine/main.tf
locals {
  source_hash = sha1(join("", [
    for f in fileset("${var.agent_source_dir}/app", "**") :
    filesha1("${var.agent_source_dir}/app/${f}")
  ]))
}
# null_resource.deploy triggers = { source_hash, display_name, network_attachment, sa }
```

So an unrelated `apply` does **not** redeploy the agent; editing anything under
`app/` changes the hash and **triggers a redeploy** on the next `apply`. The
provisioner runs (from the repo root) exactly:

```bash
python3 deployment/deploy_agent_engine.py \
  --project <PROJECT_ID> --location <AGENT_ENGINE_REGION> \
  --display-name 'marketing-media-orchestrator' \
  --service-account <agent-sa>@<PROJECT_ID>.iam.gserviceaccount.com \
  --network-attachment 'projects/<P>/regions/<R>/networkAttachments/<N>' \
  --staging-bucket <PROJECT_ID>-agent-engine-staging \
  --requirements-file deployment/requirements.txt \
  --env-vars 'GOOGLE_CLOUD_PROJECT=...,GOOGLE_CLOUD_LOCATION=global,MEDIA_UPLOADS_BUCKET=...,MEDIA_BRAND_BUCKET=...,MEDIA_OUTPUTS_BUCKET=...,IMAGE_MODEL=gemini-3.1-flash-image,VIDEO_MODEL=veo-3.1-generate-001'
```

`deploy_agent_engine.py` (the deploy wrapper):

1. Imports `app.agent_runtime_app:agent_runtime` and generates `class_methods`
   from its `register_operations()` via `vertexai._genai._agent_engines_utils`.
2. Builds an `AgentEngineConfig` with `source_packages=["./app"]`,
   `entrypoint_module="app.agent_runtime_app"`,
   `entrypoint_object="agent_runtime"`, `agent_framework="google-adk"`,
   `service_account=<sa>`, `identity_type=IdentityType.SERVICE_ACCOUNT`,
   `psc_interface_config=PscInterfaceConfig(network_attachment=<na>)` (when
   provided — this is what makes the runtime private), `staging_bucket`,
   `requirements_file`, parsed `env_vars`, `min_instances=1`, `max_instances=10`.
3. **Update-if-exists by display name**, else create
   (`vertexai.Client(project, location).agent_engines.update/create`).
4. Writes **`deployment_metadata.json`** with the deployed resource id
   (`remote_agent_engine_id`) — consumed by the register step below.

You can also run it standalone (e.g. to redeploy without a full `apply`) using
the same flags shown above.

> **Apply host requirement:** the deploy provisioner needs the ADK project deps
> installed (`uv sync` / pip) and ADC available on the host running
> `terraform apply` — see Prerequisites.

---

## 4. Register the deployed agent into Gemini Enterprise

The deploy step wrote the resource id to `deployment_metadata.json`:

```json
{ "remote_agent_engine_id": "projects/<NUM>/locations/<REGION>/reasoningEngines/<ID>", ... }
```

Register it into your Gemini Enterprise app with **`agents-cli publish
gemini-enterprise`** (ADK registration mode — the default). Pass the resource id
from `deployment_metadata.json` explicitly:

```bash
agents-cli publish gemini-enterprise \
  --agent-runtime-id "$(python3 -c 'import json;print(json.load(open("deployment_metadata.json"))["remote_agent_engine_id"])')" \
  --gemini-enterprise-app-id projects/<NUM>/locations/global/collections/default_collection/engines/<APP> \
  --display-name "Marketing Media Orchestrator" \
  --description "Processes, edits, and generates marketing media from prompts + uploads + brand guidelines." \
  --registration-type adk
```

Notes:
- If `deployment_metadata.json` is present in the working directory, the CLI can
  auto-detect the runtime id and registration type; passing
  `--agent-runtime-id` explicitly (as above) removes ambiguity in CI/CD.
- **Heads-up — two metadata schemas.** The deploy wrapper here
  (`deployment/deploy_agent_engine.py`) writes the key **`remote_agent_engine_id`**
  with `"deployment_target": "agent_engine"` (the key the explicit command above
  reads). If you instead deploy via **`agents-cli`**, it writes its own schema —
  **`remote_agent_runtime_id`** with `"deployment_target": "agent_runtime"` (plus
  `is_a2a` / `deployment_timestamp`) — and auto-detects from that. Same resource,
  different key name: if you hand-read the file, match the key to whichever tool
  wrote it (the `json.load(...)["remote_agent_engine_id"]` one-liner above assumes
  the wrapper). A file with `remote_agent_runtime_id` came from `agents-cli`, not
  this wrapper.
- Re-running updates the existing registration (not an error).
- HTTP 403 → ensure your account has Discovery Engine Editor on the GE project.

---

## 5. Smoke test (through the Gemini Enterprise UI)

End-to-end, authenticated round-trip per PRD §9.5 / §10:

1. Open the Gemini Enterprise app and start a chat with the registered
   **Marketing Media Orchestrator**.
2. **Upload an image** and ask for a transform, e.g.
   *"Resize this into every aspect ratio for our summer promo."* The
   orchestrator routes to the **Image Manipulation Agent**.
3. **Confirm the artifacts landed privately** under the
   `{username}/{date}/` convention. For user `jane.doe@corp.com` on
   2026-06-22:
   ```bash
   gcloud storage ls gs://<PROJECT_ID>-marketing-media-outputs/jane.doe/2026-06-22/
   # expect: <slug>_<source>_<ts>.png variants  +  gallery_<slug>_<ts>.html
   ```
   The original upload is preserved in the uploads bucket with its filename stem:
   ```bash
   gcloud storage ls gs://<PROJECT_ID>-marketing-media-uploads/jane.doe/2026-06-22/
   ```
4. **Open the gallery link** from the chat reply ("View all aspect ratios").
   It's an authenticated `https://storage.cloud.google.com/...` URL — it loads
   for viewer-group members using their Google sign-in, and returns 403 for
   anyone outside the group / agent SA (proving privacy). The page shows the
   original + every variant, each with a **Copy link** button.
5. (Optional) Test the **Video Processing Agent**: upload a starting image and
   ask for a video — it collaboratively crafts the prompt, then produces an
   `.mp4` under the same `{username}/{date}/` path, returned as an authenticated
   link. And the **Color Correction Agent**: ask to apply brand colors.

---

## PRD §10 acceptance criteria -> where satisfied

| Acceptance criterion (PRD §10) | Satisfied by |
|---|---|
| No bucket allows public access — UBLA on, public access prevention `enforced`; no `allUsers`/`allAuthenticatedUsers` anywhere | `terraform/modules/storage` (`uniform_bucket_level_access = true`, `public_access_prevention = "enforced"` on all 4 buckets); only `serviceAccount:`/`group:` members in `modules/storage` + `modules/iam` |
| Human object access only via the viewer Google Group | `terraform/modules/storage` — `group:${viewer_group_email}` gets `roles/storage.objectViewer` on outputs + uploads (the only human read binding) |
| Agent Engine has **no public endpoint** — PSC interface only | `terraform/modules/network` creates `google_compute_network_attachment`; `deployment/deploy_agent_engine.py` sets `psc_interface_config=PscInterfaceConfig(network_attachment=...)` on the `AgentEngineConfig` |
| All invocations IAM-authenticated; no API keys | Agent runs AS the agent SA (`identity_type=IdentityType.SERVICE_ACCOUNT`, `--service-account`) in the deploy wrapper; GE invokes via IAM; `app/shared/config.py` uses `vertexai=True` ADC (no keys) |
| `terraform plan`/`apply` provisions all infra + deploys the agent reproducibly | `terraform/` tree (apis -> network -> storage -> iam -> agent_engine); `modules/agent_engine` local-exec runs `deployment/deploy_agent_engine.py` |
| Artifacts land at `gs://<bucket>/<username>/<date>/...` with descriptive names; uploads preserve the original stem | `app/shared/identity.py` (`sanitize_username`), `app/shared/naming.py` (`object_path`, `artifact_filename`), `app/agent.py` upload callback (captures original filename stem to uploads bucket), worker tools in `app/tools/` |
| Image agent resizes/fills into **every aspect ratio supported by the SDK** using `gemini-3.1-flash-image` in `global` | `app/shared/aspect_ratios.py` (`supported_aspect_ratios()` reads `types.ImageConfig` field metadata — not hardcoded); `app/tools/image_tools.py` (`generate_aspect_ratio_variants`) |
| Image agent uploads a **self-contained HTML gallery** (white, minimal, original + variants, per-image copy-link, `Content-Type: text/html`), links it in chat; stays private | `app/shared/gallery.py` (`build_gallery_html`, inlined CSS/JS, copy-link buttons); `app/tools/image_tools.py` uploads with `text/html; charset=utf-8`; privacy via `modules/storage` |
| Video agent **helps craft a prompt** then image+prompt -> video via `veo-3.1-generate-001` in `global`; stored under convention, authenticated link | `app/sub_agents/video_agent.py` (collaborative prompt-crafting instruction); `app/tools/video_tools.py` (`generate_video_from_image`) |

---

## Environments & cleanup

- **dev** vs **prod** differ only in `envs/<env>/*.tfvars` (project, labels,
  `force_destroy`) and `backend.tfvars` (state `prefix`). Switch with
  `terraform init -reconfigure -backend-config=envs/prod/backend.tfvars` and
  `-var-file=envs/prod/prod.tfvars`.
- **Teardown:** `terraform destroy -var-file=envs/dev/dev.tfvars`. The Agent
  Engine instance is created by the deploy wrapper (outside Terraform state) — if
  it isn't removed by destroy, delete it via the Vertex AI console / SDK and
  remove its Gemini Enterprise registration.
