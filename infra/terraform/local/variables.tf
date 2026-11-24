variable "docker_host" {
  description = "Optional Docker Engine endpoint. Leave null to use the Docker CLI environment."
  type        = string
  default     = null
  nullable    = true
}

variable "api_port" {
  description = "Loopback host port for the API."
  type        = number
  default     = 8000
}

variable "consent_port" {
  description = "Loopback host port for the local consent mock."
  type        = number
  default     = 8081
}

variable "prometheus_port" {
  description = "Loopback host port for Prometheus."
  type        = number
  default     = 9090
}

variable "tempo_port" {
  description = "Loopback host port for Tempo."
  type        = number
  default     = 3200
}

variable "grafana_port" {
  description = "Loopback host port for Grafana."
  type        = number
  default     = 3000
}
