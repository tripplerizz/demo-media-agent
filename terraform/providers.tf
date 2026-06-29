# providers.tf — provider configuration.
#
# No credentials are hardcoded: authentication is supplied by the environment
# (Application Default Credentials / a CI deploy service account). project and
# region come exclusively from variables (PRD §5.1 — no hardcoded values).

provider "google" {
  project = var.project_id
  region  = var.region
}

provider "google-beta" {
  project = var.project_id
  region  = var.region
}
