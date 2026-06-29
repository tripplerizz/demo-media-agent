# Expose the enabled-services map so dependents can reference it / depends_on it.
output "enabled_services" {
  description = "Map of service name -> google_project_service resource."
  value       = google_project_service.enabled
}

output "enabled" {
  description = "Convenience flag (always true) others can depend on once APIs are enabled."
  value       = true
  depends_on  = [google_project_service.enabled]
}
