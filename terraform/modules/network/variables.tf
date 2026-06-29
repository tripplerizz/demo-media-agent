variable "project_id" {
  description = "GCP project for the network resources."
  type        = string
}

variable "region" {
  description = "Region for the subnet, PSC network attachment, and optional NAT."
  type        = string
}

variable "network_name" {
  description = "Name of the VPC (subnet, PSC, router/NAT derive their names from this)."
  type        = string
}

variable "subnet_cidr" {
  description = "Primary IPv4 CIDR for the regional subnet."
  type        = string
}

variable "enable_cloud_nat" {
  description = "Whether to create Cloud Router + Cloud NAT for outbound internet egress."
  type        = bool
  default     = false
}
