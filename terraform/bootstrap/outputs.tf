output "state_bucket_name" {
  description = "Name of the remote-state bucket. Use this as `bucket` in envs/<env>/backend.tfvars."
  value       = google_storage_bucket.tfstate.name
}

output "state_bucket_url" {
  description = "gs:// URL of the remote-state bucket."
  value       = google_storage_bucket.tfstate.url
}
