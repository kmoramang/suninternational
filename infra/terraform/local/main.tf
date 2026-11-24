locals {
  repository_root = abspath("${path.root}/../../..")
  application_source_files = toset(concat(
    ["Dockerfile", "requirements.txt"],
    tolist(fileset(local.repository_root, "service/**/*.py")),
    tolist(fileset(local.repository_root, "scripts/**/*.py")),
    tolist(fileset(local.repository_root, "slo/**")),
  ))
}

resource "docker_network" "moramang" {
  name = "moramang-terraform"
}

resource "docker_volume" "postgres_data" {
  name = "moramang-terraform-postgres-data"
}

resource "docker_volume" "prometheus_data" {
  name = "moramang-terraform-prometheus-data"
}

resource "docker_volume" "tempo_data" {
  name = "moramang-terraform-tempo-data"
}

resource "docker_image" "application" {
  name         = "moramang-local:terraform"
  keep_locally = true

  build {
    context = local.repository_root
  }

  triggers = {
    source = sha1(join("", [
      for file in local.application_source_files :
      filesha1("${local.repository_root}/${file}")
    ]))
  }
}

resource "docker_image" "postgres" {
  name         = "postgres:16-alpine"
  keep_locally = true
}

resource "docker_image" "prometheus" {
  name         = "prom/prometheus:v3.3.0"
  keep_locally = true
}

resource "docker_image" "tempo" {
  name         = "grafana/tempo:2.7.2"
  keep_locally = true
}

resource "docker_image" "grafana" {
  name         = "grafana/grafana:11.6.0"
  keep_locally = true
}

resource "docker_container" "postgres" {
  name  = "moramang-terraform-postgres"
  image = docker_image.postgres.image_id

  env = [
    "POSTGRES_DB=moramang",
    "POSTGRES_USER=moramang",
    "POSTGRES_PASSWORD=local-dev-only",
  ]

  mounts {
    source = docker_volume.postgres_data.name
    target = "/var/lib/postgresql/data"
    type   = "volume"
  }

  healthcheck {
    test         = ["CMD-SHELL", "pg_isready -U moramang -d moramang"]
    interval     = "5s"
    timeout      = "3s"
    retries      = 10
    start_period = "5s"
  }

  networks_advanced {
    name    = docker_network.moramang.name
    aliases = ["postgres"]
  }

  restart = "unless-stopped"
}

resource "docker_container" "consent" {
  name  = "moramang-terraform-consent"
  image = docker_image.application.image_id
  command = [
    "uvicorn",
    "service.consent_mock:app",
    "--host",
    "0.0.0.0",
    "--port",
    "8081",
  ]

  ports {
    internal = 8081
    external = var.consent_port
    ip       = "127.0.0.1"
  }

  healthcheck {
    test         = ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8081/healthz')"]
    interval     = "5s"
    timeout      = "3s"
    retries      = 10
    start_period = "5s"
  }

  networks_advanced {
    name    = docker_network.moramang.name
    aliases = ["consent"]
  }

  restart = "unless-stopped"
}

resource "docker_container" "api" {
  name  = "moramang-terraform-api"
  image = docker_image.application.image_id

  env = [
    "DATABASE_URL=postgresql://moramang:local-dev-only@moramang-terraform-postgres:5432/moramang",
    "CONSENT_REGISTRY_URL=http://moramang-terraform-consent:8081",
    "CONSENT_TIMEOUT_SECONDS=0.25",
    "OTEL_ENABLED=true",
    "OTEL_SERVICE_NAME=moramang-preferences",
    "OTEL_TRACE_SAMPLING_RATIO=0.1",
    "OTEL_EXPORTER_OTLP_ENDPOINT=http://moramang-terraform-tempo:4317",
    "OTEL_EXPORTER_OTLP_PROTOCOL=grpc",
  ]

  ports {
    internal = 8000
    external = var.api_port
    ip       = "127.0.0.1"
  }

  depends_on = [
    docker_container.postgres,
    docker_container.consent,
  ]

  networks_advanced {
    name    = docker_network.moramang.name
    aliases = ["api"]
  }

  restart = "unless-stopped"
}

resource "docker_container" "prometheus" {
  name  = "moramang-terraform-prometheus"
  image = docker_image.prometheus.image_id
  command = [
    "--config.file=/etc/prometheus/prometheus.yml",
    "--storage.tsdb.retention.time=7d",
    "--web.enable-lifecycle",
  ]

  mounts {
    source    = abspath("${local.repository_root}/observability/prometheus")
    target    = "/etc/prometheus"
    type      = "bind"
    read_only = true
  }

  mounts {
    source = docker_volume.prometheus_data.name
    target = "/prometheus"
    type   = "volume"
  }

  ports {
    internal = 9090
    external = var.prometheus_port
    ip       = "127.0.0.1"
  }

  depends_on = [docker_container.api]

  networks_advanced {
    name    = docker_network.moramang.name
    aliases = ["prometheus"]
  }

  restart = "unless-stopped"
}

resource "docker_container" "tempo" {
  name    = "moramang-terraform-tempo"
  image   = docker_image.tempo.image_id
  command = ["-config.file=/etc/tempo/tempo.yml"]

  mounts {
    source    = abspath("${local.repository_root}/observability/tempo/tempo.yml")
    target    = "/etc/tempo/tempo.yml"
    type      = "bind"
    read_only = true
  }

  mounts {
    source = docker_volume.tempo_data.name
    target = "/var/tempo"
    type   = "volume"
  }

  ports {
    internal = 3200
    external = var.tempo_port
    ip       = "127.0.0.1"
  }

  networks_advanced {
    name    = docker_network.moramang.name
    aliases = ["tempo"]
  }

  restart = "unless-stopped"
}

resource "docker_container" "grafana" {
  name  = "moramang-terraform-grafana"
  image = docker_image.grafana.image_id

  env = [
    "GF_AUTH_ANONYMOUS_ENABLED=true",
    "GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer",
    "GF_USERS_ALLOW_SIGN_UP=false",
  ]

  mounts {
    source    = abspath("${local.repository_root}/observability/grafana/provisioning")
    target    = "/etc/grafana/provisioning"
    type      = "bind"
    read_only = true
  }

  mounts {
    source    = abspath("${local.repository_root}/observability/grafana/dashboards")
    target    = "/var/lib/grafana/dashboards"
    type      = "bind"
    read_only = true
  }

  ports {
    internal = 3000
    external = var.grafana_port
    ip       = "127.0.0.1"
  }

  depends_on = [
    docker_container.prometheus,
    docker_container.tempo,
  ]

  networks_advanced {
    name    = docker_network.moramang.name
    aliases = ["grafana"]
  }

  restart = "unless-stopped"
}
