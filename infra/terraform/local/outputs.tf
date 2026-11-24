output "api_url" {
  description = "Loopback URL for the Moramang API."
  value       = "http://127.0.0.1:${var.api_port}"
}

output "consent_mock_url" {
  description = "Loopback URL for the local-only consent fault-injection mock."
  value       = "http://127.0.0.1:${var.consent_port}"
}

output "prometheus_url" {
  value = "http://127.0.0.1:${var.prometheus_port}"
}

output "tempo_url" {
  value = "http://127.0.0.1:${var.tempo_port}"
}

output "grafana_url" {
  value = "http://127.0.0.1:${var.grafana_port}"
}
