terraform {
  required_version = ">= 1.6.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

locals {
  bucket_name = replace(var.domain_name, ".", "-")
  api_image   = var.api_image != "" ? var.api_image : "${var.region}-docker.pkg.dev/${var.project_id}/ml-em-foco/api:latest"
  services = [
    "artifactregistry.googleapis.com",
    "compute.googleapis.com",
    "firestore.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "run.googleapis.com",
    "storage.googleapis.com",
  ]
}

resource "google_project_service" "enabled" {
  for_each           = toset(local.services)
  service            = each.value
  disable_on_destroy = false
}

# --- Static Website Bucket (GCS) ---
resource "google_storage_bucket" "static_site" {
  name                        = "${local.bucket_name}-static"
  location                    = var.region
  uniform_bucket_level_access = true

  website {
    main_page_suffix = "index.html"
    not_found_page   = "index.html"
  }

  depends_on = [google_project_service.enabled]
}

resource "google_storage_bucket_iam_member" "public_read" {
  bucket = google_storage_bucket.static_site.name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

# --- Firestore (Native Mode) ---
resource "google_firestore_database" "default" {
  name        = "(default)"
  location_id = var.region
  type        = "FIRESTORE_NATIVE"

  depends_on = [google_project_service.enabled]
}

# --- Artifact Registry & Cloud Run API ---
resource "google_artifact_registry_repository" "api" {
  location      = var.region
  repository_id = "ml-em-foco"
  format        = "DOCKER"

  depends_on = [google_project_service.enabled]
}

resource "google_service_account" "api_sa" {
  account_id   = "ml-em-foco-api"
  display_name = "ML em Foco Subscriber API"
}

resource "google_project_iam_member" "api_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.api_sa.email}"
}

resource "google_cloud_run_v2_service" "api" {
  name     = "ml-em-foco-api"
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.api_sa.email

    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }

    containers {
      image = local.api_image
      env {
        name  = "PORTAL_BASE_URL"
        value = "https://${var.domain_name}"
      }
      env {
        name  = "FIRESTORE_COLLECTION"
        value = "subscribers"
      }
    }
  }

  depends_on = [google_project_service.enabled, google_firestore_database.default]
}

resource "google_cloud_run_v2_service_iam_member" "api_public" {
  location = google_cloud_run_v2_service.api.location
  name     = google_cloud_run_v2_service.api.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# --- Global External HTTPS Load Balancer (GCS /* + Cloud Run /api/*) ---
resource "google_compute_global_address" "portal_ip" {
  count      = var.enable_load_balancer ? 1 : 0
  name       = "ml-em-foco-ip"
  depends_on = [google_project_service.enabled]
}

resource "google_compute_managed_ssl_certificate" "portal_cert" {
  count = var.enable_load_balancer ? 1 : 0
  name  = "ml-em-foco-ssl"
  managed {
    domains = [var.domain_name]
  }
}

resource "google_compute_backend_bucket" "static_backend" {
  count       = var.enable_load_balancer ? 1 : 0
  name        = "ml-em-foco-static-backend"
  bucket_name = google_storage_bucket.static_site.name
  enable_cdn  = true
}

resource "google_compute_region_network_endpoint_group" "api_neg" {
  count                 = var.enable_load_balancer ? 1 : 0
  name                  = "ml-em-foco-api-neg"
  network_endpoint_type = "SERVERLESS"
  region                = var.region
  cloud_run {
    service = google_cloud_run_v2_service.api.name
  }
}

resource "google_compute_backend_service" "api_backend" {
  count                 = var.enable_load_balancer ? 1 : 0
  name                  = "ml-em-foco-api-backend"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  protocol              = "HTTP"

  backend {
    group = google_compute_region_network_endpoint_group.api_neg[0].id
  }
}

resource "google_compute_url_map" "portal_https" {
  count           = var.enable_load_balancer ? 1 : 0
  name            = "ml-em-foco-url-map"
  default_service = google_compute_backend_bucket.static_backend[0].id

  host_rule {
    hosts        = [var.domain_name]
    path_matcher = "portal-paths"
  }

  path_matcher {
    name            = "portal-paths"
    default_service = google_compute_backend_bucket.static_backend[0].id

    path_rule {
      paths   = ["/api/*"]
      service = google_compute_backend_service.api_backend[0].id
    }
  }
}

resource "google_compute_target_https_proxy" "portal_https_proxy" {
  count            = var.enable_load_balancer ? 1 : 0
  name             = "ml-em-foco-https-proxy"
  url_map          = google_compute_url_map.portal_https[0].id
  ssl_certificates = [google_compute_managed_ssl_certificate.portal_cert[0].id]
}

resource "google_compute_global_forwarding_rule" "portal_https" {
  count                 = var.enable_load_balancer ? 1 : 0
  name                  = "ml-em-foco-https-rule"
  ip_address            = google_compute_global_address.portal_ip[0].address
  port_range            = "443"
  target                = google_compute_target_https_proxy.portal_https_proxy[0].id
  load_balancing_scheme = "EXTERNAL_MANAGED"
}

# HTTP -> HTTPS redirect
resource "google_compute_url_map" "http_redirect" {
  count = var.enable_load_balancer ? 1 : 0
  name  = "ml-em-foco-http-redirect"
  default_url_redirect {
    https_redirect = true
    strip_query    = false
  }
}

resource "google_compute_target_http_proxy" "http_proxy" {
  count   = var.enable_load_balancer ? 1 : 0
  name    = "ml-em-foco-http-proxy"
  url_map = google_compute_url_map.http_redirect[0].id
}

resource "google_compute_global_forwarding_rule" "http_rule" {
  count                 = var.enable_load_balancer ? 1 : 0
  name                  = "ml-em-foco-http-rule"
  ip_address            = google_compute_global_address.portal_ip[0].address
  port_range            = "80"
  target                = google_compute_target_http_proxy.http_proxy[0].id
  load_balancing_scheme = "EXTERNAL_MANAGED"
}

# --- Workload Identity Federation for GitHub Actions ---
resource "google_service_account" "github_actions" {
  account_id   = "ml-em-foco-gha"
  display_name = "GitHub Actions Deployer (ML em Foco)"
}

resource "google_storage_bucket_iam_member" "gha_bucket_admin" {
  bucket = google_storage_bucket.static_site.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_project_iam_member" "gha_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_project_iam_member" "gha_cdn_invalidation" {
  project = var.project_id
  role    = "roles/compute.loadBalancerAdmin"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github-actions-pool"
  display_name              = "GitHub Actions Pool"
  depends_on                = [google_project_service.enabled]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github-oidc"
  display_name                       = "GitHub OIDC"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
  }

  attribute_condition = "assertion.repository == '${var.github_repository}'"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "gha_wif_binding" {
  service_account_id = google_service_account.github_actions.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}
