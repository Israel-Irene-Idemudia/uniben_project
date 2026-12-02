# Release 1 rollback rehearsal (7.6 / NFR-R3)

**Written preparation only. No rollback, deploy or migration is executed here.** The hosting branch/service, previous compatible image, backup IDs, isolation controls and named operator/reviewer remain D-10 facts. Actual demonstration must take place on a restored staging copy and be signed.

## Before an approved release

- Record current and candidate immutable commit/image IDs, dependency/runtime versions, schema plan and forward/backward compatibility matrix. Confirm the prior image can read the additive schema; do not assume all older code understands new states/constraints.
- Verify fresh database/upload backups, the restore demonstration and private evidence IDs. Establish the approved error/latency/data-integrity rollback criteria and incident contacts without inventing thresholds.
- Prepare a maintenance/read-only mechanism at the verified ingress layer. Because Docker and WSGI auto-migrate, a normal restart can apply migrations: explicitly review the rollback entrypoint and prevent unintended schema changes.

## Rehearsal and incident steps

1. Declare an incident and record request IDs, selected image/schema and timestamps without tokens, answers or student details. Stop new writes/workers/outbound delivery at the verified infrastructure boundary if preservation is at risk. Retain logs and a separate post-incident snapshot before attempting a repair.
2. Compare new writes/ledger/proofs against the pre-release baseline and establish whether the old image can run on the current schema. Prefer a reviewed compatible prior image or a forward correction. Do not reverse migrations, erase new tables/columns, flush data or restore over the only copy to make the old image start.
3. Before any schema reversal could be considered, demonstrate it on a separate copy with retained new sessions/proofs/notifications/audits and approved mapping. If safety is not established, remain in maintenance and seek an explicit data-preservation plan. No destructive reversal is authorised by this runbook.
4. If recovery from backup is selected, restore into a **new** isolated target using backup-restore.md, retain the current database and uploaded files, and reconcile all validated writes since the backup before an authorised service cutover. Record recovery-point gaps and the review decision; never silently lose accepted student work.
5. On staging, exercise old/new client golden paths, auth, claims/replays, owned sessions/results, university isolation, ledger reconciliation and migration consistency on the selected recovery image/schema. Check health/readiness and the incident alert. Keep jobs disabled until their compatibility/idempotency is verified.
6. Record measured recovery time/data preservation, exact image/commit and commands, failures and both signatures. Production rollback/cutover remains a separate human action under explicit approval. Append the lessons and correction plan; never rewrite Git history to hide the incident.

Fail the rehearsal for unexplained counts/digests/balances, lost proofs, premature answers, cross-university access, broken legacy contracts or unintended external sends. A procedure document alone does not pass 7.6.
