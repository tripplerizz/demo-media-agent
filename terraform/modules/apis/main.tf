# modules/apis — enable all required Google APIs (PRD §6).
#
# disable_on_destroy = false so tearing down this config never disables APIs that
# other workloads in the project might rely on.

resource "google_project_service" "enabled" {
  for_each = toset(var.services)

  project = var.project_id
  service = each.value

  disable_on_destroy         = false
  disable_dependent_services = false
}
