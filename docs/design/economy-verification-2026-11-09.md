# Economy continuation verification

Recovery started from `363d2d3` on `skholar-world-dev`. The interrupted source,
untracked diagnostics, supplied policy pack and private artifacts were preserved.
Local snapshots are under ignored `.recovery/2026-11-08/`; they are recovery
copies, not an independent database backup. Earning checkpoint: `2f5da75`.

## Verified checks

| Check | Result | Local ignored evidence |
| --- | --- | --- |
| Quest/level/tournament adapters and shop, isolated SQLite | 15 passed; system/migration checks passed | `earning-checkpoint-20261108.log` |
| Staff APIs and executable API catalogue, SQLite, before final replay authorization checks | 146 passed | `economy-contracts-20261108.log` |
| Coin sources, shop, staff/reporting, contribution approvals and four row-lock races, PostgreSQL 17.11 | 34 passed, zero skips | `economy-postgres-fixed-20261109.log` |

Runs overlap; do not add their counts. Broader PostgreSQL integration, the full
SQLite regression and final permission-replay checks are recorded in PROGRESS
after completion. An incomplete or failed log is never passing evidence.

The four PostgreSQL races cover two distinct purchases competing for insufficient
funds, duplicate purchase keys, two approvals competing for the remaining weekly
reward slot, and simultaneous XP awards crossing a level. Outcomes preserve one
ownership/debit per purchase, nonnegative wallets, paired contribution XP/Coins,
and one Coin award per new level. SQLite skips these row-lock tests.

## Isolated PostgreSQL environment

The Windows PostgreSQL 17.11 runtime is local under ignored `.recovery/postgres/`.
Recovery found 396 extracted archive mismatches, including NUL-filled timezone
files. Damaged copies were retained; selected archive members were CRC-validated
and repaired before a fresh synthetic cluster was initialized. An earlier
UTC-rejecting preflight was not counted as a test run.

The cluster binds only to 127.0.0.1, uses TLS and synthetic SCRAM credentials,
and has a dedicated non-superuser CREATEDB test role. The existing guarded
`tools/release/validate_postgres.py` runner requires an explicitly matching test
host/database/role, verifies the empty control database, and creates a fresh
random test database. Only that test database is migrated/dropped. No `.env`,
DATABASE_URL, shared database, real provider, student data or pgvector extension
is used. Credentials and session metadata stay ignored; none belong in Git.

A five-second connection timeout proved unreliable on this Windows host; the
test runner now permits 30 seconds while retaining target/TLS/role guards.
A streamed-response test was also corrected to avoid closing a response twice
and closing its surrounding test transaction. These failed attempts remain logs,
not successful integration evidence.

## Reconciliation and acceptance limits

The private `legacy_reward_report` command produces read-only profile/ledger,
redemption-link, catalogue and legacy-material evidence. Synthetic tests establish
query-only behavior and preservation, not real restored-copy reconciliation.
No source balances, receipts or opening rows were converted or repaired; no
exchange rate or historical reward entitlement was inferred.

The [economy API contract](economy-v1.md) describes staff publication/history,
scoped contribution review/files and owned wallet/shop/inventory/equipment.
Current staff permissions and contribution university scope are checked before
idempotent replay. Frontend rendering/acceptance and actual licensed assets are
not supplied by these backend checks.

Production activation, restored-copy reconciliation/fingerprint sign-off,
private scanner/storage provisioning, client/staging/load/privacy acceptance,
pgvector and the existing release co-signatures remain separate gates. All Coin
flags remain default off. No frontend source, push, deployment or production
migration is authorized or performed.
