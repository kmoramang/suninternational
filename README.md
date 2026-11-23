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

## Golden-path contents

- `slo/preferences.json` is the single SLO source; the generator produces alert and recording rules in `observability/prometheus/rules/slo.yml`.
- `observability/` configures Prometheus scrape/evaluation, short local retention, OpenTelemetry traces in Tempo, and a provisioned Grafana dashboard/datasources.
- `.github/workflows/python-ci.yml` is the selected reusable CI golden path.
- `DECISIONS.md` documents the two unbuilt options, AI use, assumptions, gaps, one-sprint backlog, and an explicitly hypothetical South Africa North Azure/telemetry cost range.

## Validation status

Python 3.12 was provisioned temporarily with `uv`: all 15 automated tests passed, Ruff passed, the SLO rules were checked, and the dependency audit found no known vulnerabilities. All six Compose services started locally. PostgreSQL-backed PUT/GET, readiness, 404 handling, Prometheus scraping and all three loaded SLO alerts were verified; Grafana and Tempo became healthy, and a sampled trace was queryable in Tempo. During an injected consent delay, the API returned 503 with `Retry-After`, preserved the prior preference, and accepted a write after recovery. The bounded 25 req/s fault-script smoke completed 750 failed PUTs with 30/30 successful GET probes and automatically reset the delay. The fast- and medium-burn alerts were observed firing during the sustained fault. The 400 req/s fault attempt exceeded this machine's sustainable throughput and was stopped; the complete 25/400 req/s, 15-minute load profile has not been run, so production capacity is not demonstrated.

## Stop and reset

```powershell
docker compose down
```

The PostgreSQL, Prometheus, and Tempo data volumes remain. To erase this disposable local state, use `docker compose down -v` **only if you are certain no data in these named Compose volumes needs to be kept**.
