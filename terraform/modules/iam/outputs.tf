output "agent_sa_email" {
  description = "Email of the agent runtime service account."
  value       = google_service_account.agent.email
}

output "agent_sa_member" {
  description = "Agent SA as an IAM member string (serviceAccount:<email>)."
  value       = "serviceAccount:${google_service_account.agent.email}"
}

output "deploy_sa_email" {
  description = "Email of the optional deploy service account (empty string when not created)."
  value       = var.create_deploy_sa ? google_service_account.deploy[0].email : ""
}
