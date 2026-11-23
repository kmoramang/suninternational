# Runbook: <service> <alert>

> Owner: <team/on-call><br>
> Last reviewed: <date>
> Alert source: <dashboard and alert URL>

## What this alert means

<User-visible impact, SLO, burn-rate windows, and alert threshold.>

## Triage (first 5 minutes)

1. Check <service health/readiness and dependency health>.
2. Check <error rate, latency, request rate, and trace dashboard>.
3. Identify <recent changes, dependency failures, or traffic events>.

## Mitigation

<Safe, reversible action; include exact command or control.>

## Recovery and verification

<How to confirm recovery and watch for recurrence. Include SLO query or endpoint checks.>

## Escalation

<Owning team, incident channel, and conditions for escalation.>

## Customer communication

<Status page/support guidance, if applicable.>

## Follow-up

- [ ] <Remove the fault or rollback mitigation>
- [ ] <Capture incident timeline and customer impact>
- [ ] <Create corrective actions and update this runbook>
