# Moramang customer preferences

A small, local-first customer-preferences HTTP API and golden-path kit. It includes a real PostgreSQL-backed service, a fault-injectable consent registry, automated tests, a generated SLO-as-code ruleset, Prometheus/Tempo/Grafana telemetry, a GitHub Actions CI workflow, and a filled incident runbook.

> This is a local assignment submission, not a production-ready customer-data service. It has no authentication or authorization. The sample database credentials and unauthenticated consent fault switch are for loopback-only local use.

## Start the application

Requirements: Docker Desktop (or Docker Engine) with the Compose plugin.

The Compose stack has been started locally and its API, PostgreSQL, consent registry, and observability endpoints have been checked. See [Validation status](#validation-status) for the live checks performed.

```powershell
docker compose up --build -d
docker compose ps
```

Wait for the API to initialize, then check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/healthz
Invoke-WebRequest http://127.0.0.1:8000/readyz
```

The API is at `http://127.0.0.1:8000`, Prometheus at `http://127.0.0.1:9090`, Grafana at `http://127.0.0.1:3000`, Tempo at `http://127.0.0.1:3200`, and the local-only consent fault switch at `http://127.0.0.1:8081`. Grafana's anonymous access is enabled for local viewing only; no password is configured. Local root-trace sampling defaults to 10%; set `OTEL_TRACE_SAMPLING_RATIO` in Compose to `0`–`1` to lower sampling, disable it, or capture all local traces. Parent sampling decisions are respected.

## Use the API

```powershell
$body = '{"email":true,"sms":false,"push":true,"marketing_consent":true,"language":"en-ZA"}'
Invoke-RestMethod -Method Put `
  -Uri http://127.0.0.1:8000/customers/customer-123/preferences `
  -ContentType 'application/json' -Body $body

Invoke-RestMethod http://127.0.0.1:8000/customers/customer-123/preferences
```

`PUT` requires boolean `email`, `sms`, `push`, and `marketing_consent` fields plus a `language` tag such as `en-ZA` (2–3 letter language code with optional subtags). It checks the consent registry before changing PostgreSQL. If it times out (250ms by default) the API returns 503 with `Retry-After: 1`; the prior value is preserved. An explicit consent denial returns 403. A successful response includes an `updated_at` timestamp and an `X-Trace-Id`. Metrics and trace attributes use route templates only; customer IDs are not included in telemetry. `GET` for an unknown customer returns 404. `/docs` exposes the local OpenAPI UI.

## Tests and SLO rules

For a local Python 3.12 development environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
ruff check service scripts tests
pytest
python scripts/generate_slo.py --check
```

After editing `slo/preferences.json`, regenerate the checked-in Prometheus rules with `python scripts/generate_slo.py --write`. The reusable `.github/workflows/python-ci.yml` workflow runs on push/PR or via `workflow_call`; it includes build/test, dependency audit, a policy gate, and a disposable non-production Compose smoke run with teardown. No production deploy target or secrets are configured.

## Azure DevOps pipeline template

`azure-pipelines.yml` shows the self-hosted-agent CI and release structure; it does not deploy anything by default. CI runs lint, tests, SLO-rule verification, a dependency audit, Terraform formatting/validation, and a disposable Compose smoke test behind a policy gate, then builds the API image once and publishes it as a pipeline artifact tagged with the Azure DevOps build ID. The isolated Linux agent pool must also have Terraform 1.6+ and internet access to initialize the pinned provider versions.

The three release stages are deliberately opt-in: queue a run from `main` and set `enableAzureRelease` to `true`. The development stage pushes that tested image tag to ACR and deploys it, then staging and production deploy the *same* tag. Each deployment polls that environment's `/readyz` endpoint and fails the stage if the app does not become ready. Configure the `moramang-dev`, `moramang-staging`, and `moramang-production` Azure DevOps Environments; add the required approval/checks to production before enabling releases. A failed stage blocks promotion. Rollback is redeploying a previously successful build's unique build-ID tag.

One-time setup: create a restricted Linux self-hosted agent pool and a disposable, isolated agent with Python 3.12, Terraform 1.6+, Docker Engine, Docker Compose v2, and registry/package-feed access. For private Terraform networking, ACR pushes, and deployment health checks, the agent must have VNet reachability and resolve the private DNS zones. Use one agent per host and do not run untrusted pull-request code on its Docker-capable host. CI is triggered by pushes to `main`; configure PR validation only for trusted contributors, or use an isolated hosted agent for fork PRs. Create Azure DevOps service connections for ACR push and Azure Resource Manager/App Service deploy, authorize this pipeline, and replace the two `REPLACE_WITH_*_SERVICE_CONNECTION` values in the YAML with their exact service connection names. Define `acrLoginServer`, the three App Service names, and their HTTPS URLs in pipeline variables. Grant each App Service a managed identity with ACR pull access. Configure `WEBSITES_PORT=8000`, and provide `DATABASE_URL`, `CONSENT_REGISTRY_URL`, and related runtime settings through secure environment configuration. This API expects PostgreSQL and a real consent-registry service; configure those dependencies on a private/reachable network before any release. No Azure resource, service connection, secret, or approval is created by this template. The app still lacks production authentication, authorization, migrations, and a production consent-registry integration, so this is a release skeleton, not production readiness.

## Terraform deployment alternatives

Two independent Terraform roots provide alternatives without replacing Compose or this Azure Pipelines template:

- `infra/terraform/local` manages all six Compose-equivalent Docker containers, their network and persistent volumes, and builds the API/consent image locally. Compose remains the recommended local default because it waits for dependency health; Terraform is an infrastructure-as-code alternative with its own local state and `destroy` risks.
- `infra/terraform/azure` defines the Azure resource group, VNet/subnets and private DNS, private Premium ACR endpoint with a scoped managed-identity pull role, private PostgreSQL Flexible Server/database with TLS, and the optional Linux App Service container target. The target is disabled by default until the app database role and image exist.

The Azure root is a template only. It has no apply stage, and CI only runs `terraform fmt -check` and offline-backend `init`/`validate`; no cloud credentials are required for these checks. It requires non-empty `owner`, `service`, `environment`, and `cost_centre` tags. The optional App Service is private-network-only by default. Before an operator considers deployment, configure encrypted remote state, supply sensitive database inputs through a secret manager, connect a build agent to the private ACR and App Service network, provide the real consent-registry URL, and review region/SKU costs. See the [local Terraform guide](infra/terraform/local/README.md), [Azure Terraform guide](infra/terraform/azure/README.md), and [DECISIONS.md](DECISIONS.md). No Azure resources were provisioned by this template.

## Load profile

Before the measured phases, the runner seeds 100 customers with successful PUTs. Each phase then uses a 90% GET / 10% PUT mix against those customers while maintaining the specified total rate: 25 requests/s for 15 minutes, then 400 requests/s for 15 minutes. Override `--seed-customers` or `--put-percent` when needed. This starts immediately by default:

```powershell
python scripts/load_test.py
```

To schedule the peak phase for Wednesday 10:00 in the intended local timezone, provide an ISO timestamp with an explicit UTC offset. The runner starts the 15-minute baseline phase at 09:45, then begins the peak at the requested time:

```powershell
python scripts/load_test.py --start-at 2026-11-25T10:00:00+02:00
```

The schedule is an operator-supplied timestamp rather than a background scheduler. For a short smoke test use `--baseline-seconds 10 --peak-seconds 10 --peak-rps 10`.

## Fault exercise: slow consent registry

This local exercise seeds one customer, injects one second of dependency delay, runs 25 PUT requests/s for five minutes by default, and probes GET availability once per second while writes fail closed; it then resets the fault. The 100% PUT fault phase is intentional so it can cross the paired 1h/5m fast-burn alert (rule `for` duration: 2m); GET probes are reported separately. Alert timing depends on the available Prometheus history and evaluation interval. Keep Docker Compose running and run:

```powershell
python scripts/fault_exercise.py
```

Then view `http://127.0.0.1:9090/alerts`, `http://127.0.0.1:3000`, and API/consent logs with `docker compose logs api consent`. Verify PUTs failed with 503 while GET remained available, reset delay is zero, a fresh PUT succeeds, and the alert resolves after its recovery windows. The exercise script resets the delay even if its load phase errors.

**Shorter smoke only (does not guarantee an alert):**

```powershell
python scripts/fault_exercise.py --duration-seconds 30
```

The separate `scripts/load_test.py` profile retains the assignment's 25 req/s baseline and 400 req/s peak. The full 15-minute phases are intentionally long; validate host capacity before using them. On this machine, a 400 req/s all-write dependency-fault load exceeded sustainable throughput, so the fault exercise defaults to 25 req/s.

See [RUNBOOK.md](RUNBOOK.md) for the failure-specific triage and mitigation and [RUNBOOK_TEMPLATE.md](RUNBOOK_TEMPLATE.md) for the reusable one-page template.

### Captured fault-test results

![Observed local telemetry from the consent-registry fault exercise](docs/observed-telemetry.png)

This graphic summarizes the captured 30-second local smoke: 750/750 PUTs returned 503 and 27/27 GET probes returned 200 while the consent registry was delayed. Fast- and medium-burn alerts were observed during a separate sustained fault, not this short smoke. This is a summary of script output, not a raw Prometheus time-series export. The 400 req/s fault attempt exceeded this host's sustainable throughput; the full 25/400 req/s, 15-minute profile remains unverified.

## Golden-path contents

- `slo/preferences.json` is the single SLO source; the generator produces alert and recording rules in `observability/prometheus/rules/slo.yml`.
- `observability/` configures Prometheus scrape/evaluation, short local retention, OpenTelemetry traces in Tempo, and a provisioned Grafana dashboard/datasources.
- `.github/workflows/python-ci.yml` is the selected reusable CI golden path.
- `azure-pipelines.yml` is a safe-by-default Azure DevOps self-hosted CI/release template; Azure release stages require explicit opt-in and configuration.
- `DECISIONS.md` documents the two unbuilt options, AI use, assumptions, gaps, one-sprint backlog, and an explicitly hypothetical South Africa North Azure/telemetry cost range.

## Validation status

Python 3.12 was provisioned temporarily with `uv`: all 15 automated tests passed, Ruff passed, the SLO rules were checked, and the dependency audit found no known vulnerabilities. All six Compose services started locally. PostgreSQL-backed PUT/GET, readiness, 404 handling, Prometheus scraping and all three loaded SLO alerts were verified; Grafana and Tempo became healthy, and a sampled trace was queryable in Tempo. During an injected consent delay, the API returned 503 with `Retry-After`, preserved the prior preference, and accepted a write after recovery. The bounded 25 req/s fault-script smoke completed 750 failed PUTs with 30/30 successful GET probes and automatically reset the delay. The fast- and medium-burn alerts were observed firing during the sustained fault. The 400 req/s fault attempt exceeded this machine's sustainable throughput and was stopped; the complete 25/400 req/s, 15-minute load profile has not been run, so production capacity is not demonstrated.

## Stop and reset

```powershell
docker compose down
```

The PostgreSQL, Prometheus, and Tempo data volumes remain. To erase this disposable local state, use `docker compose down -v` **only if you are certain no data in these named Compose volumes needs to be kept**.
