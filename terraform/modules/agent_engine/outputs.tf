output "deploy_triggered" {
  description = "The source hash that last triggered an Agent Engine deploy. The actual Agent Engine resource id is written by the deploy script to deployment_metadata.json and registered into Gemini Enterprise separately (README §register)."
  value       = local.source_hash
}
