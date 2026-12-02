# SKHOLAR World R2 — crash continuity + economy amendment
**Date:** 2026-11-05\
**Status:** Product-owner-approved economy policy; technical implementation draft; CTO/sign-off still required under the original SRS change-control terms.

This pack is an **additive patch**, not a replacement for the SRS, `DECISIONS.md`, any code, existing F0–F7 documentation, or partially completed Codex sessions. Do not delete or overwrite earlier docs. The currently checked-out Django repository's latest `SRS.md`, `DECISIONS.md`, API contract and code are authoritative for existing work until a reviewed amendment supersedes a specific section.

## What changed
1. XP remains an unspendable measure of progression; official competition contributions remain separate.
2. Launch a separate non-transferable **SK Coins** economy for virtual cosmetic items, with ledger, wallet, purchases and inventory.
3. An approved eligible course-material contribution earns **25 XP + 10 SK Coins** exactly once, capped at two rewarded contributions per student in the configured business week; no reward at upload time.
4. Approved Coin rates/caps and suggested launch catalogue are specified in `02_ECONOMY_POLICY_V1.md`; these are configurable defaults, not permanent hard-coded magic numbers.
5. Student-contributed material and Lumora web-researched private study are distinct from staff-approved community publication and official course releases.
6. The 3D-first campus, course-first study, Flutter + Next.js/Three.js + Django separation, Quick Access and lightweight 2D mode remain unchanged.

## Safe sequence after crash
- **First recover**, in *each repo separately*: Git branch, HEAD, status, remotes, local diffs, untracked files, tests, pending Codex tasks. Do not treat an interrupted Codex command as completed.
- **Then checkpoint:** preserve dirty/untracked work, record exact base commit and tests; commit finished work only when safe. Do not reset, clean, force-pull, rebase, migrate live data or run deployment.
- **Then reconcile:** map this addendum to the latest backend decisions and frontend source; identify already-existing points/wallet/approval/inventory code; adjust plan rather than implementing duplicates.
- **Then implement in backend before wiring up frontend:** precise API contracts and staging tests first; frontend may mock agreed shapes while waiting. No invented endpoints.
- **Then verify** end-to-end including award-at-approval, caps, non-negative purchases, inventory sync, leaderboards unaffected and existing app regression.

## Placement (extract into either repository root, without overwriting anything)
- Frontend: `C:\Users\DELL\Desktop\skholar-frontend\docs\release2\updates\2026-11-05\`
- Backend: `C:\Users\DELL\Desktop\uniben_project\docs\release2\updates\2026-11-05\`

Use `05_CODEX_BACKEND_CONTINUE.md` for Codex in the backend window and `07_CODEX_FRONTEND_CONTINUE.md` for Codex in the frontend window. Launch them as independent workspaces. The developer should confirm staged acceptance of these changes via ordinary review; this pack does not claim a co-signature.
