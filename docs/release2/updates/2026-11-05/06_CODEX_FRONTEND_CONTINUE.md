# Paste into Codex — frontend continuation (read full instruction)
You are resuming an **interrupted, partly completed Flutter/frontend revamp** for SKHOLAR World Release 2 after a PC crash. Do not redo F0–F7 work already completed or discard changes from Javin's original Flutter application.

Repository: C:\Users\DELL\Desktop\skholar-frontend
Intended dev branch: release2-frontend-dev (verify)
Backend repository: C:\Users\DELL\Desktop\uniben_project (READ-ONLY reference)

FIRST: non-destructive recovery audit. Inspect `git status -sb`, `git log --oneline -20`, `git remote -v`, changed/untracked files and docs/release2/ progress files; identify what the last Codex execution accomplished vs left half-finished. Never reset/clean, force overwrite uncommitted changes, push to Javin's main, auto-deploy, or assume CLI session transcripts survived the crash.

Read existing docs in docs/release2/ including SRS_RELEASE2_FRONTEND_DRAFT.md, FRONTEND_PHASES_F0_F7.md, UX_UI_BLUEPRINT.md and last Codex reports; reconcile with latest backend SRS.md and DECISIONS.md. Do NOT replace the currently active SRS with this addendum. Also read:
- docs/release2/updates/2026-11-05/00_START_HERE.md
- docs/release2/updates/2026-11-05/01_SRS_ADDENDUM_DRAFT.md
- docs/release2/updates/2026-11-05/02_ECONOMY_POLICY_V1.md
- docs/release2/updates/2026-11-05/04_FRONTEND_IMPLEMENTATION.md
- docs/release2/updates/2026-11-05/08_TEST_MATRIX.md

The approved experience remains: 3D campus default after login; Quick Access to academic/community activities; low-data 2D Study Mode fallback; course-first learning rather than mere PDF lists; attractive cohesive white-and-blue design; Flutter + Three.js using one Django backend.

NEW POLICY: XP is an unspendable lifetime measure, official competition score separate, SK Coins independently earned and spent on virtual cosmetics; +25 XP and +10 Coins once for each eligible admin-approved community material contribution, capped 2/week. Other reward caps/rates in policy v1.

ORDER OF WORK:
1. Report exact code and working tree recovery state, incomplete screens, recently finished F0–F7 tasks and build/test results.
2. Preserve/checkpoint current implementation safely before extending anything. If toolchains are missing, identify the blocker instead of faking successful builds.
3. Inventory existing rewards/points, avatar, material upload, course discovery, shop, auth handoff and API modules. Detect overlaps and map backend contracts read-only.
4. Resume and complete the interrupted frontend phase before expanding scope; work in small commits.
5. Add economy UI incrementally: distinct XP/Coins labels, shop/inventory/equip, review-only material rewards, Lumora missing-course choices, staff UI if frontend repo is responsible. Reuse existing widgets. Mock only in explicitly dev-only mode while Django endpoints are pending.
6. Verify Android/web UI, 2D fallback, safety states and end-to-end journey; finish with exact commit SHA, changed files, tests and backend blockers.

No changes to Django repo from this frontend session, no auto-push or deployment, and no wholesale replacement of active SRS/source.
