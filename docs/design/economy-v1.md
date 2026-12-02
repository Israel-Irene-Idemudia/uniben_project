# SK Coins: local foundation contract

Status: additive implementation, production disabled; formal SRS/CTO review
pending. See [recovery audit](../release2/updates/2026-11-05/09_RECOVERY_AUDIT.md)
and [approved defaults](../release2/updates/2026-11-05/02_ECONOMY_POLICY_V1.md).

The existing rewards app owns Coin transactions, effective-dated immutable rule
and cosmetic versions, purchases as ownership receipts, and equipped slots.
Coin totals are computed from their own ledger. No XP opening balance or legacy
redemption is converted. Source uniqueness and a locked auth-user row serialize
economic writes. SQLite tests do not establish PostgreSQL concurrency behavior.

All routes require authentication, an active university-associated account and
`coins_v1`. Missing flags are off. Buying/equipping/catalogue also require
`coin_shop_v1`; awards require `coin_earnings_v1`; contribution routes require
`material_contributions_v1`. No production flags are enabled or seeded on.
`legacy_rewards_frozen_v1` blocks new legacy XP-backed spends while allowing
historical receipt replay. Its activation belongs to the reviewed cutover.

## Implemented routes

Paths are relative to `/api/v1/`. JSON mutations require `Idempotency-Key`, except
the multipart upload, where duplicate content rejects with 409 and the caller
can recover submission state through its owned list. No student route accepts user IDs,
award amounts, client prices, inventory ownership or competitive advantages.

| Method | Path | Contract |
| --- | --- | --- |
| GET | `coins/wallet` | `currency: SK_COINS`, integer balance, transferable/cash_value false |
| GET | `coins/ledger` | Owned cursor page: id, signed amount, kind, reason, source, version, timestamp |
| GET | `coins/policy` | Effective enabled rule versions/amounts/caps, XP unspendable, legacy reconciliation state |
| GET | `coins/catalogue` | Current enabled SKU/version/name/slot/price/currency/asset/avatar_version |
| POST | `coins/purchases` | `{sku, item_version}`; immutable receipt, price_paid, remaining balance |
| GET | `coins/inventory` | Owned cursor page: receipt ID, item snapshot and equipped state |
| POST | `coins/equipment` | `{purchase_id, avatar_version}`; own compatible item only |
| GET | `contributions` | Owned cursor page: id, course_id, title, status, reward_status, XP/Coins, timestamp |
| POST | `contributions` | Multipart course_id/title/source/licence/publication_consent/upload; private pending record, zero reward |
| POST | `contributions/{id}/review` | Staff permission + same university; `{outcome, why, rights_reference}`; immutable decision and paired reward outcome |
| GET | `staff/contributions` | Permission-checked university pending queue; source, rights, consent and scan reference; cursor page |
| GET | `staff/contributions/{id}/file` | Same-university reviewer only; private PDF attachment, no-store, no public URL |
| GET | `staff/coins/rules` | `manage_coin_rules`; cursor page of immutable current/future/disabled versions |
| POST | `staff/coins/rules` | Global superuser + permission; code, amount, daily_cap, weekly_cap, effective_at, enabled, why |
| GET | `staff/coins/catalogue` | `manage_cosmetics`; cursor page including disabled/future versions and licensed mappings |
| POST | `staff/coins/catalogue` | Global superuser + permission; sku, name, slot, price, asset, licence, avatar_version, effective_at, enabled, why |

Catalogue price changes require confirmation of the current version. A disabling
version never falls back to an older enabled price. A repeated purchase key must
match the SKU/version; a different request conflicts. Ownership is one SKU per
student. Avatar slots are head/eyes/back/feet/upper_body only; skateboards and
competitive boosts are unsupported. No catalogue assets are invented or seeded
without licensed mappings. Staff services `publish_rule`, `publish_item` and
`adjust` check explicit permissions, reasons and audit records; global authoring
requires a superuser. Staff adjustment debits cannot make a wallet negative.

## Private contribution approval

PDF uploads are bounded to 10 MiB, signature/EOF checked, hashed and scanned.
`CONTRIBUTION_SCANNER` must name a trusted configured callable returning
`{clean: true, reference: ...}`. An absent or rejecting scanner fails closed.
`CONTRIBUTION_PRIVATE_STORAGE_ALIAS` must select an explicitly private,
non-default Django storage backend. Neither setting is provisioned here.
The model's storage refuses public URL generation. Files never enter the legacy
public Material list or shared RAG automatically. No provider is called in tests.

Review rejects self-approval, requires `materials.review_contribution` and the
actor's university, verified student eligibility, explicit rights/usefulness/
nonduplicate review evidence, and an effective enabled contribution Coin rule.
The transaction pairs the approved 25 XP adapter with the Coin rule (v1 default
10). The auth-user lock covers both ledgers and the decision. The two-reward cap
uses approval time in the university-configured Monday-start week. The third
approval can record publication eligibility but earns no reward and cannot pay
later on retry. Rejection and upload earn nothing. Decisions never silently
rewrite previous approval, marks or ledger history.

Legacy Material rows and historical `material_verified` receipts currently block
new contribution approval. Their missing hashes/rights evidence make automatic
deduplication unsafe. This is an explicit reconciliation gate, not an empty-data
assumption or a successful migration claim. When the contribution flag is on for
a student, the legacy PATCH verification reward path fails closed too.

## Objective practice earning adapter

The first successful objective-practice submission now verifies owned,
university-scoped, fully answered issued evidence before issuing Coins. Zero
accuracy remains eligible. The reviewed practice Coin rule defaults to +2 with
a six-Coin daily cap (three sessions); existing XP amounts and six-session caps
are independent. A missing/inactive XP rule does not suppress an otherwise
eligible Coin claim. An incomplete, unverified, foreign, competitive or
non-objective source cannot claim through this adapter.

When a Coin claim is written, the existing practice result gains
`coins: {status: awarded|capped, amount: integer, entry_id: integer}`.
The receipt is stored with the submitted result in the same transaction as XP
and the Coin ledger write. Retries return that result, including capped zero
receipts, without another payout or next-day deferral. Missing/off Coin flags
or rules preserve the existing result shape and XP behavior. Ordinary submission
replay does not backfill a session completed while earning was unavailable;
sources predating the current rule's effective date are also rejected.

University admin/model validation prevents ordinary timezone changes once Coin
award history exists. A separately reviewed timezone migration still requires
cap-window reconciliation. This increment adds no migration or production flag
activation. Human-theory practice has a different proof shape and awaits its
own Coin adapter; its existing completion XP and human marking remain unchanged.

## Remaining implementation and activation gates

- Legacy balance/material fingerprint inventory on an approved restored copy,
  row-count reconciliation, reviewed freeze/cutover and rollback rehearsal.
- Human-theory practice Coin adapter, near-duplicate tooling, withdrawal/re-review
  and compensating fraud workflows remain separate work. Staff HTTP authoring,
  pending review queue and private file access are implemented; no frontend UI
  or real licensed asset mapping is supplied here.
- D-18 mapping of new contribution evidence requires a reviewed adapter; new
  Coin rows never enter competition scores. Existing D-18/XP/tournament behavior
  remains unchanged. New theory work supports human-reviewed private practice;
  official theory tournament integration remains incomplete.
- Configured trusted scanner/private storage, licensed catalogue assets and avatar
  acceptance. Separate storage objects may need orphan cleanup after an outer
  database transaction fails; file storage is not transactionally rolled back.
- PostgreSQL simultaneous-spend/approval tests, restored-copy migration evidence,
  provider/staging/security/privacy/load checks and developer co-signatures.
- Verify reviewed timezone migrations and student-transfer cap windows during
  cutover review; ordinary timezone edits after Coin awards now fail validation.

Migrations prepared locally: cbt `0013`, rewards `0004`/`0005`, materials `0007`.
Only disposable test databases are migrated. Rollback disables flags and retains
ledger, purchase and approval evidence. No reverse data deletion is authorized.

## Quest, level and official-placement adapters

Eligible non-group, non-repeatable quests issue the reviewed +5 Coin default
after the authoritative proof/XP claim is recorded in the same transaction.
The Coin cap is independently 15/day in the university timezone. Capped sources
receive permanent zero receipts; ordinary completion replay cannot defer or
backfill them. XP and competition policies are unchanged.

Positive new XP award writes capture newly crossed effective level thresholds
while holding the student's lock. Each level issues the reviewed +10 default
once, with protected links to the level definition, triggering XP and Coin row.
Opening balances, administrative adjustments, old progress and Coin spending
do not manufacture level-up rewards or extra XP. Failed Coin issuance rolls
back the triggering XP transaction. No historical milestone migration runs.

Official placement Coins settle through the existing staff tournament settlement
operation after final results and resolved appeals. Competition ties remain
1,1,3 with +30/+30/+10 defaults. Rules must have existed at the initial final
publication; later policy publication does not invent historical entitlement.
Post-final result versions use compensating ledger entries and immutable
settlement evidence. Insufficient balance, eligibility, integrity or disabled
rules record a pending outcome instead of a negative wallet or rewritten row.

## Frontend and staff integration

All paths above are `/api/v1/`, use the existing Bearer authentication, v1 error
shape and request IDs. Lists return `{results, next_cursor}` except the existing
current public catalogue payload `{items}`. Staff publication defaults `enabled`
to false, creates a new immutable version and never toggles feature flags.
Publishing disabled versions retires an effective definition without falling
back to an earlier version. Required effective timestamps must be current/future;
use a future instant to allow for request latency. Staff mutations require the
same idempotency header as student JSON mutations. Changed bodies on the same
key conflict; retrying successful writes replays the original JSON response.
Staff permission and contribution university scope are rechecked before replay,
so a revoked reviewer or transferred staff member cannot bypass current access.
Clients must use server wallet/catalogue/inventory responses and cannot claim
awards, prices, membership or ownership. Frontend acceptance remains pending.

## Legacy read-only report

`legacy_reward_report --database <approved-copy-alias> --ack-restored-copy`
prints private JSON with schema version 1: profile count/points total, ledger
totals by kind/source, unlinked and invalid-linked redemption evidence,
catalogue prices, legacy material/award counts and per-user profile/ledger
discrepancies. `conversion_rate` is always null and `review_required` true.
It does not grant Coins, change XP, repair profiles, freeze spending or infer
an exchange rate. PostgreSQL runs in a repeatable-read read-only transaction.
Run only against the explicitly approved restored copy with isolated settings;
ordinary manage.py startup loads its environment. Keep reports private/outside
Git. Synthetic tests are not actual legacy reconciliation or cutover approval.
