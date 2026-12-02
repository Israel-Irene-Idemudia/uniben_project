# Paste into Codex — backend continuation (read full instruction)
You are resuming an **interrupted, partly completed Django backend** for SKHOLAR World Release 2 after a PC crash. Do not restart or redo completed phases.

Repository: C:\Users\DELL\Desktop\uniben_project
Intended dev branch: skholar-world-dev (verify)
Frontend repository: C:\Users\DELL\Desktop\skholar-frontend (reference read-only, if accessible)

FIRST: perform a non-destructive recovery audit. Inspect `git status -sb`, `git log --oneline -20`, `git remote -v`, changed/untracked files, migrations and recently executed tasks. Compare with latest local SRS.md, DECISIONS.md, PROGRESS.md, PHASES.md, docs/design/release2-handoff.md and test output. Do not trust a previous chat summary as evidence the files exist or commits were pushed. The machine previously suffered drive failure; the local branch may be ahead of origin, and `emergency-backup` may be behind the latest local commits. Do not reset/clean/rebase, switch dirty branches, change remotes, push to origin, deploy or run migrations on a live DB.

Read these NEW additive documents, if present:
- docs/release2/updates/2026-11-05/00_START_HERE.md
- docs/release2/updates/2026-11-05/01_SRS_ADDENDUM_DRAFT.md
- docs/release2/updates/2026-11-05/02_ECONOMY_POLICY_V1.md
- docs/release2/updates/2026-11-05/03_BACKEND_IMPLEMENTATION.md
- docs/release2/updates/2026-11-05/08_TEST_MATRIX.md

These represent the owner-approved new two-currency policy, pending formal SRS co-sign. Preserve existing welcome/daily XP, Past Questions scoring/caps, D-18 and tournament scoring. Add SK Coins as separately auditable, non-transferable, non-cash virtual currency. Approved useful lawful nonduplicate course-material submission gets 25 XP + 10 Coins **only on verified admin approval**, capped at 2 rewarded contributions per student per configured week. Implement configurable Coin earnings/caps, basic cosmetics, inventory, atomic purchasing and anti-fraud checks, adapting existing points/rewards code rather than duplicating it.

ORDER OF WORK:
1. Report exact recovery state, partial work, current tests, outstanding backend tasks and safe checkpoint plan.
2. Safely preserve incomplete code; only commit validated checkpoints to the dev branch. Do not squash existing history or pretend incomplete code is finished.
3. Build a requirement-vs-code matrix for this addendum and detect conflicts with later decisions. Request reviewer decision for actual conflicts; do not silently override existing policy.
4. Prioritize the previously interrupted backend feature and fix baseline test/build blockers first.
5. Implement new economy and approved-contribution requirements in small, tested commits, feature-flagged OFF for production until reviewed. Use backend-authored API contracts for frontend consumption.
6. Run relevant tests and report changed files, migrations, tests/passes/skips, exact HEAD, remaining gaps, deployment risks and safest next tasks.

No production migration, push, deployment or secret changes without explicit user authorization. You may proceed with local implementation after safe recovery, but do not take irreversible external actions.
