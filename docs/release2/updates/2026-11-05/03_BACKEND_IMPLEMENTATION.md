# Django backend — incremental implementation requirements
**Repository:** `C:\Users\DELL\Desktop\uniben_project`\
**Expected active dev branch:** `skholar-world-dev` (inspect; never assume)\
**Do not mutate frontend project from backend session.**

## Recovery and inventory first
- Inspect actual `git status`, active branch, last 20 commits, remotes and untracked files. Reconcile interrupted task with latest `SRS.md`, `DECISIONS.md`, `PROGRESS.md`, `PHASES.md`, `docs/design/release2-handoff.md`, current tests and API schemas.
- Identify completed vs partially completed XP, contribution approval, old points/rewards, tournament, avatar and admin modules. Identify partial database migrations. State what is already implemented with file and test evidence.
- Avoid destructive reset/clean, auto-pull/merge, arbitrary credentials dumps, migration against production, or push to `origin` while deployment hooks are not verified. The previously used separate `emergency-backup` remote does not necessarily contain the latest commits; verify local SHA vs remote SHA before declaring anything backed up.

## Target design
- Preserve append-only XP ledger and existing competitive contribution score computation.
- Before creating models, inspect prior points/rewards tables. Produce preservation/migration plan with row counts, idempotent reconciliation and rollback notes.
- Introduce Coin ledger (types `award`, `spend`, `refund`, `adjustment`, `fraud_reversal`, possibly `migration`), keyed `user_id`, `university_id` where applicable, `source_type`, `source_id`, `rule_version`, `amount_signed`, `idempotency_key`, actor, reason and timestamp. Balance server-derived/cached safely.
- Reward rule registry: enabling/effective date, amount, per-day/per-week caps, version and source validation. Transactional unique claim per verified award source and cap window; no client-submitted award amount.
- Cosmetics catalogue: SKU, type, price, currency, enable/disable flag, visibility, licence/asset mapping, version. Purchases: order reference, price snapshot, atomic debit and item grant. Inventory: ownership and equipped slot, uniqueness, allowed combinations, avat ar config/version compatibility. (Fix identifier spelling in implementation.)
- Contributions: upload ownership, course/university association, file hash and near-duplicate controls, declared source/licence, malware checks, file validation, private/public permissions, admin review status and decision history. Distinguish private study, public contribution and verified course publication.
- Award 25 XP + 10 Coins in the same durable approval operation (or transactional outbox) after qualifying approval, within **two-per-week** cap. If one ledger write fails, neither reward should partially issue. Handle retries, admin re-review, content withdrawal and compensation.
- Preserve approved source rights/attribution before shared RAG indexing/audio; private student uploads must not become public without explicit permission.
- Expose **contract-first** endpoints to: view wallet/ledger; view items/inventory; buy/equip; view policy; submit/view contributions; admin review; admin config/rules/adjustments. Discover actual existing URL patterns first; do NOT assume proposed new paths are deployed APIs.
- Observability: application logs/metrics for granted/failed/capped claims, refund/adjustment, purchase failures, suspicious duplicate hash rates, shop economics. Avoid logging sensitive uploaded material or credentials.

## Tests and rollout
- Independent XP/Coin caps; exact one-time approvals; duplicate file/hash; delayed approval past weekly boundary; approval/rejection/reversal; tournament finalization/ties; level progression and retroactive reconciliation; concurrent purchases, insufficient balance and idempotent retries; inventory equip; university isolation; moderation permissions; rollback and migrations.
- Staging-only backfill dry run and migration before enabling earnings. Feature flags OFF until approved. No actual production deploy, credential rotation, production database mutation, or remote push without explicit authorization.
- After implementation, report actual files changed, tests, migration steps, contract schema, feature-flag state, unresolved policy issues and commit IDs.
