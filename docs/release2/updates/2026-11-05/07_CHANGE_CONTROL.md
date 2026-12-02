# Change-control log — economy addition while work is in progress
**Proposed CR:** CR-R2-ECONOMY-2026-11-05 (use next available ID after checking real `DECISIONS.md` / SRS log; avoid reusing CR-01/02).\
**Requested by:** Product owner, 2026-11-05.\
**Owner decision status:** Approved business policy for SK Coins, rate caps, cosmetics, 25 XP for approved material, 2/week limit.\
**Formal developer co-sign:** Pending. No signature inferred.

### Why this is a separate addendum
Current frontend/backend Codex sessions may have interrupted uncommitted work. Overwriting the active SRS could cause the agents to redo work, invalidate unfinished code, or implement two incompatible reward systems. This update is **additive** and cross-referenced until review.

### Impact
- **Backend:** reward source-of-truth, approvals, Coin ledger, legacy rewards migration, shop catalogue, inventory, permissions, admin rules, tests and APIs.
- **Frontend:** HUD, wallet/points labels, shop and avatar equip, upload moderation state, missing-course alternatives, World and Study Mode parity.
- **Ops:** new feature flags, staging migration and concurrency tests, Coin economics, item asset rights, audit, rollback and admin runbooks.

### Required record before merging
| Item | Evidence |
|---|---|
| Baseline commit(s) | Backend HEAD and frontend HEAD after crash, with `git status` |
| Existing policy conflicts | Link to latest SRS/DECISIONS.md rule and resolution |
| Pre-existing reward data | Data retention/migration plan with dry-run counts |
| API contracts | Reviewed versioned schemas; no guessed endpoint |
| Security | Idempotent grants/debits, rights and duplicates checks, permission tests |
| Reviewer | Javin/CTO co-sign decision and date per standing change control |
| Release gate | Acceptance tests, asset licences, beta economy behavior, feature flags |

No production enablement follows solely from product approval or this draft.
