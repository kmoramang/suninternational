locals {
  acr_name = "${replace(var.name_prefix, "-", "")}${var.name_suffix}"
}

resource "azurerm_resource_group" "moramang" {
  name     = "${var.name_prefix}-rg"
  location = var.location
  tags     = var.tags
}

resource "azurerm_virtual_network" "moramang" {
  name                = "${var.name_prefix}-vnet"
  location            = azurerm_resource_group.moramang.location
  resource_group_name = azurerm_resource_group.moramang.name
  address_space       = var.vnet_address_space
  tags                = var.tags
}

resource "azurerm_subnet" "postgres" {
  name                 = "${var.name_prefix}-postgres"
  resource_group_name  = azurerm_resource_group.moramang.name
  virtual_network_name = azurerm_virtual_network.moramang.name
  address_prefixes     = [var.postgres_subnet_prefix]

  delegation {
    name = "postgres-flexible-server"

    service_delegation {
      name = "Microsoft.DBforPostgreSQL/flexibleServers"
      actions = [
        "Microsoft.Network/virtualNetworks/subnets/join/action",
      ]
    }
  }
}

resource "azurerm_subnet" "app_service" {
  name                 = "${var.name_prefix}-app"
  resource_group_name  = azurerm_resource_group.moramang.name
  virtual_network_name = azurerm_virtual_network.moramang.name
  address_prefixes     = [var.app_subnet_prefix]

  delegation {
    name = "app-service-vnet-integration"

    service_delegation {
      name = "Microsoft.Web/serverFarms"
      actions = [
        "Microsoft.Network/virtualNetworks/subnets/action",
      ]
    }
  }
}

resource "azurerm_subnet" "private_endpoints" {
  name                 = "${var.name_prefix}-private-endpoints"
  resource_group_name  = azurerm_resource_group.moramang.name
  virtual_network_name = azurerm_virtual_network.moramang.name
  address_prefixes     = [var.private_endpoint_subnet_prefix]
}

resource "azurerm_private_dns_zone" "postgres" {
  name                = "private.postgres.database.azure.com"
  resource_group_name = azurerm_resource_group.moramang.name
  tags                = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "postgres" {
  name                  = "${var.name_prefix}-postgres-link"
  resource_group_name   = azurerm_resource_group.moramang.name
  private_dns_zone_name = azurerm_private_dns_zone.postgres.name
  virtual_network_id    = azurerm_virtual_network.moramang.id
  registration_enabled  = false
  tags                  = var.tags
}

resource "azurerm_postgresql_flexible_server" "moramang" {
  name                          = "${var.name_prefix}-${var.name_suffix}-pg"
  resource_group_name           = azurerm_resource_group.moramang.name
  location                      = azurerm_resource_group.moramang.location
  version                       = "16"
  administrator_login           = var.postgres_admin_username
  administrator_password        = var.postgres_admin_password
  sku_name                      = var.postgres_sku_name
  storage_mb                    = var.postgres_storage_mb
  backup_retention_days         = var.postgres_backup_retention_days
  geo_redundant_backup_enabled  = false
  public_network_access_enabled = false
  delegated_subnet_id           = azurerm_subnet.postgres.id
  private_dns_zone_id           = azurerm_private_dns_zone.postgres.id
  tags                          = var.tags

  depends_on = [azurerm_private_dns_zone_virtual_network_link.postgres]
}

resource "azurerm_postgresql_flexible_server_database" "moramang" {
  name      = var.database_name
  server_id = azurerm_postgresql_flexible_server.moramang.id
  charset   = "UTF8"
  collation = "en_US.utf8"
}

resource "azurerm_postgresql_flexible_server_configuration" "require_tls" {
  name      = "require_secure_transport"
  server_id = azurerm_postgresql_flexible_server.moramang.id
  value     = "on"
}

resource "azurerm_container_registry" "moramang" {
  name                          = local.acr_name
  resource_group_name           = azurerm_resource_group.moramang.name
  location                      = azurerm_resource_group.moramang.location
  sku                           = "Premium"
  admin_enabled                 = false
  public_network_access_enabled = false
  export_policy_enabled         = false
  tags                          = var.tags
}

resource "azurerm_private_dns_zone" "acr" {
  name                = "privatelink.azurecr.io"
  resource_group_name = azurerm_resource_group.moramang.name
  tags                = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "acr" {
  name                  = "${var.name_prefix}-acr-link"
  resource_group_name   = azurerm_resource_group.moramang.name
  private_dns_zone_name = azurerm_private_dns_zone.acr.name
  virtual_network_id    = azurerm_virtual_network.moramang.id
  registration_enabled  = false
  tags                  = var.tags
}

resource "azurerm_private_dns_zone" "app_service" {
  name                = "privatelink.azurewebsites.net"
  resource_group_name = azurerm_resource_group.moramang.name
  tags                = var.tags
}

resource "azurerm_private_dns_zone_virtual_network_link" "app_service" {
  name                  = "${var.name_prefix}-app-link"
  resource_group_name   = azurerm_resource_group.moramang.name
  private_dns_zone_name = azurerm_private_dns_zone.app_service.name
  virtual_network_id    = azurerm_virtual_network.moramang.id
  registration_enabled  = false
  tags                  = var.tags
}

resource "azurerm_private_endpoint" "acr" {
  name                = "${var.name_prefix}-acr-endpoint"
  location            = azurerm_resource_group.moramang.location
  resource_group_name = azurerm_resource_group.moramang.name
  subnet_id           = azurerm_subnet.private_endpoints.id
  tags                = var.tags

  private_service_connection {
    name                           = "${var.name_prefix}-acr-connection"
    private_connection_resource_id = azurerm_container_registry.moramang.id
    subresource_names              = ["registry"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "acr-dns"
    private_dns_zone_ids = [azurerm_private_dns_zone.acr.id]
  }

  depends_on = [azurerm_private_dns_zone_virtual_network_link.acr]
}

resource "azurerm_private_endpoint" "app_service" {
  count = var.enable_container_app ? 1 : 0

  name                = "${var.name_prefix}-${var.name_suffix}-app-endpoint"
  location            = azurerm_resource_group.moramang.location
  resource_group_name = azurerm_resource_group.moramang.name
  subnet_id           = azurerm_subnet.private_endpoints.id
  tags                = var.tags

  private_service_connection {
    name                           = "${var.name_prefix}-${var.name_suffix}-app-connection"
    private_connection_resource_id = azurerm_linux_web_app.moramang[0].id
    subresource_names              = ["sites"]
    is_manual_connection           = false
  }

  private_dns_zone_group {
    name                 = "app-service-dns"
    private_dns_zone_ids = [azurerm_private_dns_zone.app_service.id]
  }

  depends_on = [azurerm_private_dns_zone_virtual_network_link.app_service]
}

resource "azurerm_service_plan" "moramang" {
  count = var.enable_container_app ? 1 : 0

  name                = "${var.name_prefix}-${var.name_suffix}-plan"
  resource_group_name = azurerm_resource_group.moramang.name
  location            = azurerm_resource_group.moramang.location
  os_type             = "Linux"
  sku_name            = var.app_service_sku_name
  tags                = var.tags
}

resource "azurerm_user_assigned_identity" "acr_pull" {
  count = var.enable_container_app ? 1 : 0

  name                = "${var.name_prefix}-${var.name_suffix}-pull"
  resource_group_name = azurerm_resource_group.moramang.name
  location            = azurerm_resource_group.moramang.location
  tags                = var.tags
}

resource "azurerm_role_assignment" "acr_pull" {
  count = var.enable_container_app ? 1 : 0

  scope                = azurerm_container_registry.moramang.id
  role_definition_name = "AcrPull"
  principal_id         = azurerm_user_assigned_identity.acr_pull[0].principal_id
  principal_type       = "ServicePrincipal"

  skip_service_principal_aad_check = true
}

resource "azurerm_linux_web_app" "moramang" {
  count = var.enable_container_app ? 1 : 0

  name                                           = "${var.name_prefix}-${var.name_suffix}-api"
  resource_group_name                            = azurerm_resource_group.moramang.name
  location                                       = azurerm_resource_group.moramang.location
  service_plan_id                                = azurerm_service_plan.moramang[0].id
  virtual_network_subnet_id                      = azurerm_subnet.app_service.id
  vnet_image_pull_enabled                        = true
  https_only                                     = true
  public_network_access_enabled                  = false
  client_affinity_enabled                        = false
  ftp_publish_basic_authentication_enabled       = false
  webdeploy_publish_basic_authentication_enabled = false
  tags                                           = var.tags

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.acr_pull[0].id]
  }

  app_settings = {
    WEBSITES_PORT             = "8000"
    DATABASE_URL              = var.database_app_password == null ? "" : "postgresql://${var.database_app_username}:${urlencode(var.database_app_password)}@${azurerm_postgresql_flexible_server.moramang.fqdn}:5432/${var.database_name}?sslmode=require"
    CONSENT_REGISTRY_URL      = var.consent_registry_url == null ? "" : var.consent_registry_url
    CONSENT_TIMEOUT_SECONDS   = "0.25"
    OTEL_ENABLED              = "false"
    OTEL_SERVICE_NAME         = "moramang-preferences"
    OTEL_TRACE_SAMPLING_RATIO = "0.1"
  }

  lifecycle {
    precondition {
      condition     = nonsensitive(var.database_app_password != null)
      error_message = "Set a secure database_app_password for the pre-created application database role."
    }

    precondition {
      condition     = var.consent_registry_url != null ? can(regex("^https://", var.consent_registry_url)) : false
      error_message = "Set the real HTTPS consent_registry_url before enabling the App Service."
    }

    precondition {
      condition     = var.image_tag != "replace-me"
      error_message = "Set image_tag to an immutable image already pushed to the private ACR."
    }
  }

  site_config {
    always_on                                     = true
    ftps_state                                    = "Disabled"
    minimum_tls_version                           = "1.2"
    scm_minimum_tls_version                       = "1.2"
    health_check_path                             = "/readyz"
    health_check_eviction_time_in_min             = 2
    container_registry_use_managed_identity       = true
    container_registry_managed_identity_client_id = azurerm_user_assigned_identity.acr_pull[0].client_id
    vnet_route_all_enabled                        = true

    application_stack {
      docker_image_name   = "${var.image_repository}:${var.image_tag}"
      docker_registry_url = "https://${azurerm_container_registry.moramang.login_server}"
    }
  }

  depends_on = [
    azurerm_postgresql_flexible_server_database.moramang,
    azurerm_postgresql_flexible_server_configuration.require_tls,
    azurerm_role_assignment.acr_pull,
  ]
}
