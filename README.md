# Marketing Media Agentic System

A multi-agent system on Google Cloud that processes, edits, and generates
marketing media (images, videos, brand-corrected assets) from natural-language
prompts, uploaded files, and brand guidelines — served to end users through the
**Gemini Enterprise** conversational UI.

Built with the Google **Agent Development Kit (ADK)** and deployed to **Vertex
AI Agent Engine** behind a **Private Service Connect (PSC) interface**, so the
runtime has no public endpoint. All infrastructure is provisioned with
**Terraform** — a single `terraform apply` takes an empty GCP project to a
running, privately-deployed agent.

> **Secure by default.** Every service call is IAM-authenticated (no API keys,
> no `allUsers`/`allAuthenticatedUsers` anywhere). All GCS buckets are private
> (uniform bucket-level access on, public access prevention `enforced`). The
> Agent Engine runtime is off the public internet (PSC interface), and the
> agent runs as a dedicated least-privilege service account.

---

## Architecture

```
                        ┌────────────────────────────┐
  End user ───chat────▶ │  Gemini Enterprise app UI  │
  (prompt + uploads)    └────────────┬───────────────┘
                                     │ IAM-authenticated invoke
                                     ▼
              ┌─────────────────────────────────────────────┐
              │  Vertex AI Agent Engine  (private: PSC       │
              │  interface, runs AS the agent SA)            │
              │                                              │
              │   Orchestrator (ADK root agent)              │
              │    ├── Image Manipulation Agent              │
              │    │     └─ aspect-ratio variants + HTML     │
              │    │        gallery (gemini image model,     │
              │    │        global endpoint)                 │
              │    ├── Video Processing Agent                │
              │    │     └─ collaborative prompt → image-to- │
              │    │        video (Veo, global endpoint)     │
              │    └── Color Correction Agent                │
              │          └─ brand-color grading (grounded    │
              │             on brand-assets bucket)          │
              └───────────────┬──────────────────────────────┘
                              │ agent SA (objectUser / objectViewer)
                              ▼
   ┌──────────────┐  ┌───────────────┐  ┌──────────────┐  ┌──────────────┐
   │ uploads      │  │ brand-assets  │  │ outputs      │  │ staging      │
   │ (transient,  │  │ (read-only    │  │ (results +   │  │ (deploy      │
   │  30-day TTL) │  │  grounding)   │  │  galleries)  │  │  artifacts)  │
   └──────────────┘  └───────────────┘  └──────┬───────┘  └──────────────┘
                                               │ objectViewer (optional)
                                               ▼
                                     Viewer Google Group
                              (authenticated storage.cloud.google.com links)
```

**Request flow.** A user chats with the registered agent in Gemini Enterprise.
The orchestrator identifies the user, captures any uploaded files into the
uploads bucket (preserving the original filename stem), and routes the request
to one of three worker agents. Workers call the Gemini image model or Veo on
the Vertex AI **`global`** endpoint and write results to the outputs bucket
under `{username}/{date}/` with descriptive filenames. Image results include a
self-contained HTML gallery; all links returned in chat are authenticated
`https://storage.cloud.google.com/...` URLs — they load only for members of
the (optional) viewer group and return 403 for anyone else.

**Infrastructure (Terraform modules, applied in dependency order):**

```
apis  ─▶  network  ─▶  iam  ─▶  storage  ─▶  agent_engine
```

| Module | What it creates |
|---|---|
| `apis` | Enables `aiplatform`, `storage`, `compute`, `discoveryengine`, `iamcredentials`, `serviceusage`, `cloudresourcemanager` |
| `network` | One VPC + regional subnet (Private Google Access on) + a PSC **network attachment** — the private interface target for Agent Engine. Cloud NAT only if `enable_cloud_nat = true` |
| `iam` | The agent runtime SA (`roles/aiplatform.user` + `roles/logging.logWriter` + `roles/serviceusage.serviceUsageConsumer`), optional CI deploy SA, `actAs` for the deployer, and `roles/compute.networkAdmin` for the Google-managed Vertex AI service agents (required so a private deploy can update the PSC attachment allowlist; emails derived from the project number, agents force-provisioned via `google_project_service_identity`) |
| `storage` | Four private buckets (uploads / brand-assets / outputs / staging) with member-level IAM only |
| `agent_engine` | `null_resource` + `local-exec` wrapper that runs `deployment/deploy_agent_engine.py` (there is no GA-native Terraform resource for Agent Engine), keyed on a source hash of `app/` so only code changes trigger a redeploy |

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
    deploy_agent_engine.py     # private Agent Engine deploy wrapper (the "deploy" step)
    requirements.txt           # runtime deps installed INTO the Agent Engine container
  terraform/                   # complete apply-able IaC tree
    versions.tf providers.tf variables.tf main.tf outputs.tf terraform.tfvars.example
    bootstrap/                 #   one-time remote-state bucket (local backend)
    modules/                   #   apis, network, iam, storage, agent_engine
    envs/dev/  envs/prod/      #   per-env *.tfvars + backend.tfvars
  pyproject.toml  uv.lock      # ADK project deps (dev/eval/lint tooling lives here)
  deployment_metadata.json     # WRITTEN BY the deploy step: holds the deployed resource id
```

---

## What you need to deploy

**A GCP project** with billing enabled — a brand-new empty project works; the
apply enables every API it needs. The principal running `terraform apply`
needs broad rights on that project (project Owner, or Editor plus the ability
to grant IAM roles and enable services).

**Tools on the apply host:**

| Tool | Why |
|------|-----|
| **Terraform** `>= 1.5` | Provisions all infra and triggers the agent deploy |
| **gcloud** (authenticated) | Application Default Credentials for Terraform + the deploy SDK |
| **Python** `>= 3.11, < 3.14` + **uv** | The Terraform deploy step shells out to `uv run python3 deployment/deploy_agent_engine.py` on this host, so `uv` must be on PATH (it runs against the locked project env — stale system-Python packages can't break the deploy) |
| **agents-cli** (`acli`) | Registers the deployed agent into Gemini Enterprise (step 4 only) |

Before you start:

1. **Authenticate and point ADC at the target project** (the quota-project step
   matters — stale ADC from another project causes confusing 403s):
   ```bash
   gcloud auth login
   gcloud auth application-default login
   gcloud config set project <PROJECT_ID>
   gcloud auth application-default set-quota-project <PROJECT_ID>
   ```
2. **Install the project deps on the apply host.** The deploy wrapper imports
   the agent (`app.agent_runtime_app:agent_runtime`) to generate its method
   schemas. Terraform invokes it via `uv run`, which resolves the locked
   project environment automatically — syncing up front just makes the first
   apply faster:
   ```bash
   uv sync
   ```
3. **Optional — viewer Google Group.** Humans read generated media only through
   a Google Group bound as `objectViewer` on the outputs/uploads buckets. Set
   its address as the `viewer_group_email` tfvar; leave it `""` to skip the
   binding (you can add it later).
4. **Optional — Gemini Enterprise app.** Needed only for step 4 (registration).
   You'll need the app's full resource name from the console.

---

## 1. Bootstrap the remote-state bucket

Terraform state lives in a versioned GCS bucket. `terraform/bootstrap/`
creates it using a **local** backend (run once), after which the main tree
uses it as its remote `gcs` backend:

```bash
cd terraform/bootstrap
terraform init
terraform apply \
  -var project_id=<PROJECT_ID> \
  -var state_bucket_name=<PROJECT_ID>-tfstate \
  -var location=<REGION>
```

Record the bucket name — it's the `bucket` value in the backend config below.

## 2. Provision everything (`init` → `plan` → `apply`)

Edit `terraform/envs/dev/backend.tfvars` (state bucket name) and
`terraform/envs/dev/dev.tfvars` — at minimum `project_id` and `region`; set
`deployer_principal` to the user/SA running apply (it's granted
`roles/iam.serviceAccountUser` on the agent SA so the deploy can run the agent
AS that SA), and `viewer_group_email` if the group exists. Then:

```bash
cd terraform
terraform init -backend-config=envs/dev/backend.tfvars
terraform plan  -var-file=envs/dev/dev.tfvars
terraform apply -var-file=envs/dev/dev.tfvars
```

One apply creates ~25 resources (APIs, VPC + PSC attachment, IAM, buckets) and
then deploys the agent — the Agent Engine step alone takes 5–10 minutes.

## 3. How the agent deploy works (and redeploys)

The `agent_engine` module's provisioner is keyed on a **hash of the `app/`
package, the runtime env vars, and `deployment/requirements.txt`**: unrelated
applies don't redeploy the agent; an edit under `app/`, an env-var change, or
a runtime dependency bump triggers a redeploy on the next apply. It runs, from
the repo root:

```bash
uv run python3 deployment/deploy_agent_engine.py \
  --project <PROJECT_ID> --location <AGENT_ENGINE_REGION> \
  --display-name 'marketing-media-orchestrator' \
  --service-account <agent-sa>@<PROJECT_ID>.iam.gserviceaccount.com \
  --network-attachment 'projects/<P>/regions/<R>/networkAttachments/<N>' \
  --staging-bucket <PROJECT_ID>-agent-engine-staging \
  --requirements-file deployment/requirements.txt \
  --env-vars 'GEMINI_LOCATION=global,MEDIA_UPLOADS_BUCKET=...,MEDIA_BRAND_BUCKET=...,MEDIA_OUTPUTS_BUCKET=...,IMAGE_MODEL=gemini-3.1-flash-image,VIDEO_MODEL=veo-3.1-generate-001,GOOGLE_GENAI_USE_VERTEXAI=TRUE'
```

The wrapper packages `./app`, sets `identity_type=SERVICE_ACCOUNT` and
`psc_interface_config` (this is what makes the runtime private), then
**updates-if-exists by display name** or creates. It writes the deployed
resource id to **`deployment_metadata.json`**, consumed by the register step.
You can also run it standalone with the same flags to redeploy without a full
apply.

> **Model location.** The image/video models are served from the Vertex AI
> `global` endpoint. The location is passed as the `GEMINI_LOCATION` runtime
> env var — **not** `GOOGLE_CLOUD_LOCATION`, which Agent Engine reserves and
> overwrites with the deploy region. The runtime also defaults to `global` if
> the var is absent.
>
> **Vertex backend.** `GOOGLE_GENAI_USE_VERTEXAI=TRUE` is set on the runtime by
> Terraform: newer `google-adk` releases otherwise default to the API-key
> Gemini backend and fail with "No API key was provided". Export it (plus
> `GOOGLE_CLOUD_PROJECT`) in your shell when running the agent or the
> integration tests locally.

## 4. Register the agent into Gemini Enterprise

```bash
agents-cli publish gemini-enterprise \
  --agent-runtime-id "$(python3 -c 'import json;print(json.load(open("deployment_metadata.json"))["remote_agent_engine_id"])')" \
  --gemini-enterprise-app-id projects/<NUM>/locations/global/collections/default_collection/engines/<APP> \
  --display-name "Marketing Media Orchestrator" \
  --description "Processes, edits, and generates marketing media from prompts + uploads + brand guidelines." \
  --registration-type adk
```

Notes:
- With `deployment_metadata.json` in the working directory the CLI can
  auto-detect the runtime id; passing it explicitly removes ambiguity in CI.
- **Two metadata schemas exist.** This repo's wrapper writes
  `remote_agent_engine_id` (`"deployment_target": "agent_engine"`). If you
  deploy via `agents-cli` instead, it writes `remote_agent_runtime_id`
  (`"deployment_target": "agent_runtime"`). Same resource, different key —
  match the key to whichever tool wrote the file.
- Re-running updates the existing registration (not an error).
- HTTP 403 → ensure your account has Discovery Engine Editor on the GE project.

## 5. Smoke test

1. Open the Gemini Enterprise app and chat with the registered orchestrator.
2. Upload an image and ask e.g. *"Resize this into every aspect ratio for our
   summer promo."* — routed to the Image Manipulation Agent.
3. Confirm artifacts landed privately under `{username}/{date}/`:
   ```bash
   gcloud storage ls gs://<PROJECT_ID>-marketing-media-outputs/<username>/<YYYY-MM-DD>/
   # expect: <slug>_<source>_<ts>.png variants  +  gallery_<slug>_<ts>.html
   ```
4. Open the gallery link from the chat reply — it loads for viewer-group
   members via their Google sign-in and returns 403 for anyone else.
5. Optionally exercise the Video agent (image → collaboratively crafted prompt
   → `.mp4`) and the Color Correction agent (apply brand colors).

---

## Security posture

- **No public storage:** all buckets have UBLA on and public access prevention
  `enforced`; IAM members are only `serviceAccount:` and (optionally) `group:`.
- **No public endpoint:** the runtime sits behind a PSC interface (network
  attachment created by the `network` module); no Cloud NAT unless opted in.
- **No API keys:** the agent authenticates as its own service account
  (`identity_type=SERVICE_ACCOUNT`); Gemini Enterprise invokes it via IAM;
  humans read outputs only through the viewer group binding.
- **Least privilege:** the agent SA holds `roles/aiplatform.user`,
  `roles/logging.logWriter`, `roles/serviceusage.serviceUsageConsumer`
  (custom-SA runtimes bill API calls to the project via
  `X-Goog-User-Project`, which requires it), and per-bucket object roles —
  nothing project-wide beyond that.

## Environments & cleanup

- **dev** vs **prod** differ only in `envs/<env>/*.tfvars` (project, labels,
  `force_destroy`) and `backend.tfvars` (state prefix). Switch with
  `terraform init -reconfigure -backend-config=envs/prod/backend.tfvars` and
  `-var-file=envs/prod/prod.tfvars`.
- **Teardown:** `terraform destroy -var-file=envs/dev/dev.tfvars`. The Agent
  Engine instance is created by the deploy wrapper (outside Terraform state) —
  if destroy doesn't remove it, delete it in the Vertex AI console / SDK and
  remove its Gemini Enterprise registration.
