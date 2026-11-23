# Runbook: Moramang preferences — consent registry slow burn

> Owner: Service team (assignment placeholder; no live on-call rotation configured)<br>
> Last reviewed: 2026-11-23
> Alert source: Prometheus `MoramangPreferencesFastBurn`, `MoramangPreferencesMediumBurn`, or `MoramangPreferencesSlowBurn`; dashboard `Moramang customer preferences` in Grafana.

## What this alert means

The rolling 28-day availability objective is 99.8%; a request is good only when it is not a 5xx and completes in 400ms or less. Burn alerts compare both a short and a long window so a brief spike does not page on its own. Fast burn is >14.4x over 5m and 1h; medium burn is >6x over 30m and 6h; slow burn is >1x over 6h and 3d. A 503 caused by the consent timeout is a bad event even when the response itself is quick.

## Triage (first 5 minutes)

1. Check Prometheus `/alerts`, then Grafana → Moramang → customer preferences. Confirm request volume, 5xx rate, p95 latency, and which paired burn windows are active.
2. Check `GET /healthz` and `GET /readyz` on the API. Check the `consent` container health and logs; search for `consent_registry_unavailable`.
3. Open an affected API trace in Grafana Explore → Tempo and inspect the consent registry child/dependency span. Compare the start time with deploys and the Wednesday 10:00 peak window.

## Mitigation

The PUT path has a 250ms dependency timeout and fails closed: on consent timeout, it returns 503 and does not change stored preferences. Do not retry the same write in a tight loop or bypass the consent check.

For the local fault exercise only, remove the injected delay and confirm the registry resumes:

```powershell
Invoke-RestMethod -Method Put -Uri http://127.0.0.1:8081/admin/fault `
  -ContentType 'application/json' -Body '{"delay_seconds":0}'
```

In a real deployment, ask the consent-registry owner to restore its health or route traffic to its approved healthy endpoint; make no endpoint change without the service owner. If consent remains unavailable, keep writes fail-closed and communicate temporary preference-update unavailability. GETs remain available.

## Recovery and verification

1. Confirm the consent registry health endpoint and dependency latency have recovered; keep the injected delay at zero.
2. `PUT /customers/runbook-check/preferences` with `{"email":true,"sms":false,"push":true,"marketing_consent":true,"language":"en-ZA"}` should return 200; follow with GET and verify the stored preferences.
3. Check that the short-window burn rate trends below the alert threshold and the paired alert resolves. Wait for the configured alert `for` period; do not treat one successful request as sustained recovery.

## Escalation

Page the consent-registry owning team for sustained slowness or errors. Escalate database/readiness failures to the preferences service owner. Add real team names and contact routes before production onboarding.

## Customer communication

Tell support that preference updates can temporarily return 503 while the consent registry is unavailable; existing stored choices are not overwritten on timeout. Do not claim that a failed update was saved.

## Follow-up

- [ ] Reset the local fault switch and save the observed Prometheus alert and trace as incident evidence.
- [ ] Record affected request volume, time window, and whether the Wednesday peak contributed.
- [ ] File a consent-registry latency follow-up and agree on a production escalation contact.
- [ ] Revisit alert windows and the 250ms dependency timeout against measured production latency before launch.
