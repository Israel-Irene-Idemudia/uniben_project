# TPS-SKH-SRS-001 — Release 2 Economy & Community Materials Addendum
**Document ID:** TPS-SKH-CR-ECO-2026-11-05\
**Proposed version:** R2 economy addendum v1.0, 2026-11-05\
**Product direction:** Owner approved; **formal CTO review and SRS 16.3 sign-off outstanding**.\
**Baseline:** Existing October 2026 SRS plus later *actual* `uniben_project/SRS.md` and `DECISIONS.md` (must be reconciled in local repos; not supplied here).\
**Do not replace:** Original SRS or prior frontend SRS draft. Append a cross-reference after review, preserve historical decisions.

## Requested change summary
The previous Skholar points/rewards interface becomes a **two-balance model**: lifetime XP (not spendable) and SK Coins (spendable, non-transferable), plus a separate official competition contribution score governed by existing D-18 and tournament rules. Add a limited virtual cosmetics shop. Reward eligible useful, lawful, nonduplicate course material contributions with XP/Coins **only after admin approval**, and maintain the course-first experience rather than a public PDF-list-first interface.

## New requirements (stable provisional IDs; avoid collision with existing IDs)
| ID | Requirement (shall) | Owner | Client |
|---|---|---|---|
| BE-ECO-01 | Maintain independently auditable XP, official collective competition scoring and Coin transactions; no Coin purchase changes XP or standing. | Backend | all |
| BE-ECO-02 | Maintain atomic, append-only Coin transaction history and server-derived balance; unique idempotency for earning, spends, grants and reversals. | Backend | all |
| BE-ECO-03 | Award Coins only for server-verified activity per versioned rules/caps in policy v1, incl. stage-specific tournament results. | Backend | all |
| BE-ECO-04 | Maintain authorized cosmetic catalogue, virtual shop purchases, owned inventory and equipped items; prevent double-spends and cross-user access. | Backend | all |
| BE-ECO-05 | Provide authorized staff moderation, configurable effective-dated rules/prices, fraud reviews and auditable adjustments. | Backend | admin |
| BE-MAT-01 | Accept student-submitted materials with course metadata, file validation/scanning, privacy, rights declaration, dedupe and review statuses. | Backend | Flutter, web |
| BE-MAT-02 | Award 25 XP + 10 Coins once upon qualifying administrator approval, limited to two eligible contributions per student per backend-defined week; no award on upload, rejection or duplicate. | Backend | Flutter, web, admin |
| BE-MAT-03 | Separate personal private learning use, approved community-source publication and approved structured-course release; prevent unauthorised public redistribution. | Backend | all |
| FE-F-ECO-01 | Show XP/progress and Coin balance distinctly; give student a transparent Coin history and reward eligibility explanation. | Flutter | Android |
| FE-F-ECO-02 | Provide basic cosmetic shop, purchase confirmations, inventory/equip and non-purchaseable/loading/declined states; no academic paywalls. | Flutter | Android |
| FE-F-MAT-01 | When materials missing, offer 'Study with Lumora using trusted online sources', 'Upload material' and 'Request material'; clearly label temporary study vs verified course. | Flutter | Android |
| FE-F-MAT-02 | Show submission-review status and admin-approved contribution reward only after backend acknowledgement. | Flutter | Android |
| FE-W-ECO-01 | World HUD displays XP and Coins separately; shared shop accessible via Quick Access and suitable in-world destination; cosmetics rendered from backend inventory. | Web | browsers |
| FE-W-MAT-01 | World library/course entry exposes the same missing-material and contribution actions as 2D. | Web | browsers |
| FE-A-ECO-01 | Staff console manages materials, Coin rules, shop/catalogue, fraud review and auditable adjustments with role separation. | Admin | staff |
| NFR-ECO-01 | No real-money purchase, exchange, transfer, cash-out, sale of official XP, competitive advantage or paid access to essential academics in Release 2. | Both | all |

## Existing SRS areas to amend in a reviewed change (do not bulk-replace)
- Section 1.3 locked decisions / decisions log: add a new owner-approved economy decision; retain D1–D8.
- Backend Sections 4.4–4.7 XP/quest/progression, 4.9 materials, 4.15 moderation and 4.20 operations: cross-reference new immutable Coin ledger, upload approval and economy caps.
- Frontend Section 5 world HUD/avatars/POIs; Section 6 Flutter course discovery, progression and quick access; Section 7 admin console.
- Sections 8–10: CoinWallet or computed balance, CoinTransaction, CoinRule, ShopItem, Purchase, InventoryItem, Equipment, MaterialContribution, ReviewDecision and permissions; API contracts, abuse tests, observability and cost limits.
- Sections 12, 14–16: Release 2 gate for shop/wallet, migrations, rollback, audit and co-sign.

## Preserve existing decisions
- 3D-first after login, quick-access navigation, lightweight Study Mode, white/blue design.
- Course-first structured lessons, AI grounding and legitimate source rights.
- Current backend XP, daily/one-time welcome logic, Past Questions session caps, D-18 collective rules, tournament fairness, anonymity, uni isolation, the latest validated model selection and provider quotas.
- No unreviewed production deployment or branch push.

## Explicitly deferred / requiring review
- Retroactive level milestone Coins for existing students: perform dry-run reconciliation with staff approval; do not silently omit or double-credit.
- Rights verification/permission for contributed textbooks and notes.
- Shop cosmetics and 3D asset licensing; skateboards gated until animation/performance review.
- Exact stable API paths and existing points-service migration strategy must be discovered in the actual code before contracts are finalized.
