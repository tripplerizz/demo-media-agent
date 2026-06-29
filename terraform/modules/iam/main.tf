# modules/iam — service accounts + project-level role bindings + actAs (PRD §8).
#
# Least privilege:
#   - Agent SA gets only roles/aiplatform.user at the project level. Bucket access
#     is granted per-bucket in the storage module (objectUser / objectViewer).
#   - The optional deploy SA gets the provisioning roles from PRD §8.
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

# ---- actAs: let the apply principal deploy Agent Engine running AS the agent SA ----
# Granted only when a deployer principal is supplied.
resource "google_service_account_iam_member" "deployer_act_as_agent" {
  count = var.deployer_principal != "" ? 1 : 0

  service_account_id = google_service_account.agent.name
  role               = "roles/iam.serviceAccountUser"
  member             = var.deployer_principal
}
