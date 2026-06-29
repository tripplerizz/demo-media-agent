output "uploads_bucket_name" {
  description = "Name of the uploads bucket."
  value       = google_storage_bucket.uploads.name
}

output "brand_bucket_name" {
  description = "Name of the brand-assets bucket."
  value       = google_storage_bucket.brand.name
}

output "outputs_bucket_name" {
  description = "Name of the outputs bucket."
  value       = google_storage_bucket.outputs.name
}

output "staging_bucket_name" {
  description = "Name of the staging bucket."
  value       = google_storage_bucket.staging.name
}

output "bucket_urls" {
  description = "Map of bucket short-name -> gs:// URL."
  value = {
    uploads = google_storage_bucket.uploads.url
    brand   = google_storage_bucket.brand.url
    outputs = google_storage_bucket.outputs.url
    staging = google_storage_bucket.staging.url
  }
}
