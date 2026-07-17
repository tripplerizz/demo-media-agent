# modules/iam — service accounts + project-level role bindings + actAs.
#
# Least privilege:
#   - Agent SA gets only roles/aiplatform.user, roles/logging.logWriter, and
#     roles/serviceusage.serviceUsageConsumer at the project level. Bucket access
#     is granted per-bucket in the storage module (objectUser / objectViewer).
#   - The optional deploy SA gets the provisioning roles listed below.
#   - No public principals (allUsers / allAuthenticatedUsers) anywhere.

# ---- Agent runtime service account ----
resource "google_service_account" "agent" {
  project      = var.project_id
  account_id   = var.agent_sa_id
  display_name = "Marketing Media Agent runtime SA"
  description  = "Identity used by the Vertex AI Agent Engine runtime to call Gemini and access GCS."
}

# Agent SA: call Vertex AI Gemini endpoints + run on Agent Engine.
resource "google_project_iam_member" "agent_aiplatform_user" {
  project = var.project_id
  role    = "roles/aiplatform.user"
  member  = "serviceAccount:${google_service_account.agent.email}"
}

# Agent SA: write runtime logs to Cloud Logging. The runtime executes AS this
# custom SA, and the app's google-cloud-logging writes (e.g. register_feedback)
# need an explicit logWriter grant in a fresh project.
resource "google_project_iam_member" "agent_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = "serviceAccount:${google_service_account.agent.email}"
}

# Agent SA: a custom-SA Agent Engine runtime attaches this project as the quota
# project, so its API calls (e.g. GCS artifact saves) carry X-Goog-User-Project
# and are rejected with 403 unless the SA holds serviceusage.services.use.
resource "google_project_iam_member" "agent_serviceusage_consumer" {
  project = var.project_id
  role    = "roles/serviceusage.serviceUsageConsumer"
  member  = "serviceAccount:${google_service_account.agent.email}"
}

# ---- Optional Terraform / CI deploy service account ----
resource "google_service_account" "deploy" {
  count = var.create_deploy_sa ? 1 : 0

  project      = var.project_id
  account_id   = var.deploy_sa_id
  display_name = "Marketing Media Terraform/CI deploy SA"
  description  = "Identity used by CI/CD to provision infrastructure and deploy the agent."
}

locals {
  deploy_roles = [
    "roles/storage.admin",
    "roles/aiplatform.admin",
    "roles/discoveryengine.admin",
    "roles/iam.serviceAccountUser",
    "roles/compute.networkAdmin",
    "roles/serviceusage.serviceUsageConsumer",
  ]
}

resource "google_project_iam_member" "deploy_roles" {
  for_each = var.create_deploy_sa ? toset(local.deploy_roles) : toset([])

  project = var.project_id
  role    = each.value
  member  = "serviceAccount:${google_service_account.deploy[0].email}"
}

# ---- Google-managed Vertex AI service agents (private / PSC deploys) ----
# A private Agent Engine deploy makes Vertex AI update the subnet's PSC network
# attachment allowlist, which requires compute.networkAttachments.get/update on
# this project. Those calls are made by the Google-managed Vertex AI service
# agents (service-<PROJECT_NUMBER>@gcp-sa-aiplatform[-re].iam.gserviceaccount.com),
# which have no such permission by default in a new project. The emails are
# derived from the project number — never hardcode them.

data "google_project" "this" {
  project_id = var.project_id
}

# Service agents don't exist until provisioned; an IAM binding on a missing
# principal fails the apply. This triggers creation of the aiplatform service
# agents (primary + secondary, including the Reasoning Engine agent) up front.
resource "google_project_service_identity" "aiplatform" {
  provider = google-beta

  project = var.project_id
  service = "aiplatform.googleapis.com"
}

# The identity API reports success once provisioning is REQUESTED, but the
# service agents can take up to a minute to become visible to the IAM backend
# on a brand-new project. Binding immediately fails with "Service account ...
# does not exist" — give propagation a fixed head start.
resource "time_sleep" "aiplatform_sa_propagation" {
  create_duration = "60s"

  depends_on = [google_project_service_identity.aiplatform]
}

locals {
  # AI Platform Service Agent + Reasoning Engine (Agent Engine) Service Agent.
  # Keyed statically: the project number is unknown at plan time (the module's
  # depends_on defers the data source), and for_each keys must be known.
  vertex_ai_service_agents = {
    aiplatform    = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-aiplatform.iam.gserviceaccount.com"
    aiplatform_re = "serviceAccount:service-${data.google_project.this.number}@gcp-sa-aiplatform-re.iam.gserviceaccount.com"
  }
}

# roles/compute.networkAdmin per the PSC-interface setup docs. Narrow to a
# custom role with compute.networkAttachments.get/update if project policy
# forbids the predefined role.
resource "google_project_iam_member" "vertex_agents_network_admin" {
  for_each = local.vertex_ai_service_agents

  project = var.project_id
  role    = "roles/compute.networkAdmin"
  member  = each.value

  depends_on = [time_sleep.aiplatform_sa_propagation]
}

# ---- actAs: let the apply principal deploy Agent Engine running AS the agent SA ----
# Granted only when a deployer principal is supplied.
resource "google_service_account_iam_member" "deployer_act_as_agent" {
  count = var.deployer_principal != "" ? 1 : 0

  service_account_id = google_service_account.agent.name
  role               = "roles/iam.serviceAccountUser"
  member             = var.deployer_principal
}
