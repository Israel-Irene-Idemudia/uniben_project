# Release 1 staging parity record (7.3)

**Preparation only. D-10 is open; no environment is provisioned or certified here.** Israel supplies the facts and Javin reviews them. Store URLs, keys, student records and exports outside Git in private evidence storage.

| Required fact | Current evidence |
| --- | --- |
| Development branch | skholar-world-dev; owner-confirmed and Git verified |
| Production Render/AWS deployment branch/trigger filters | Unverified; inspect live service settings and external pipelines/webhooks |
| Staging service and selected release commit | Pending |
| Separate PostgreSQL database/role | Pending; no production access allowed |
| Separate upload bucket/container/credentials | Pending; no production write access |
| Sanitised restored volume and backup provenance | Pending private evidence |
| Python/Django/PostgreSQL/OS/dependency parity | Pending staging comparison |
| HTTPS/allowed hosts/proxy chain/NUM_PROXIES | Pending; affects anonymous throttling and monitor Host headers |
| Shared cache and worker count | Pending; locmem throttles are per process |
| Job policy/cadence/supervisor | Pending; no scheduler installed |
| Fake email and notification sink | Required before loading a copy |
| Approved feed/job/notification configuration | Pending, unseeded; record settings revisions privately |
| Client builds and external-ID binding | D-11 pending Javin review |
| Evidence access/retention and operators | Pending owner decision |

## Controlled refresh

1. Record operator/reviewer, code commit, backup ID and private evidence location. Independently confirm the database and storage bindings; a branch name or environment label is insufficient.
2. Restore to the separate restricted database/bucket and sanitise under an approved process, preserving relationships needed for university isolation, XP and question snapshots. Do not reuse active login/handoff tokens, keys or live delivery configuration. Record sanitisation separately from preservation hashes.
3. Block outbound email/push and disable schedulers/jobs before starting any copied application. Copied settings and queued jobs may otherwise send real notices. Keep the web service stopped for the baseline. Docker and WSGI currently migrate on startup: use a reviewed maintenance entrypoint, not normal service startup.
4. Record sizes/counts privately, follow migration-rehearsal.md and attach XP reconciliation and Past Questions inventories before/after. Apply only reviewed migrations to the verified copy; no flush/reset/seed/import scripts.
5. Run contracts/abuse, PostgreSQL concurrency and board query-plan checks, followed by approved synthetic golden paths for each university and both clients. Verify legacy response compatibility and forbidden cross-university access. No production students/recipients.
6. Demonstrate restore and rollback on separate copies. Run approved monitoring/load checks and record commit IDs, commands, failures and both reviewers. Leave signatures pending until demonstrated.

This template is not staging parity, source-count evidence or release approval.
