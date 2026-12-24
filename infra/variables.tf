variable "project_id" {
  description = "GCP Project ID"
  type        = string
}

variable "region" {
  description = "GCP region for Cloud Run, Artifact Registry, and Firestore"
  type        = string
  default     = "southamerica-east1"
}

variable "domain_name" {
  description = "Public domain/subdomain for the newsletter portal"
  type        = string
  default     = "ml.otuliao.com.br"
}

variable "github_repository" {
  description = "GitHub repository in 'owner/repo' format for Workload Identity Federation"
  type        = string
  default     = "TulioRossatto/ml-inference-newsletter"
}

variable "api_image" {
  description = "Container image URI for the Cloud Run subscriber API"
  type        = string
  default     = ""
}

variable "enable_load_balancer" {
  description = "Set true only if using Cloud Load Balancer instead of GitHub Pages (~$18/mo fixed)"
  type        = bool
  default     = false
}
