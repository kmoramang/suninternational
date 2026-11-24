output "resource_group_name" {
  description = "Azure resource group containing the Terraform-managed foundation."
  value       = azurerm_resource_group.moramang.name
}

output "acr_login_server" {
  description = "Private ACR login server; pushes require an authorized identity on a network with VNet access."
  value       = azurerm_container_registry.moramang.login_server
}

output "postgres_fqdn" {
  description = "Private PostgreSQL endpoint reachable from the linked VNet."
  value       = azurerm_postgresql_flexible_server.moramang.fqdn
}

output "app_service_default_hostname" {
  description = "Private HTTPS App Service hostname when enable_container_app is true; resolve it from the VNet or a connected network."
  value       = try(azurerm_linux_web_app.moramang[0].default_hostname, null)
}
