# Azure foundation and container deployment shape

This root is a reviewable Azure deployment template, not a deployed environment. It defines a resource group, private VNet, private ACR endpoint, private PostgreSQL Flexible Server and database, and a Linux App Service container target. It does not configure Azure DevOps service connections, build/push the image, deploy the real consent registry, or apply any changes.

## Prerequisites and safeguards

- An Azure subscription with permissions to create resource groups, networking, private DNS, PostgreSQL, ACR, App Service, and role assignments.
- Azure CLI login (`az login`) or an approved workload identity/service principal. Use `ARM_*` environment variables or your organization’s workload-identity mechanism; do not put credentials in this directory.
- A globally unique 4-8 character lowercase alphanumeric `name_suffix`.
- Non-empty `owner`, `service`, `environment`, and `cost_centre` tags for cost allocation and ownership.
- A real HTTPS consent-registry endpoint reachable by the app. The local consent mock is not suitable for Azure.
- A secure remote Terraform state container. The configured `azurerm` backend is intentionally partial: create the storage account/container out-of-band, restrict access, enable storage encryption and versioning/soft delete, and initialize with `-backend-config` flags or a protected backend config file outside the repository. Never use a shared local state file.
- A self-hosted Azure Pipelines agent (or other build host) with private DNS and VNet reachability to push to the private ACR. The App Service pulls using a user-assigned managed identity and the `AcrPull` role; ACR admin credentials are disabled.
- An application database role created with least privilege in the database before enabling the App Service. Its password and the PostgreSQL server administrator password must come from a secure variable source.

Terraform variables marked sensitive are not committed, but credentials may still be exposed by provider/API behavior, logs, or state. Both database passwords are stored in Terraform state, including the app password in the App Service app-settings state. Protect and encrypt the remote state, strictly limit access, and use short-lived credentials where possible. Do not pass secrets on a shared command line or check in `.tfvars`.

The App Service is disabled by default so the foundation can be reviewed and provisioned before the app database role and immutable ACR image exist. Set `enable_container_app=true` only after those prerequisites are met. The App Service is private by default, exposed through a private endpoint and private DNS; access it only from the VNet or a connected network. This sample API still has no authentication or authorization and is **not production-ready**. Add application access control before exposing customer data, even on a private network.

## Configure and inspect only (do not apply automatically)

From PowerShell:

```powershell
Set-Location infra\terraform\azure
terraform init -backend=false
terraform fmt -check
terraform validate
```

These checks do not require Azure credentials or secret variables. A real plan requires a unique `name_suffix`, the administrator password, Azure authentication, and a configured remote-state backend; supply them through a protected variable source, not a command line. The first foundation phase can omit the application role password and consent URL because the App Service is disabled. To plan the App Service, also provide the app role password, real HTTPS consent URL, and an existing immutable image tag.

Before any real run, initialize against secured remote state, provide required cost/ownership tags, the real consent URL, secure administrator and application role passwords, validate the selected region and SKUs, review the entire plan, and require a human approval/check. This repository intentionally adds no Terraform apply stage to the release pipeline.

## Staged operator workflow

1. Prepare encrypted remote state and authenticate using workload identity.
2. Plan and review the private network, Premium ACR, PostgreSQL, and database foundation. Apply only after a separate operator approval.
3. Use a host attached to the VNet to create a least-privilege application role and password in the database; create and push an immutable API image tag to ACR. Do not enable ACR admin credentials.
4. Supply the real consent registry URL and app role password through protected variables. Set `enable_container_app=true`, select the image repository/tag and App Service/PostgreSQL SKUs, then plan and review again.
5. Apply only through an explicitly approved operator workflow. Configure Azure DevOps service connections and environment approvals separately; the existing `azure-pipelines.yml` release template is not wired to provision this infrastructure.

**Costs and lifecycle:** a private-link-enabled Premium ACR, PostgreSQL Flexible Server, private DNS/networking, private endpoints, and an App Service plan can incur ongoing charges. Check region-specific SKU/Private Link availability and the Azure Pricing Calculator before applying. Resource deletion removes the managed server, registry, private endpoint, database, and network; configure verified backup/retention and an explicit disaster-recovery plan before production use.
