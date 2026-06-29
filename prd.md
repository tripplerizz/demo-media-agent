# Marketing Media Agentic System — Product Requirements Document

> A multi-agent system on Google Cloud that processes, edits, and generates marketing media from user prompts and brand guidelines, served through the Gemini Enterprise conversational UI.

> [!IMPORTANT]
> **This PRD is the implementation brief for Claude Code.** It is the authoritative specification for building the system. All infrastructure is provisioned with **Terraform** (no click-ops); every service is **authenticated** (no public/anonymous access); storage objects are **private**; and the Agent Engine runtime is **off the public internet**. See [§10 Implementation Handover](#10-implementation-handover-for-claude-code) for deliverables and acceptance criteria.

---

## Table of Contents
1. [Overview & Goals](#1-overview--goals)
2. [Architecture](#2-architecture)
3. [Agent Topology](#3-agent-topology)
4. [Security & Networking](#4-security--networking)
5. [Infrastructure as Code (Terraform)](#5-infrastructure-as-code-terraform)
6. [GCP Infrastructure Requirements](#6-gcp-infrastructure-requirements)
7. [Storage Structure & Conventions](#7-storage-structure--conventions)
8. [IAM & Roles](#8-iam--roles)
9. [Deployment Workflow](#9-deployment-workflow)
10. [Implementation Handover for Claude Code](#10-implementation-handover-for-claude-code)
11. [Assumptions & Open Questions](#11-assumptions--open-questions)

---

## 1. Overview & Goals

The Marketing Media Agentic System is a multi-agent application on Google Cloud Platform (GCP). A user interacts through the **Gemini Enterprise** conversational UI — sending text prompts and uploading media — and a fleet of specialized agents processes, edits, and generates the requested marketing assets against brand guidelines.

**Goals**
- Conversational, multi-agent media generation/editing grounded in brand assets.
- Secure-by-default: authenticated everywhere, private storage, private runtime.
- Fully reproducible infrastructure via Terraform.
- Clear, predictable storage layout and human-readable artifact names.

**Non-goals**
- Public/unauthenticated access of any kind.
- Manual (console/`gcloud`) provisioning of long-lived infrastructure.
- A public web frontend (the UI is Gemini Enterprise).

**Core components**
- **Frontend / UI:** Gemini Enterprise Platform (conversational UI; text prompts + media uploads).
- **Core framework:** GCP Agent Development Kit (ADK) in Python.
- **Runtime:** Vertex AI **Agent Engine** (hosts the ADK agents as scalable, private endpoints).
- **LLM backend:** Vertex AI Gemini models. Image editing uses **`gemini-3.1-flash-image`** and video generation uses **`veo-3.1-generate-001`**, both in the **`global`** location (see [§3](#3-agent-topology)).
- **Storage:** Google Cloud Storage (GCS).

---

## 2. Architecture

End users authenticate through Gemini Enterprise (SSO → IAM). Requests reach the **Agent Engine**, which runs inside the project's VPC via a **Private Service Connect (PSC) interface** — it has **no public endpoint**. The Orchestrator delegates to worker agents, which call Vertex AI Gemini and read/write GCS. All GCS buckets are private; human read access is granted only to a viewer Google Group.

```mermaid
flowchart TB
    user([Marketing User])
    subgraph ge[Gemini Enterprise]
        sso[SSO → IAM auth]
        ui[Conversational UI]
    end
    user -->|authenticated| sso --> ui

    subgraph vpc[Project VPC — no public internet]
        subgraph ae[Vertex AI Agent Engine — PSC interface]
            orch[Main Orchestrator Agent]
            vid[Video Processing Agent]
            col[Color Correction Agent]
            img[Image Manipulation Agent]
            orch --> vid
            orch --> col
            orch --> img
        end
    end
    ui -->|IAM-authenticated invoke| orch

    gemini[Vertex AI Gemini models]
    subgraph gcs[Google Cloud Storage — private, no public access]
        upl[(marketing-media-uploads)]
        brand[(marketing-brand-assets · read-only)]
        out[(marketing-media-outputs)]
    end

    ae -->|service account| gemini
    ae -->|objectUser| upl
    ae -->|objectViewer| brand
    ae -->|objectUser| out

    viewers([Viewer Google Group]) -.->|objectViewer| out
    out -.->|authenticated gallery link in response| user
```

> [!NOTE]
> Trust boundaries: (1) **SSO → IAM** between the user and Gemini Enterprise; (2) **IAM-authenticated invocation** between the UI and Agent Engine; (3) the **VPC + PSC** boundary keeping the runtime off the public internet; (4) **private buckets** reachable only by the agent service account and the viewer group.

---

## 3. Agent Topology

- **Main Orchestrator Agent:** Primary entry point. Responsible for intent analysis of user requests and task delegation to specialized worker agents. Additionally responsible for:
  - Resolving and sanitizing the requesting user's identity (email local-part) for use in artifact storage paths (see [§7.1](#71-object-path-convention)).
  - Capturing original upload filenames and propagating naming context (username, date, source filename stem) to worker agents so artifacts are stored and named consistently (see [§7.2–§7.3](#72-file-naming-convention-best-effort)).
- **Specialized Worker Agents:**
  - **Video Processing Agent:** Generates video from a starting image. It **helps the user craft an effective prompt** for their uploaded image, then runs the flow **starting image + prompt → output video**. Uses the **`veo-3.1-generate-001`** model in the **`global`** location (see the note below).
  - **Color Correction Agent:** Enforces brand guidelines and performs color adjustments.
  - **Image Manipulation Agent:** Resizes, enhances, and expands images. Its **primary job is to resize and fill out (outpaint) a source image into every aspect ratio supported by the Python client SDK's image config** (see the note below). Uses the **`gemini-3.1-flash-image`** model in the **`global`** location. After generating the variants, it **renders an HTML result gallery** (original image + all outfilled variants), hosts it on GCS, and links it in its response (see [§7.4](#74-result-gallery-html-page)).

> [!NOTE]
> **Image model & aspect ratios.** The Image Manipulation Agent calls **`gemini-3.1-flash-image`** via the Vertex AI **`global`** endpoint (`location="global"`). The set of target aspect ratios is **not hardcoded** — the agent enumerates and covers the **full set accepted by the Python client SDK's image config parameter** (`types.ImageConfig(aspect_ratio=...)`, passed via `GenerateContentConfig(image_config=...)`), so coverage stays in sync as the SDK evolves. Known values are illustrative, not exhaustive: `1:1`, `16:9`, `9:16`, `4:3`, `3:4`, `3:2`, `2:3`, `5:4`, `4:5`, `21:9`.

> [!NOTE]
> **Video model & flow.** The Video Processing Agent generates video with **`veo-3.1-generate-001`** via the Vertex AI **`global`** endpoint (`location="global"`). The interaction is **collaborative prompt-crafting**: given the user's uploaded **starting image**, the agent proposes and refines a generation prompt, then runs **starting image + prompt → output video**. The resulting video is stored per [§7](#7-storage-structure--conventions) and returned as an authenticated GCS link.

---

## 4. Security & Networking

> [!IMPORTANT]
> Three non-negotiable rules: **(1)** every service requires authentication — no API keys, no `allUsers`/`allAuthenticatedUsers`; **(2)** GCS objects are private — readable only by principals with bucket-viewer access; **(3)** the Agent Engine is off the public internet.

### 4.1 Authentication (all services)
- **End users** authenticate to **Gemini Enterprise via SSO**, mapped to Google Cloud **IAM** identities.
- **Agent Engine invocations are IAM-authenticated** — the calling identity must hold the required role; there is no unauthenticated invocation path.
- **Service-to-service** calls (Agent Engine → Vertex AI Gemini, → GCS) use a dedicated **service account** identity ([§8](#8-iam--roles)).
- **No API keys** are used for service auth. **No `allUsers` or `allAuthenticatedUsers`** IAM bindings exist on any resource.

### 4.2 Private networking
- The Agent Engine is deployed with a **Private Service Connect (PSC) interface** attached to a single project **VPC + subnet**, so the runtime is **off the public internet** and egress is controlled.
- Networking is intentionally **minimal** for a new project: one VPC, one regional subnet, the PSC interface — nothing more.
- **Cloud NAT is optional** — add it only if a worker agent must reach an external (internet) API. Default: no outbound internet.
- **VPC Service Controls are not used** in this baseline. They are noted as a **future hardening option** (an org-level perimeter around `aiplatform` and `storage`) if data-exfiltration controls become a requirement.

### 4.3 Data privacy (GCS)
- **Uniform bucket-level access (UBLA) = enabled** on all buckets (no per-object ACLs).
- **Public access prevention = `enforced`** on all buckets — buckets can never be made public.
- **Human read access** is granted **only** to a viewer **Google Group** (e.g. `gcp-marketing-media-viewers@<domain>`) via `roles/storage.objectViewer`. Objects are **not** visible to anyone outside this group (plus the agent service account).
- The **agent service account** uses scoped `roles/storage.objectUser` for read/write on the buckets it operates on.
- **CMEK** (customer-managed encryption keys) is available as an optional enhancement; the baseline uses Google-managed encryption.

---

## 5. Infrastructure as Code (Terraform)

> [!IMPORTANT]
> All GCP infrastructure **and** the agent deployment are managed by **Terraform**. There is no manual provisioning.

### 5.1 Principles (best practices)
- **Remote state** in a dedicated GCS backend bucket, with object-versioning and state locking.
- **Pinned versions** — `required_version` and pinned `google` / `google-beta` provider versions.
- **No hardcoded values** — project, region, group names, etc. come from `variables.tf` / `*.tfvars`.
- **Modular** layout with **least-privilege** IAM and consistent resource **labels**.
- **`plan` before `apply`**, executed through **CI/CD** (e.g. Cloud Build) with a deploy service account.

### 5.2 Module / file layout (representative)
```
terraform/
  versions.tf            # required_version, google/google-beta providers, GCS backend
  variables.tf
  outputs.tf
  main.tf
  terraform.tfvars.example
  modules/
    apis/                # google_project_service for all required APIs
    network/             # VPC, subnet, PSC interface for Agent Engine
    storage/             # 3 buckets: UBLA, public_access_prevention=enforced, lifecycle, IAM
    iam/                 # service accounts + scoped role bindings + viewer group binding
    agent_engine/        # null_resource/local-exec (or Cloud Build) wrapping ADK/Vertex SDK deploy
  envs/
    dev/                 # dev tfvars + backend config
    prod/                # prod tfvars + backend config
```

### 5.3 Agent deployment via Terraform
There is **no reliably-GA native Terraform resource** for Vertex AI Agent Engine / Reasoning Engine. The `agent_engine` module therefore wraps the **ADK / Vertex AI SDK deploy** in a `null_resource` + `local-exec` provisioner (or a triggered **Cloud Build** job), keyed on the packaged agent **artifact/version** so a new build triggers a redeploy.

> [!NOTE]
> Because the agent deploy is wrapped in Terraform, **agent-code releases run through `terraform apply`**. This couples code releases to Terraform runs by design — keep the trigger keyed on a version/artifact hash so unrelated `apply`s don't redeploy the agent.

---

## 6. GCP Infrastructure Requirements

All APIs are enabled **via Terraform** (the `apis` module), not manually.

| API | Purpose |
| --- | --- |
| `aiplatform.googleapis.com` | Vertex AI (Gemini models + Agent Engine) |
| `storage.googleapis.com` | Cloud Storage |
| `discoveryengine.googleapis.com` | Discovery Engine (Gemini Enterprise) |
| `serviceusage.googleapis.com` | Service Usage |
| `iamcredentials.googleapis.com` | IAM Service Account Credentials |
| `compute.googleapis.com` | VPC, subnet, Private Service Connect |
| `cloudresourcemanager.googleapis.com` | Project/IAM management for Terraform |

---

## 7. Storage Structure & Conventions

Create the following logical bucket structures (all private — see [§4.3](#43-data-privacy-gcs)):
- `gs://marketing-media-uploads`: Transient storage for user-uploaded input files. Objects are stored under a `{username}/{date}/` prefix ([§7.1](#71-object-path-convention)), preserving the original upload filename. Lifecycle management rules applied.
- `gs://marketing-brand-assets`: Grounding data (e.g., brand logos, color palettes, fonts). Configured **read-only** for the agent service account. **Flat layout — exempt** from the `{username}/{date}/` convention (shared grounding data, not per-user).
- `gs://marketing-media-outputs`: Destination for final generated or modified media assets. Artifacts are stored under a `{username}/{date}/` prefix ([§7.1](#71-object-path-convention)). This includes the **HTML result gallery** ([§7.4](#74-result-gallery-html-page)).

### 7.1 Object Path Convention
All agent-written objects in the `uploads` and `outputs` buckets MUST follow the path:

`gs://<bucket>/<username>/<date>/<filename>`

- `<username>`: sanitized local-part of the requesting user's email — lowercased, with any character outside `[a-z0-9._-]` replaced with `-`. Example: `Jane.Doe@corp.com` → `jane.doe`.
- `<date>`: the request date in ISO-8601 `YYYY-MM-DD` format, **UTC**.
- `<filename>`: the artifact filename, named per [§7.2](#72-file-naming-convention-best-effort).
- `gs://marketing-brand-assets` is exempt from this convention (flat, read-only, shared grounding data).

Example: `gs://marketing-media-outputs/jane.doe/2026-06-22/summer-promo_logo-resized_20260622T141503.png`

### 7.2 File Naming Convention (best-effort)
The agent SHALL make a best effort to give every artifact a descriptive, human-readable name rather than an opaque ID. Default pattern:

`<slug>_<source>_<timestamp>.<ext>`

- `<slug>`: short kebab-case description derived from the user's intent/task (e.g. `summer-promo`, `hero-banner-resize`). Truncate to a sane length.
- `<source>`: derived from the **original uploaded filename's stem** when the artifact originates from or transforms an uploaded file (e.g. upload `logo.png` → `logo`, plus an operation hint such as `logo-resized`). Omit this segment when there is no source file.
- `<timestamp>`: compact UTC timestamp `YYYYMMDDThhmmss`, included to guarantee uniqueness within a day-directory and avoid overwriting prior artifacts.
- `<ext>`: the correct extension for the media type produced.
- All segments are lowercased; any character outside `[a-z0-9._-]` is replaced with `-`.

### 7.3 Handling User Uploads
When a user uploads a file from their local machine via the Gemini Enterprise UI, the orchestrator MUST capture the **original filename** from the upload metadata and use its stem to seed `<source>` (and the stored upload object name). The original file is persisted to:

`gs://marketing-media-uploads/<username>/<date>/<original-stem>_<timestamp>.<ext>`

This preserves provenance and lets downstream output names reference the source file. If the original filename is unavailable, the agent falls back to a generated slug and logs the fallback.

### 7.4 Result Gallery (HTML page)
After generating and uploading the aspect-ratio variants, the Image Manipulation Agent renders a **single HTML result gallery**, uploads it to GCS, and links it in its Gemini Enterprise response so the user can view the **original image and every outfilled variant** in one place.

- **Contents:** the source/original image plus every generated aspect-ratio variant, each shown with its label (e.g. `16:9`) and a per-image **copy-link** control.
- **Design:** simple and clean — **mainly white background**, a responsive image grid, readable labels. No external fonts, CSS frameworks, or CDN dependencies.
- **Self-contained:** all CSS and JavaScript are **inlined** into the single `.html` file. Separate `.css`/`.js` assets do **not** load reliably when an HTML object is served from GCS behind authentication, so the page must be one self-contained file (this is the pattern the `visualize_plan` skill produces).
- **Copy links:** each image has an **easy "Copy link" button** (client-side `navigator.clipboard`) that copies that image's **authenticated GCS URI** — `https://storage.cloud.google.com/<bucket>/<object>` — so the user can share or download it. Include a direct "Open / download" anchor per image as well.
- **Storage & naming:** the gallery is itself an artifact, stored under the standard convention with `Content-Type: text/html` (so it renders inline rather than downloading):
  `gs://marketing-media-outputs/<username>/<date>/gallery_<slug>_<timestamp>.html`
- **Access (private):** the gallery page and the images it references are **private** ([§4.3](#43-data-privacy-gcs)) — only the agent service account and members of the viewer Google Group can open them via the authenticated URL. Because `https://storage.cloud.google.com/...` uses the viewer's Google sign-in session, an authorized user's browser loads the embedded `<img>` objects and the page itself with their own credentials.
- **External sharing (optional):** to share with someone outside the viewer group, or to enable no-sign-in download, the agent MAY mint short-lived **V4 signed URLs** for the gallery and/or images instead of the authenticated URI.
- **Response:** the agent's chat reply includes the gallery's authenticated GCS link as the primary call-to-action ("View all aspect ratios"), plus the link to the original image.

---

## 8. IAM & Roles

Principle of least privilege. **No public principals** (`allUsers` / `allAuthenticatedUsers`) appear in any binding.

| Identity | Role(s) | Scope / Purpose |
| --- | --- | --- |
| **Agent service account** (`my-agent-sa`) | `roles/aiplatform.user` | Call Vertex AI Gemini model endpoints + run on Agent Engine |
| | `roles/storage.objectUser` | Scoped read/write on `marketing-media-uploads` and `marketing-media-outputs` |
| | `roles/storage.objectViewer` | Read-only on `marketing-brand-assets` |
| **Viewer Google Group** (`gcp-marketing-media-viewers@`) | `roles/storage.objectViewer` | Human read access to output (and uploads as needed) buckets — the **only** way people view objects |
| **Terraform deploy SA** (CI/CD) | `roles/storage.admin`, `roles/aiplatform.admin`, `roles/discoveryengine.admin`, `roles/iam.serviceAccountUser`, `roles/compute.networkAdmin`, `roles/serviceusage.serviceUsageConsumer` | Provision infrastructure and deploy the agent |
| **Developer/Admin** (humans) | `roles/aiplatform.admin`, `roles/storage.admin`, `roles/discoveryengine.admin`, `roles/iam.serviceAccountUser`, `roles/serviceusage.serviceUsageConsumer` | Day-to-day administration |

> [!NOTE]
> `roles/storage.objectUser` already covers objects at any `{username}/{date}/` prefix, so the path convention in [§7.1](#71-object-path-convention) requires **no additional IAM** — object prefixes are not separate IAM resources.

---

## 9. Deployment Workflow

Terraform-first, ordered:

1. **Bootstrap state** — create the remote-state GCS bucket (versioned) and configure the backend.
2. **Provision infra** — `terraform init` → `plan` → `apply` for, in dependency order: `apis` → `network` (VPC, subnet, PSC) → `storage` (private buckets) → `iam` (service accounts, role bindings, viewer group).
3. **Build & deploy agents** — package the ADK Orchestrator and worker agents; the `agent_engine` module deploys them to **Vertex AI Agent Engine** (PSC interface, private) via the SDK/ADK wrapper.
4. **Register in Gemini Enterprise** — register the deployed agent into the target Gemini Enterprise app so it is reachable from the conversational UI.
5. **Smoke test** — through the Gemini Enterprise UI: send a prompt + upload, confirm an authenticated round-trip and that an artifact lands at the correct `{username}/{date}/` path with a descriptive name.

---

## 10. Implementation Handover for Claude Code

### Deliverables
- **`terraform/`** — complete, `apply`-able tree per [§5.2](#52-module--file-layout-representative): `apis`, `network` (VPC/subnet/PSC), `storage` (private buckets), `iam`, `agent_engine` (deploy wrapper), with `envs/dev` and `envs/prod` tfvars and a remote GCS backend.
- **Agent source** — ADK Python project: Main Orchestrator + Video / Color Correction / Image Manipulation worker agents, including identity sanitization, upload-filename capture, and the [§7](#7-storage-structure--conventions) path/naming logic.
- **`README.md`** — bootstrap → apply → deploy → register → smoke-test runbook.

### Acceptance criteria
- [ ] No bucket allows public access — UBLA enabled and public access prevention `enforced`; no `allUsers`/`allAuthenticatedUsers` bindings anywhere.
- [ ] Human object access is only via the viewer Google Group (`roles/storage.objectViewer`).
- [ ] The Agent Engine has **no public endpoint** — reachable only via the PSC interface inside the VPC.
- [ ] All invocations are **IAM-authenticated**; no API keys are used for service auth.
- [ ] `terraform plan`/`apply` provisions all infra and deploys the agent reproducibly from a clean project.
- [ ] Generated and uploaded artifacts land at `gs://<bucket>/<username>/<date>/...` with descriptive, best-effort names; uploads preserve the original filename stem.
- [ ] The Image Manipulation Agent resizes/fills a source image into **every aspect ratio supported by the Python client SDK** image config, using `gemini-3.1-flash-image` in the `global` location.
- [ ] The Image Manipulation Agent uploads a **self-contained HTML result gallery** (white, minimal, original + all variants, per-image copy-link buttons for the authenticated GCS URI) to the outputs bucket with `Content-Type: text/html`, and links it in the chat response; the gallery and images remain private (no public access).
- [ ] The Video Processing Agent **helps the user craft a prompt** for their uploaded starting image and generates a video via **starting image + prompt → output video** using `veo-3.1-generate-001` in the `global` location; the output video is stored under the `{username}/{date}/` convention and returned as an authenticated GCS link.

---

## 11. Assumptions & Open Questions

- **Project & region** — target GCP project ID and region are provided as Terraform variables (assumed a **new, empty project**).
- **Viewer group** — the Google Group for human read access (e.g. `gcp-marketing-media-viewers@<domain>`) exists or is created out-of-band; its address is a variable.
- **Outbound internet** — assumed **not required** by worker agents; if it is, add Cloud NAT in the `network` module ([§4.2](#42-private-networking)).
- **Encryption** — Google-managed keys in the baseline; switch to CMEK if mandated.
- **Gemini Enterprise app** — assumed to already exist (or be created) as the registration target for the deployed agent.
