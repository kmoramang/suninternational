# Local Docker stack with Terraform

This root is an optional alternative to `docker compose` for bringing up the six-service local stack. Compose remains the recommended default: it has first-class service health ordering and is simpler for routine orchestration. Terraform is useful when you specifically want to manage Docker containers, networks, images, and named volumes as infrastructure resources.

Run Terraform from this directory. The Docker provider uses the Docker CLI environment by default. To choose another Docker Engine endpoint, pass `-var 'docker_host=...'`; common values are `npipe:////./pipe/dockerDesktopLinuxEngine` for Docker Desktop's Linux engine on Windows and `unix:///var/run/docker.sock` for Linux/WSL.

```powershell
Set-Location infra\terraform\local
terraform init
terraform fmt -check
terraform validate
terraform plan
terraform apply
terraform output
```

The local stack exposes the same loopback ports and uses the same service images/configuration and observability bind mounts as Compose. The API and consent mock share the app image. Docker health checks are configured, but Terraform dependency ordering only ensures that dependency containers are created; it does not wait for them to become healthy as Compose does. The two stacks use the same host ports by default, so stop Compose or override the Terraform port variables before running both at once.

The PostgreSQL password and Grafana anonymous viewer access are intentionally local-development-only and are not production credentials. All published ports bind to `127.0.0.1`.

**Destructive lifecycle warning:** `terraform destroy` removes the containers, the Terraform-managed network, and all three named data volumes (PostgreSQL, Prometheus, and Tempo). The data in those volumes will be lost. Back up or preserve data before destroying this stack; do not share its state file. Pulled and built Docker images are intentionally kept locally.
