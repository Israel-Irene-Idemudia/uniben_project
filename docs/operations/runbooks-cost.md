# Release operations and variable-cost record (7.10)

Prepared for operator review. Provider topology, D-6 cohort, prices, approved budgets, on-call contacts and schedules remain unset; no numeric cost estimate or operational policy is fabricated.

## Runbooks

| Operation | Procedure and evidence |
| --- | --- |
| Deploy | Verify branch trigger/service identity, staging sign-offs, fresh backup, immutable release image/schema plan and explicit production approval. This agent does not deploy or run production migrations. See staging.md and migration-rehearsal.md. |
| Rollback | Use rollback.md; preserve post-backup student writes and uploads, avoid destructive schema reversal, retain incident evidence and demonstrate recovery on a separate copy. |
| Database/uploads restore | backup-restore.md; private backup provenance/checksums, empty isolated target, fixed-manifest comparison, reconciliation, attachment checks, measured RTO/RPO and signatures. |
| Season close | Use existing audited season-close services and their owner/reason/permission requirements; review configured period/timezone and ledger quarantine/archive state. Do not invent collective rule weights, tournament rules or season-notification recipients. Retain immutable snapshots and audit IDs; replay existing idempotency paths rather than re-awarding. |
| Jobs/notifications | Inspect read-only job failure/lease state and notification delivery records. Only run bounded approved handlers with explicit jobs.policy, owner, unique key and payload. Keep outbound isolated for tests. Reconcile inbox/delivery before retrying; do not change UUID delivery keys to bypass dedupe or reset failed rows manually. Escalate unsupported retries. |
| Moderation escalation | Triage supported current targets, restrict evidence to authorised staff, require explicit reasons and separate public warning text. Use owner-accessible appeals and recorded outcomes; do not reinstate or feature-suspend under an unapproved policy. Quarantine clear/confirm is manual and audited; changed verdicts need an approved workflow. |
| Incident communication | Named owner/recipient/channel and escalation criteria require approval. Record incident/commit/request IDs and a sanitised impact statement. Keep tokens, answers, credentials, private reports and student details out of public updates. Human operator sends communications; no messages were sent by development tools. |

## Cost worksheet (all values pending)

For each row, record provider/region/price date, billing unit/rate, measured units per synthetic active user, fixed baseline, named D-6 cohort, projected total and approved ceiling. Separate shared fixed infrastructure from variable spend, and report measured assumptions rather than promising a per-user number without evidence.

| Feature | Variable units and formula input | Current status |
| --- | --- | --- |
| API/DB/boards | Request volume, CPU/connection time, stored rows/indexes and I/O per active user | Unmeasured; load and PostgreSQL plan evidence pending |
| Question uploads/media | Private bytes stored, retrieval/egress operations and retention | Provider/ACL/retention/prices pending |
| Feed/inbox/jobs/analytics | Events and retained rows, worker time/retries and cache usage | Operational caps/schedule and retention approval pending |
| Email/push | Sends per active user under approved caps, provider price and delivery retries | Binding/provider pricing and live evidence pending |
| Backups/monitoring/logs | Backup/log bytes retained, alert/check volumes and restore operations | Schedule/RPO/RTO/provider/retention pending |
| AI/audio/other later releases | No new Release 1 charge is inferred from a later feature | Keep disabled future workflows out of R1 estimates; inventory existing legacy usage separately |

Compute each variable line as approved unit rate times measured units per active user; sum those lines for variable cost/user. Add the separately recorded fixed baseline for cohort total. Validate against actual private billing evidence and the agreed ceiling; estimates and beta approval must be reviewed by Israel/Javin before release. This worksheet does not claim prices, schedules or cost approval.
