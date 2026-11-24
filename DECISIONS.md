# Decisions and implementation notes

## Built golden-path option: reusable GitHub Actions pipeline

The selected option is a reusable GitHub Actions workflow at `.github/workflows/python-ci.yml`, callable through `workflow_call` and also runnable on pushes and pull requests in its own repository. It has separate build/test and `pip-audit` dependency-scan jobs, an explicit policy gate requiring both to pass, and a final ephemeral Docker Compose smoke deployment on the hosted runner. The smoke stage exercises the real PostgreSQL-backed API and metrics, then removes all Compose volumes; it is non-production and uses no deployment credentials, registry, or target. The workflow uses read-only repository permissions and versioned first-party actions; production use should pin actions to reviewed commit SHAs and add artifact provenance and branch protections.

## Azure DevOps self-hosted pipeline template (not configured for live deployment)

`azure-pipelines.yml` adds an Azure DevOps structure without replacing the existing GitHub CI. Its self-hosted Linux pool expects a trusted, isolated agent with Python 3.12 and Docker/Compose. CI separates lint/test/SLO verification, dependency audit, and disposable Compose smoke jobs; a policy gate requires all three to succeed before the API image is built once, tagged with the build ID, and published as a pipeline artifact. Azure release stages default off and run only for `main` when explicitly enabled. Development pushes the artifact image to ACR; staging and production promote the same build-ID tag through separate Azure DevOps Environments. Configure approvals/checks on the production Environment; a failed deployment blocks subsequent promotion, and rollback is a redeploy of an earlier successful tag. The pipeline triggers on `main` pushes only; configure PR validation only for trusted contributors or use an isolated hosted agent for fork PRs.

The template expects operator-configured ACR and Azure Resource Manager service connections plus registry, App Service name, and HTTPS health URL variables. Replace the explicit service-connection placeholders in YAML so Azure DevOps can authorize those protected resources. Post-deployment stages poll `/readyz`; configure `WEBSITES_PORT=8000` and secure database/consent endpoint settings on each app. The App Services need network access to a production database and consent service. No Azure resources, identities, connections, secrets, or Environment approvals have been created. The self-hosted agent must be isolated and restricted to trusted protected-branch workloads because repository code can exercise its Docker host. This template is not a production-readiness claim: authentication/authorization, migrations, and a real consent-registry integration remain unresolved.

## Design note: edge/security infrastructure (not built)

An edge/security option would codify a managed ingress, TLS, WAF policy, rate limiting, and narrowly scoped identity between the edge and the preferences API. A production design should define DNS ownership, certificate renewal, private origin access, request-size and method limits, per-customer abuse controls, and an auditable exception process. Consent traffic should use authenticated private service-to-service transport, strict egress allowlists, and no customer preference payloads in edge logs. Infrastructure should be validated with policy-as-code and staged in a non-production account before any production change. This was not selected because the brief provides neither a cloud account, edge provider, domain, threat model, nor production network boundary; inventing those inputs would make a template look deployable without being safe.

## Terraform deployment alternatives (templates only; not applied)

The repository now includes two independent Terraform roots while retaining Compose as the default local orchestrator and Azure Pipelines as the existing release skeleton.

- `infra/terraform/local` manages the six-service Docker stack, local image build, private-loopback port mappings, bind-mounted observability configuration, and persistent PostgreSQL/Prometheus/Tempo volumes. Compose is still the simpler recommended local tool because Compose waits for health checks before starting dependents; Terraform manages individual Docker resources and its `destroy` operation removes stateful volumes.
- `infra/terraform/azure` defines a resource group, VNet with dedicated App Service/PostgreSQL/private-endpoint subnets, private DNS links, a private PostgreSQL Flexible Server/database with TLS required, and Premium ACR with a private endpoint. A user-assigned identity is scoped to the `AcrPull` role. The Linux App Service plan and container target are gated behind `enable_container_app`; when enabled, the app is reachable only through a private endpoint and VNet-linked private DNS. The API health check, HTTPS-only endpoint, TLS 1.2 minimum, container port, VNet image pull, and database/consent settings match the service contract.

The Azure design deliberately uses a two-phase operator workflow: provision and review the private foundation first, create the least-privilege app database role and push an immutable image from a host on the VNet, then enable and plan the App Service. Password variables are sensitive but are still written into Terraform state; use encrypted, access-restricted remote state and a protected secret source. The app has no authentication/authorization; private networking is not a substitute for application access control. The local fake consent endpoint must not be used in Azure.

The module requires non-empty `owner`, `service`, `environment`, and `cost_centre` tags for cost allocation. Azure DevOps CI validates formatting and both Terraform roots without cloud credentials, but no Terraform plan/apply or cloud provisioning is configured. The existing Azure release pipeline remains separate and requires operator-configured service connections and a VNet-connected agent that can resolve private ACR and App Service DNS. Private-link ACR, a managed database, the App Service plan, and networking can incur ongoing charges; select region/SKUs only after reviewing availability, capacity tests, backups, and the Azure Pricing Calculator. No Azure resources have been provisioned and no cloud costs have been incurred.

## Service, SLO, and telemetry choices

- **API:** FastAPI with `GET` and `PUT /customers/{customerId}/preferences`; preference fields are boolean `email`, `sms`, `push`, `marketing_consent`, and a BCP 47-like `language` tag (for example `en-ZA`). IDs are 1–64 ASCII letters, digits, `_`, or `-`.
- **Persistence:** PostgreSQL JSONB, one row per customer, with an upsert on PUT. Docker Compose uses explicitly local-only development credentials; replace them with a secret mechanism before any shared environment.
- **Consent:** every PUT waits for the consent registry before writing. A 250ms timeout or invalid/unavailable registry response returns 503, includes `Retry-After: 1`, and leaves existing preferences unchanged. An explicit registry denial returns 403. GET does not call the registry.
- **Load profile:** seed 100 customers before timing; the measured 25/400 req/s phases use 90% GET and 10% PUT. The deterministic slow-consent exercise deliberately sends all PUTs plus a separate once-per-second GET-availability probe so the dependency failure can fire the fast-burn alert while reads are monitored.
- **SLO:** 99.8% good GET/PUT requests over 28 days; a good request is a non-5xx completed in <=400ms. This definition counts 4xx responses as good unless they are slow; production owners should decide whether expected client errors should be excluded.
- **Rules:** `slo/preferences.json` is the single source of truth. `scripts/generate_slo.py` produces the checked-in Prometheus recording rules and paired multi-window burn alerts. The SLI is estimated from request status and a 400ms histogram bucket; there is no durable 28-day Prometheus retention locally, so the local stack validates instrumentation and alert behavior, not the full reporting period.
- **Telemetry:** Prometheus metrics; OpenTelemetry spans exported over OTLP to Tempo; a provisioned Grafana dashboard shows the SLI, p95 latency, and burn rate. API responses include a trace ID, and PUT traces include a nested consent-registry span. Metric labels and trace attributes use route templates only; customer IDs are not telemetry attributes. `OTEL_TRACE_SAMPLING_RATIO` configures a parent-based trace-ID ratio sampler (default `0.1`, locally set to `0.1`; `0` disables root sampling and `1` samples all roots). Local Prometheus retention is seven days; local trace retention is one day.
- **Fault control:** the fake consent service's `/admin/fault` route is intentionally unauthenticated and is bound to loopback in Compose. It must not be exposed outside a disposable local environment.

## AI use

AI assistance was used to scaffold the sample service, tests, SLO tooling, deployment artifacts, and documentation from the assignment brief. No customer data, credentials, or production systems were used. A service owner must review API semantics, dependency timeout, SLO math, security posture, and runbooks before production use.

## Assumptions and questions for a product team

- The preference categories are illustrative only; confirm actual categories, defaults, versioning, jurisdictional rules, and whether GET needs authentication/authorization.
- `language` is constrained to a 2–3 letter language code with optional 2–8 character subtags; confirm accepted tags and fallback behavior with the product team.
- Confirm what a 403 means for each preference, whether consent checks must be per category, and whether the registry supports idempotency or audit evidence.
- The customer identifier is treated as an opaque path identifier; authentication, authorization, privacy retention, and audit-log requirements are not defined.
- Confirm whether expected 4xx responses count against the service SLO and whether latency is measured at the app or edge.
- Add real service owners, escalation contacts, incident channel, data-retention requirements, and deployment target before onboarding to production.

## Estimated monthly Azure and telemetry cost

**No charge is incurred and nothing is deployed by this estimate.** This is an illustrative, non-quote monthly retail-price model in **USD for South Africa North**, queried from the public Azure Retail Prices API on 2026-11-23. It is intended only to satisfy early planning; reprice the exact configuration in the [Azure Pricing Calculator](https://azure.microsoft.com/pricing/calculator/) before approval.

The range below predates the Terraform foundation and is **not a total-cost estimate for that root**: it does not include Premium ACR, private endpoints, private DNS, or the VNet. Reprice those additions and the chosen database/app SKUs before any deployment.

| Component | Assumption | Approx. monthly cost |
|---|---|---:|
| API hosting | Azure App Service Linux Premium v4 P1v4, one always-on instance; scale to two only for the weekly 15-minute peak (about four extra instance-hours/month) | $156 |
| Database compute | Azure Database for PostgreSQL Flexible Server General Purpose `Standard_D2ds_v5` (2 vCores), one primary, no HA standby/read replica, 730 hours | $172 |
| Database storage | 128 GB provisioned storage; 7-day backup assumed within included backup allowance | $19 |
| Logs, traces, and metrics | 5–10 GB/month Analytics Logs/trace ingestion, 30-day retention, up to 50 million Prometheus samples/month; budget allowance for ingestion/queries | $20–$60 |
| Backup overage, network, and small usage variance | Same-region app/database traffic, low outbound egress, no NAT gateway or cross-region replication | $10–$50 |
| **Planning range** | One region, one primary database, no replica or paid support plan; includes rounding/variance | **about $380–$500/month** |

The compute/storage anchors are public retail list prices: App Service P1v4 Linux at $0.213/hour, PostgreSQL D2ds_v5 at $0.235/hour, and PostgreSQL storage at $0.151/GB-month ([App Service price query](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&currencyCode=USD&%24filter=armRegionName%20eq%20%27southafricanorth%27%20and%20serviceName%20eq%20%27Azure%20App%20Service%27%20and%20armSkuName%20eq%20%27Azure_App_Service_Premium_v4_Plan_Linux_P1v4%27), [PostgreSQL compute query](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&currencyCode=USD&%24filter=armRegionName%20eq%20%27southafricanorth%27%20and%20serviceName%20eq%20%27Azure%20Database%20for%20PostgreSQL%27%20and%20armSkuName%20eq%20%27Standard_D2ds_v5%27), [PostgreSQL storage query](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&currencyCode=USD&%24filter=armRegionName%20eq%20%27southafricanorth%27%20and%20serviceName%20eq%20%27Azure%20Database%20for%20PostgreSQL%27%20and%20contains%28meterName%2C%20%27Storage%27%29)). Log Analytics shows the first 5 GB of Analytics Logs ingestion at no charge and the next tier at $3.36/GB, with $0.15/GB-month for retention beyond the included period; the 30-day assumption does not budget extended-retention charges. The telemetry line leaves headroom above the calculated 5–10 GB ingestion overage plus sample processing. It excludes tax, currency conversion, support, higher availability, growth beyond these caps, and performance-driven SKU changes. A zone-redundant standby would add roughly another database compute instance; the 400 req/s burst must be load-tested before selecting production capacity.

## Known gaps

- No authentication/authorization, customer-ownership check, rate limit, production secrets, database migration framework, backup/restore, or multi-region configuration.
- No live Azure configuration; Terraform roots are un-applied templates, edge/security remains a design note, and the Azure DevOps pipeline is a release template only.
- Local traces and Prometheus data are ephemeral/short-retention, and local compose does not prove a 28-day SLO or production scale.
- No live alert notification receiver or incident paging integration is configured; `Prometheus /alerts` displays local rules when the Compose stack is running. The fault exercise has not been run against live containers in this environment.
- No real consent registry contract, production latency baseline, or approval to change consent behavior.
- System Python is not installed; Python 3.12 was provided temporarily with `uv`. The local Compose stack was started and the API/database/telemetry checks were exercised. A bounded 25 req/s, 30-second dependency-fault smoke completed with 750 failed PUTs and successful GET probes; fast- and medium-burn alerts were observed during the earlier sustained fault. The 400 req/s all-write fault attempt exceeded this host's sustainable throughput and was stopped. The complete 25/400 req/s, 15-minute traffic profile and production-scale capacity remain unverified.

## One more sprint

1. Confirm product consent semantics, access control, and customer privacy requirements; add authentication/authorization tests.
2. Run the 25/400 req/s profile against a provisioned disposable environment, measure saturation and dependency p95/p99, then tune pool and timeout settings.
3. Add a supported deployment target with least-privilege identity, secrets, TLS, network policy, backups, and tested rollback.
4. Add alert routing, incident ownership, synthetic probes, and a 28-day SLO data-retention/exports plan.
