# Backend recovery audit, 5 November 2026

Recovery base: `ec0d76a8079bfac8d03a72ef94a12b3c2d43a617`, branch `skholar-world-dev`.
At inspection, local tracking refs showed 47 commits ahead of origin and zero
ahead/behind emergency-backup. These are cached refs, not live remote verification.
No fetch, push, branch switch, reset, clean, deployment or persistent migration ran.

The supplied pack was nested under
`SKHOLAR_R2_Continuity_Economy_Update_2026-11-05/`. Its nine documents were copied
without overwriting files to this canonical directory; originals remain intact.

## Recovered implementation and evidence

| Area | Actual evidence | Status |
| --- | --- | --- |
| Foundation phases 0–7 | Git history, canonical PHASES/PROGRESS and design handoff | Engineering implemented; acceptance and several data/operations checks remain open |
| Phases 8–10 | `a4170d3`, `fd6a1a8`, `c0a5bca`, `99ad4a5` | Badges/social, classrooms, shared AI and rights-gated learning implemented, default off; external acceptance incomplete |
| Phase 11 | `78f8dbf`, `efa7447`, readiness matrix | Local gate preparation complete; PostgreSQL, providers, load, clients, security and signatures remain gates |
| Practice rewards | `a0ee27b` | Versioned count-cap reconciliation committed |
| Welcome/daily | `386daa9` | Verified identity/affiliation, eligibility and versioned rewards committed |
| D-18 | `08016a5` | Frozen membership and scoped weeks committed |
| Tournaments | `ec0d76a` | Reviews, appeals and compensating XP settlement committed; production off |
| Human theory | Eight tracked files modified plus five new Python files and migration `0013` | Interrupted, uncommitted; not a completed phase |
| Economy/material contribution amendment | This pack; existing `rewards`, `xp`, `materials` inspected | New economy not implemented at recovery; legacy compatibility must be preserved |

Historical `tournament-release-regression.log` reports 897 run, 16 skipped,
zero failures (881 passed). This is pre-crash evidence, not a fresh regression.
`theory-focused.log` has no completed test result.

Fresh recovery validation passed system/migration consistency but failed importing
`cbt.test_theory`: all 10,628 bytes were NUL. A scan of tracked/unignored Python
and Markdown found no other NUL-containing files. The original was copied intact
to `.recovery/2026-11-05/test_theory.py.crash-original` before reconstruction;
the tracked diff was preserved as `tracked.patch` in the same directory.
These are local recovery artifacts, not an off-device backup.

Other existing untracked diagnostics, PDFs, `.claude` data and the supplied pack
remain preserved. They are not automatically staged or treated as source.

## Requirement reconciliation

The SRS baseline remains historical. DECISIONS dated 2/4 November supersede older
pending-policy prose for rewards, D-18 and tournaments. No prior phase is restarted
and no completion tick or signature is inferred. Formal economy co-sign remains
pending; local default-off implementation is authorized by the current request.

| Addendum | Existing code / gap | Implementation boundary |
| --- | --- | --- |
| BE-ECO-01 | XP ledger, personal board exclusions, D-18 engine exist | Coin spends must never enter XP or competition scoring |
| BE-ECO-02 | `rewards.Redemption` spends XP-backed points via `spend_points`; no Coin ledger | Extend rewards app; preserve old rows; no automatic conversion |
| BE-ECO-03 | Verified practice, quest and final tournament source records exist | Independent Coin caps and immutable claims; no client award amount |
| BE-ECO-04 | Server-owned RewardCatalog exists; no cosmetic ownership/equip | Separate versioned cosmetic definitions in rewards, atomic ledger+ownership |
| BE-ECO-05 | AuditLog, feature flags and staff permissions exist | Reuse permission/audit infrastructure; effective-dated rules; flags off |
| BE-MAT-01 | Legacy Material has boolean verification and faculty/department; no hash, rights/scanning review history | Add protected contribution evidence; do not reinterpret legacy boolean as rights clearance |
| BE-MAT-02 | Legacy PATCH awards `material_verified`; bulk admin verification does not | New approval transaction must prevent both legacy and new awards for one material; approval-time weekly cap |
| BE-MAT-03 | Learning SourceMaterial rights/publication already separate | Contributions remain private until explicit permission/review; no automatic RAG indexing |
| NFR-ECO-01 | Legacy airtime redemption remains | Actual policy conflict: retain history and compatibility until reviewed cutover; never offer legacy airtime as a Coin product |
| FE-* | Backend session only | API contracts and evidence supplied; frontend untouched |

## Decisions requiring review

D-1/D-2 and SRS BE-04.1/04.6 permit legacy spending and require balance
preservation. New policy makes XP unspendable and Coins cosmetic-only. The owner
answered during this recovery: freeze legacy balance pending reconciliation.
Do not infer a conversion rate or rewrite opening balances. The eventual cutover
must disable legacy spending, retaining receipts and historical totals. Existing level milestone backfill also requires
dry-run/staff approval. Neither issue blocks isolated default-off foundation work.

Before any cutover, run a read-only inventory on an explicitly approved restored
copy: counts/sums by XP kind, old points source, redemptions with/without ledger
links, catalogue prices, contribution legacy awards and per-user discrepancies.
The ignored local `db.sqlite3` was independently opened with SQLite `mode=ro`
and `query_only=ON`, without Django settings or `.env`: profiles, redemptions and
materials each contain zero rows; XP ledger/rules and RewardCatalog tables are
absent. It records rewards 0001, materials through 0006 and cbt through 0002.
Its file hash remained unchanged. The local aggregate report is preserved in
`.recovery/2026-11-05/local-sqlite-inventory.json`. This stale artifact is not
configured/shared/production database evidence and cannot satisfy reconciliation.
No shared-source row counts are claimed here. Reconcile each user, retain stable
source references, and make any migration claim unique and retry-safe. Rollback
disables new writes/flags while preserving all financial and approval history;
never reverse a schema migration by deleting student transactions.

## Safe checkpoint sequence

1. Preserve crash evidence; reconstruct and test the interrupted theory workflow.
2. Fix actual baseline blockers; run isolated regression before marking it validated.
3. Commit only explicit validated source paths, excluding unrelated/private artifacts.
4. Add Coin ledger/rules in rewards, then shop, then rights-verified contributions
   and source adapters in small tests/checkpoints. Missing flags always fail closed.
5. Publish actual API shapes and remaining gaps. PostgreSQL locking and restored-copy
   migrations remain separately required; SQLite cannot prove concurrency safety.

## Validated continuation evidence

Reconstructed six private human-theory tests and corrected the actual UUID JSON
audit failure. Initial theory/Coin foundation focused run: 12 passed. Subsequent
contribution/API focused run: 149 passed. These overlap the full regression and
are not added to its totals. The intermediate broad run had one API catalogue
coverage failure; the missing routes were catalogued before the frozen final run.

Frozen application-code regression: **941 run, 925 passed, 16 PostgreSQL/vector
skips, zero failures/errors**, 1077.383 seconds. Additional positive configured
synthetic scan/private-memory upload and renamed-duplicate check: **one passed**,
4.286 seconds, with application code unchanged. System and migration consistency
checks passed. `git diff --check` passed. Local ignored evidence files:
`recovery-final-regression-20261105.log`, `recovery-private-upload-20261105.log`.

New prepared migrations are cbt 0013, rewards 0004 and materials 0007. No persistent
or shared database migration was run. Default-off foundations do not establish
the remaining Coin source adapters, complete staff tooling, legacy migration,
official theory integration, real scanner/storage provisioning or PostgreSQL
concurrency acceptance. See [current implementation contract](../../../design/economy-v1.md).

## Follow-up after the next restart

Recovered the staged checkpoint without reset or discarding source. Corrected
Windows text-mode CRLF expansion in the local index helper and preserved the
pre-resume staged patch. Verified local commits: `83a7522` human theory,
`fe999b1` Coin foundation, `127f41b` private contribution approvals. Original pack
and unrelated diagnostics/PDFs remain untouched.

Then added the verified objective-practice Coin source adapter and an ordinary
timezone-edit guard after Coin awards. Focused run: 66 tests, 65 passed, one
PostgreSQL skip. Final competitive/tournament/D-18/source-boundary integration:
65 tests, 60 passed, five PostgreSQL skips, zero failures/errors. No schema drift
or new migration. These checks overlap and are separate from the earlier full
941-test baseline. Source adapters for other earning types and the documented
external/reconciliation gates remain incomplete. No remote or production action.
