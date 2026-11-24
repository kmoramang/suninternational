variable "name_prefix" {
  description = "Short lowercase prefix for Azure resource names."
  type        = string
  default     = "moramang"

  validation {
    condition     = can(regex("^[a-z0-9-]{3,16}$", var.name_prefix))
    error_message = "name_prefix must contain 3-16 lowercase letters, digits, or hyphens."
  }
}

variable "name_suffix" {
  description = "Globally unique lowercase suffix used for public Azure resource names."
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9]{4,8}$", var.name_suffix))
    error_message = "name_suffix must contain 4-8 lowercase letters or digits."
  }
}

variable "location" {
  description = "Azure region for the resource group, App Service, ACR, and PostgreSQL."
  type        = string
  default     = "southafricanorth"
}

variable "vnet_address_space" {
  description = "Address space for the private application and database network."
  type        = list(string)
  default     = ["10.42.0.0/16"]
}

variable "postgres_subnet_prefix" {
  description = "Dedicated subnet prefix delegated to PostgreSQL Flexible Server."
  type        = string
  default     = "10.42.1.0/24"
}

variable "app_subnet_prefix" {
  description = "Dedicated subnet prefix for App Service regional VNet integration."
  type        = string
  default     = "10.42.2.0/24"
}

variable "private_endpoint_subnet_prefix" {
  description = "Subnet prefix for the ACR private endpoint."
  type        = string
  default     = "10.42.3.0/24"
}

variable "postgres_admin_username" {
  description = "PostgreSQL server administrator login."
  type        = string
  default     = "moramang_admin"
}

variable "postgres_admin_password" {
  description = "PostgreSQL server administrator password. Supply through a secure variable source."
  type        = string
  sensitive   = true

  validation {
    condition     = nonsensitive(length(var.postgres_admin_password) >= 12)
    error_message = "postgres_admin_password must be at least 12 characters."
  }
}

variable "postgres_sku_name" {
  description = "PostgreSQL Flexible Server SKU; verify availability and pricing in the selected region."
  type        = string
  default     = "GP_Standard_D2ds_v5"
}

variable "postgres_storage_mb" {
  description = "Provisioned PostgreSQL storage in MiB."
  type        = number
  default     = 32768
}

variable "postgres_backup_retention_days" {
  description = "Automated PostgreSQL backup retention (7-35 days)."
  type        = number
  default     = 7
}

variable "database_name" {
  description = "Application PostgreSQL database name."
  type        = string
  default     = "moramang"
}

variable "database_app_username" {
  description = "Pre-created, least-privilege PostgreSQL role used by the API."
  type        = string
  default     = "moramang_app"
}

variable "database_app_password" {
  description = "Password for the pre-created application database role."
  type        = string
  sensitive   = true
  default     = null
  nullable    = true

  validation {
    condition     = var.database_app_password == null ? true : nonsensitive(length(var.database_app_password) >= 12)
    error_message = "When set, database_app_password must be at least 12 characters."
  }
}

variable "consent_registry_url" {
  description = "HTTPS URL of the real, reachable consent registry; never use the local mock."
  type        = string
  default     = null
  nullable    = true

  validation {
    condition     = var.consent_registry_url == null ? true : can(regex("^https://", var.consent_registry_url))
    error_message = "When set, consent_registry_url must use HTTPS."
  }
}

variable "image_repository" {
  description = "Container repository name in ACR."
  type        = string
  default     = "moramang-api"
}

variable "image_tag" {
  description = "Immutable image tag already pushed to ACR before enabling the App Service."
  type        = string
  default     = "replace-me"
}

variable "app_service_sku_name" {
  description = "Linux App Service plan SKU; verify availability and price before deployment."
  type        = string
  default     = "P1v4"
}

variable "enable_container_app" {
  description = "Create the App Service only after the database app role and ACR image are ready."
  type        = bool
  default     = false
}

variable "tags" {
  description = "Required governance and cost-allocation tags applied to Azure resources."
  type        = map(string)

  validation {
    condition = alltrue([
      for key in ["owner", "service", "environment", "cost_centre"] :
      try(length(trimspace(var.tags[key])) > 0, false)
    ])
    error_message = "tags must include non-empty owner, service, environment, and cost_centre values."
  }
}
