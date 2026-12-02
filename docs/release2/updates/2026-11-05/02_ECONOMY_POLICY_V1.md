# SKHOLAR World Release 2 — Economy Policy v1 (approved configurable defaults)
**Approved product rules:** XP is unspendable; SK Coins are spendable virtual currency; 25 XP per eligible admin-approved contribution, max two per configured week; proposed Coin earning/price tiers accepted as v1 defaults. This document is an implementation baseline pending CTO change-control co-sign and current-backend reconciliation.

## Three distinct quantities
| Concept | Use | Spendability |
|---|---|---|
| **Lifetime XP** | Progression, levels, personal achievements; existing policy defines other uses | Never spendable; remain immutable ledger-based, audited corrections only |
| **Official competition contribution** | Weekly departmental/faculty/university standing per existing D-18, period eligibility and caps | Not spendable or bought; not automatically 1:1 with XP |
| **SK Coins** | Cosmetic inventory purchases only, using a dedicated append-only transactional ledger | Spendable, non-transferable, no cash value |

No XP-to-Coin exchange and no Coin-to-XP exchange. Never duplicate the existing points/rewards currency: inspect and adapt or migrate it safely with documented balance preservation.

## Verified awards (separate from older XP policies)
| Activity | XP | Coins | Conditions |
|---|---|---|---|
| First eligible verified joining | **existing +50 XP** | **0** | Once, including existing-student eligibility/backfill per latest backend decision |
| Eligible daily return | **existing +5 XP** | **0** | Not on joining day, per existing rules |
| Fully completed Past Questions practice | **existing +10 XP** | **+2** | XP max six rewarded sessions/day; Coins max three sessions/day, even when result is 0%, provided legitimate full submission |
| Approved genuine lawful nonduplicate material | **+25 XP** | **+10** | Max two rewarded contributions/student/backend-configured week, after admin approval only |
| Eligible ordinary quest | Existing published XP rule | **+5** | Coins max **15/day** from ordinary quests; verified quest completion |
| Newly attained level | No additional level-up XP | **+10** | Once per level reached; retroactive onboarding migration needs dry run and staff-approved reconciliation |
| Official tournament rank 1 | Existing official placement XP | **+30** | Only once after finalized results and completed appeals |
| Official tournament rank 2 | Existing official placement XP | **+20** | Same conditions |
| Official tournament rank 3 | Existing official placement XP | **+10** | Same conditions |
| Other tournament rank/participation | Existing participation XP | **0** | Do not grant placement Coins for unplaced competitors |

Official tie ranking remains **1,1,3** (competition ranking). Students sharing an official placement rank receive that rank's corresponding Coins. Audit all issuer decisions; no award for pending, voided or provisional results.

## Time windows, eligibility and retries
- Read the application's **existing configured business timezone and weekly competition/reward boundary**; do not hard-code new date boundaries without reviewing the current policy. Apply consistent server timestamps; never trust client device time.
- Contribution cap is evaluated at the authoritative **reward approval time**. If a third contribution is legitimately approved within the same configured week, it can be accepted for publication but earns no capped reward; display eligibility and the reason. Do not automatically defer an ineligible award into later weeks.
- A contribution can earn the approved reward **once for the same student/content approval event**; duplicate file or near-duplicate submissions and reapprovals must not yield repeat XP or Coins. Admin decisions must be attributable, permission-checked, and logged.
- Independent quotas: XP caps do not automatically cap Coins unless explicitly defined; Coin caps do not alter XP. All award types need stable idempotency keys and atomic issuance.
- Reversals for fraud are compensating ledger transactions with mandatory reason, original-event reference, reviewer identity and audit trace. Never edit or delete ledger history; protect against negative wallet balances.

## Launch-shop catalogue (v1 configurable item defaults)
| Item | Initial default | Availability | Constraints |
|---|---:|---|---|
| Campus cap | **30 Coins** | Launch | Cosmetic avatar head item |
| Basic accessories / glasses | **20 Coins** | Launch | Cosmetic only; verify avatar parity |
| Blue backpack | **75 Coins** | Launch | Cosmetic avatar back item |
| Campus sneakers | **60 Coins** | Launch | Cosmetic only |
| SKHOLAR hoodie | **110 Coins** | Launch | Cosmetic avatar upper body |
| Campus skateboard | **200 Coins** | **Feature-flagged OFF until tested** | Optional visual/movement style; never faster in competitive quests |

Existing approved price bands for new catalogue items: outfits **40–120**, bags **30–80**, accessories **15–60**, skateboards **120–250** Coins when enabled. Prices must be effective-dated, admin-configurable and shown before purchase; the transaction records the exact price/version charged. Treat demo prices as initial defaults and validate earning/spending balance with beta telemetry.

## Hard prohibitions / economy integrity
- No paid XP, answer reveal, extra official attempts, academic access gating, competitive stat boosts, preferential course access or leaderboard manipulation.
- No cash purchases, conversion to/from naira or other fiat, gifting, Coin transfers, trading or cash-out in R2.
- Coin ownership and inventory are not claims accepted from clients.
- All debit+ownership writes are transactionally atomic with locks or equivalent; concurrent double-spend prevention and duplicate purchase idempotency.
- Staff may make auditable grants/corrections under role restrictions; never expose a client endpoint to claim arbitrary amount.
- University/department identity boundaries and privacy rules continue to apply. Catalogue may be shared, but profiles, wallet, ownership and approvals cannot leak across users or university contexts.
- Shop, Coin earning and experimental asset classes have independent feature flags, disabled until reviewed on staging.
