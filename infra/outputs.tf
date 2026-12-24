output "load_balancer_ip" {
  description = "Point DNS A record for ml.otuliao.com.br to this IP (only if enable_load_balancer=true)"
  value       = var.enable_load_balancer ? google_compute_global_address.portal_ip[0].address : "disabled (using GitHub Pages)"
}

output "static_bucket_name" {
  description = "Set as GitHub Variable GCP_STATIC_BUCKET"
  value       = google_storage_bucket.static_site.name
}

output "cloud_run_url" {
  description = "Direct Cloud Run URL for health checks"
  value       = google_cloud_run_v2_service.api.uri
}

output "wif_provider" {
  description = "Set as GitHub Variable GCP_WIF_PROVIDER"
  value       = google_iam_workload_identity_pool_provider.github.name
}

output "github_deploy_sa" {
  description = "Set as GitHub Variable GCP_SERVICE_ACCOUNT"
  value       = google_service_account.github_actions.email
}
