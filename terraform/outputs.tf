# outputs.tf — root outputs.

output "uploads_bucket_name" {
  description = "Name of the user-upload bucket."
  value       = module.storage.uploads_bucket_name
}

output "brand_bucket_name" {
  description = "Name of the read-only brand-assets bucket."
  value       = module.storage.brand_bucket_name
}

output "outputs_bucket_name" {
  description = "Name of the generated-media outputs bucket."
  value       = module.storage.outputs_bucket_name
}

output "staging_bucket_name" {
  description = "Name of the Agent Engine staging bucket."
  value       = module.storage.staging_bucket_name
}

output "bucket_urls" {
  description = "Map of bucket short-name -> gs:// URL."
  value       = module.storage.bucket_urls
}

output "agent_sa_email" {
  description = "Email of the agent runtime service account."
  value       = module.iam.agent_sa_email
}

output "deploy_sa_email" {
  description = "Email of the optional Terraform/CI deploy service account (empty when not created)."
  value       = module.iam.deploy_sa_email
}

output "vpc_network_id" {
  description = "ID of the project VPC."
  value       = module.network.network_id
}

output "subnet_id" {
  description = "ID of the regional subnet hosting the PSC interface."
  value       = module.network.subnet_id
}

output "network_attachment_id" {
  description = "Full ID of the PSC network attachment (projects/<p>/regions/<r>/networkAttachments/<n>) passed to the Agent Engine deploy wrapper for private connectivity."
  value       = module.network.network_attachment_id
}

output "agent_engine_note" {
  description = "Operational note: Agent Engine has no native GA Terraform resource. The agent_engine module runs the SDK/ADK deploy wrapper; the resulting Agent Engine resource id is written by the deploy script to deployment_metadata.json and registered into Gemini Enterprise as a separate step (see README §register)."
  value       = "Agent Engine deployed via local-exec wrapper (deploy_triggered=${module.agent_engine.deploy_triggered}). Resource id is in deployment_metadata.json; register into Gemini Enterprise separately."
}
