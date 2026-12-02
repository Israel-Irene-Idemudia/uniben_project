# Flutter + Three.js frontend — incremental implementation requirements
**Repository:** `C:\Users\DELL\Desktop\skholar-frontend`\
**Expected dev branch:** `release2-frontend-dev` (inspect; never assume)\
**Django is read-only from this Codex session.**

## Recover and preserve work
- Inspect actual frontend Git branch, worktree, newest commits and untracked source; check `docs/release2`, previous F0–F7 progress and currently runnable app. Reconcile crash-interrupted work before any broad design changes.
- Keep the approved **3D-first entry**, **quick-access study path**, lightweight 2D fallback, **Take a Course**, white/blue design and responsive accessibility. Do not revert to the older PDF-list-first UI or a dashboard-first default.
- If Flutter SDK, Android SDK, Node or web dependencies are missing, document what needs installing; do not claim an unexecuted build passed. Restore deps using lock files when possible.

## Screens and states
1. **HUD / Profile:** XP label as lifetime/nonspendable progress, independent `SK Coins` wallet amount, transparent eligible-award explanations. Competitive team score labeled separately where shown.
2. **Virtual Shop:** available cosmetics, prices, item previews, student Coin balance, lock/level requirements where applicable, loading/empty/unavailable/offline/failure states; atomic purchase confirmation from backend; no optimistic irreversible Coin decrement.
3. **Inventory and avatar:** owned/equipped states, slots, preview and save. Shared avatar schema between Flutter creator and web-world renderer. Skateboard UI gated until performance/animation tests pass.
4. **Contribute materials:** user flow to submit course notes/PDF with course identifier, origin/licence declaration and publication consent; status chips `submitted`, `under review`, `approved`, `rejected`, `withdrawn`; accurate +25 XP/+10 Coins acknowledgement only from backend approval response or ledger event, no immediate upload reward.
5. **Missing material:** structured course placeholder offers `Study with Lumora using trusted online sources` (personal source-cited draft, not official), `Upload a material`, `Request this course` with no pseudo-verified content. Course release separate from document approval.
6. **Quick Access / 2D Study Mode:** study courses and purchase cosmetics without navigating 3D; world library and shop building affordances must resolve to same backend state, no alternative currency or wallet held in JS/Flutter.
7. **Admin console:** operator-approved submission queue, reward eligibility and caps, source-rights flags, price and catalogue management, audit log and appeals where backend authorizes. The frontend must not infer staff permissions from local toggle flags.

## API and consistency rules
- Backend contracts first; document existing routes and payloads, make typed clients with centralized auth and error handling. No invented fixed paths to production APIs.
- Cross-surface parity: One Django account, one wallet, one XP ledger, one inventory, one published course set.
- No showing a successful reward, purchase or official result until the server confirms it. Loading, retry, network failures, timeouts, duplicate submission and stale cached balances are handled truthfully.
- Preserve old reward UI where useful, but never expose legacy spendable points alongside Coins as an accidentally third currency. Migration plan from backend is authoritative.
- Add UI/widget/e2e tests and device performance coverage; verify Android/web behavior and fallback for unsupported WebGL.

## Deliverables and no-go
- First produce implemented/missing matrix from the recovered code and latest backend contracts. Avoid editing unrelated unfinished screens.
- Then integrate approved v1 economy when endpoints are ready; meanwhile document UI contracts or mock using clearly marked test fixtures behind a dev-only flag.
- Never deploy, push to shared `main`, alter backend files, or silently replace active SRS/docs. End with file list, test output, screenshots from running builds, blockers and commit SHA.
