# Backup and demonstrated restore (7.5 / BE-20.4)

**Prepared procedure, not a completed backup/restore gate.** D-10 must identify the provider, isolated PostgreSQL target, upload storage, operator and protected evidence location. Owner-approved schedule/retention/RPO/RTO and responsible on-call person are still unset; do not substitute invented intervals. Automated backups and alerts must be configured and demonstrated by the operator before release. Every production deploy requires a fresh verified pre-deploy backup under a separate explicit deployment approval.

## Backup record and automation requirements

Record database backup ID/time/engine version, upload backup/version ID, code commit, migration graph, encryption/access controls, completion status, archive checksum, retention policy and operator/reviewer. Store all reports/archives privately outside Git. Never publish URLs or credentials. Provider-managed PITR/snapshots or an approved scheduled custom-format dump may be used; the actual mechanism and schedule need owner approval. Alert on failed/missing scheduled backups through the approved monitoring channel; test the failure alert. A green scheduler is not restore evidence.

For an authorised **copy-only** command rehearsal, PostgreSQL service aliases from a private PGSERVICEFILE avoid putting a URL/password in a command line:

```text
pg_dump --dbname=service=verified_copy_source --format=custom --no-owner --no-acl --file=PRIVATE_BACKUP_FILE
pg_restore --list PRIVATE_BACKUP_FILE
```

These are operator templates, not commands run by this development session. Archive listing verifies readability, not successful data restoration. Check the subprocess exit status and archive checksum; preserve any existing backup and use a unique destination. Match pg_dump/pg_restore versions to the server before the rehearsal. Back up uploads separately and preserve their references/version IDs. Do not copy active credentials or enable outbound delivery in the recovery environment.

## Restore demonstration on an empty isolated target

1. Independently verify the target service/database/bucket is a newly created staging recovery copy with no production permissions. Confirm the role cannot connect to production. Block outgoing email/push, stop app/workers and prevent startup auto-migrations. Record source and target identities privately and have the reviewer confirm them.
2. Capture source inventory/reconciliation while quiescent; select the exact database and upload backup IDs and recorded code/migration revision. Restore to the empty target without using `--clean`, drop, truncate or an existing shared database.
3. The authorised operator uses the private target service alias: `pg_restore --dbname=service=verified_empty_restore_target --exit-on-error --single-transaction --no-owner --no-acl PRIVATE_BACKUP_FILE`. Nonzero exits fail the rehearsal; do not hide errors or retry against another target by guessing.
4. Restore uploads to the separate restricted bucket and verify private object manifests, permissions and representative linked files. Compare fixed-manifest release inventories, Past Questions inventories and XP reconciliation. A restore that produces unexplained source differences fails even if the server starts.
5. Run existing auth/ownership/quest/Past Questions and PostgreSQL checks, verify jobs remain disabled and no copied delivery sends. Record measured restore duration and data-loss window against approved RTO/RPO, restore logs, commit and both developer signatures.
6. Keep the recovery copy and evidence protected until the owner authorises its retention/disposal. Never auto-delete a failed copy or existing backup. Repeat the demonstration each release as required by DATA-19.

Git bundles preserve source history only. They do not satisfy database/upload backups or this restore demonstration.
