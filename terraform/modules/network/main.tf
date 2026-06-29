# modules/network — minimal private networking for Agent Engine (PRD §4.2).
#
# One VPC, one regional subnet, and a PSC network attachment that is the private
# interface target for Vertex AI Agent Engine (no public endpoint). Cloud NAT is
# optional and off by default (no outbound internet).

resource "google_compute_network" "vpc" {
  project                 = var.project_id
  name                    = var.network_name
  auto_create_subnetworks = false
}

resource "google_compute_subnetwork" "subnet" {
  project                  = var.project_id
  name                     = "${var.network_name}-subnet"
  region                   = var.region
  network                  = google_compute_network.vpc.id
  ip_cidr_range            = var.subnet_cidr
  private_ip_google_access = true
}

# PSC interface target for Agent Engine. ACCEPT_AUTOMATIC lets the Agent Engine
# managed producer create PSC interfaces into this subnet. This is in google-beta.
resource "google_compute_network_attachment" "agent_psc" {
  provider = google-beta

  project               = var.project_id
  region                = var.region
  name                  = "${var.network_name}-agent-psc"
  description           = "PSC interface target for the private Vertex AI Agent Engine runtime."
  connection_preference = "ACCEPT_AUTOMATIC"
  subnetworks           = [google_compute_subnetwork.subnet.id]
}

# ---- Optional Cloud NAT for controlled outbound internet egress ----

resource "google_compute_router" "router" {
  count = var.enable_cloud_nat ? 1 : 0

  project = var.project_id
  name    = "${var.network_name}-router"
  region  = var.region
  network = google_compute_network.vpc.id
}

resource "google_compute_router_nat" "nat" {
  count = var.enable_cloud_nat ? 1 : 0

  project = var.project_id
  name    = "${var.network_name}-nat"
  region  = var.region
  router  = google_compute_router.router[0].name

  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"

  log_config {
    enable = true
    filter = "ERRORS_ONLY"
  }
}
