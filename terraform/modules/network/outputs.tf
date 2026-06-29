output "network_id" {
  description = "ID of the VPC network."
  value       = google_compute_network.vpc.id
}

output "network_self_link" {
  description = "Self link of the VPC network."
  value       = google_compute_network.vpc.self_link
}

output "subnet_id" {
  description = "ID of the regional subnet."
  value       = google_compute_subnetwork.subnet.id
}

output "network_attachment_id" {
  description = "Full ID of the PSC network attachment (projects/<p>/regions/<r>/networkAttachments/<n>) — passed to the Agent Engine deploy wrapper for private connectivity."
  value       = google_compute_network_attachment.agent_psc.id
}
