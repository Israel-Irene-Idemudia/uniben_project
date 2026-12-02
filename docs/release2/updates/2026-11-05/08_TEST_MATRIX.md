# Release 2 economy and materials — acceptance matrix
| ID | Scenario | Expected |
|---|---|---|
| T01 | Student uploads material; admin has not decided | No XP or Coin award, status pending |
| T02 | Admin approves qualifying unique authorized material | Exactly +25 XP and +10 Coins once, atomic, auditable |
| T03 | Same approval retried twice / network retry | No duplicated reward or second inventory grant |
| T04 | Third eligible approval in same configured week | Content may be approved; capped XP/Coins not awarded, clear reason |
| T05 | Upload rejected, withdrawn, duplicate or without rights | No eligible contribution reward; staff retains decision history |
| T06 | Existing student approved contribution before rule enabled | Documented migration/retroactivity policy; no silent double credit |
| T07 | Practice full submit, grade 0% | Existing practice XP if eligible; +2 Coins when within first 3 rewarded sessions of day |
| T08 | Fourth–sixth eligible practice same day | Existing XP may continue; practice Coins stop after 3 daily |
| T09 | Ordinary quest earned 4 times in one day | Max 15 Coins total; XP unaffected |
| T10 | Level reached for first time | Once +10 Coins; repeat event gives 0 |
| T11 | Existing users' prior levels | Dry-run, staff-approved backfill; no duplicate grants |
| T12 | Final tournament with official ties 1,1,3 | +30, +30, +10 Coins respectively, after appeals and finalization |
| T13 | Provisional/voided tournament | No placement Coins |
| T14 | Purchase cosmetic with enough Coins | Exactly one debit + inventory grant, XP/rank unaffected |
| T15 | Insufficient Coins / concurrent purchase requests | No negative balance, no double-spend |
| T16 | Replay purchase with same idempotency key | Same outcome, no repeat debit |
| T17 | Student attempts to buy quiz answers/official XP | Not offered and server rejects unauthorized SKU |
| T18 | Student switches Flutter / web / 2D mode | Consistent XP, Coin wallet, inventory and equipped avatar |
| T19 | WebGL fails/weak network | Essential course learning and shop access remain available through 2D fallback |
| T20 | Unauthorized user reads another user's wallet | Server permission denies and logs |
| T21 | Moderator without finance privilege alters shop prices | Denied and audited |
| T22 | Fraud reversal after spent Coins | Audited corrective workflow; wallet never silently negative |
| T23 | Wrong-university material/course access | Correct authorization and isolation; no unintended exposure |
| T24 | Private uploaded file for Lumora study | Remains private; no contribution XP until separately consented and approved |
| T25 | No approved material: research via Lumora | Source-cited personal study available if enabled; not mislabelled approved official course |
| T26 | New shop SKU assets | Proper licence/attribution and size/performance budgets verified |
| T27 | Legacy points to Coins migration | Existing balances preserved or reconciled per reviewed migration report; no duplicate wallet |
| T28 | Shop disabled via feature flag | No purchases; XP, courses, competitions remain functional |

### General regression
Continue existing Django and Flutter tests for auth, welcome/daily XP, D-18, tournament rankings, Past Questions question security, classroom isolation, avatar schema, 3D-first entry, offline course access, accessibility and privacy. A partial pass is reported honestly with skipped tests and reasons.
