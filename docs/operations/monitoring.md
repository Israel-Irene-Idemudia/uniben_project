# Health, readiness and error alerting (7.7)

The standalone `python -m tools.release.monitor --timeout-seconds APPROVED_TIMEOUT` reads SKHOLAR_MONITOR_BASE_URL from the environment and performs bounded HTTPS health/readiness GETs. No redirects, URLs or raw exception bodies are emitted. Failed checks exit 1; invalid configuration/alert delivery exits 2. Explicit `--send-alert` uses SKHOLAR_ALERT_WEBHOOK_URL from the environment and posts the sanitised report. The approved receiver must accept this JSON schema or supply a reviewed adapter. No provider-specific payload is guessed.

Synthetic tests cover both probes, sanitised failure callbacks, invalid targets/timeouts, redirect rejection, response size and mocked webhook delivery. No live monitor or alert has run. No secret is added to settings and no scheduler is installed.

## Pending operator wiring and demonstration

1. Under D-10 select staging and production service identifiers, allowed Host headers and TLS/proxy facts. Choose the monitoring provider/team-channel receiver, authorised recipients, timeout/cadence/retry/escalation thresholds and on-call owner. These operational values remain unset; no guessed schedule is enabled.
2. Configure an approved scheduler outside the web workers; provide environment-only receiver credentials/URLs. Route failed exit codes as well as failure webhooks to operator attention. Test health failure, database-readiness failure and receiver failure on staging; record delivery/acknowledgement evidence and restoration. A mocked send does not prove team-channel delivery.
3. Wire server errors from the existing request-ID logs into the selected error monitor with payload/credential/answer scrubbing, least-privilege access and reviewed retention. No monitoring vendor is assumed. Verify a controlled synthetic 500 reaches the team channel with its request ID, without tokens, PII, raw answers or private exception data.
4. Check worker failure/lease-exhaustion visibility, migration/startup errors and backup-age/failure alerts. Read-only admin job rows are not an alerting service. Check errors do not expose provider responses to students.

Existing root logging is DEBUG and legacy paths can contain private exception data; production logging level/scrubbing is an explicit security gate, not certified by the sanitised probe. Hosted alerting and 7.7 completion remain pending D-10/provider review and live staging evidence.
