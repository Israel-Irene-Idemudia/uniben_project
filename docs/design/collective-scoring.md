# Collective scoring infrastructure

**2 November 2026 amendment:** [D-18 Release 2 v1](../skholar-claude-pack/docs/DECISIONS.md#release-2-v1-owner-decisions-2-november-2026) now approves category maxima 45/20/15/20, action points/caps, the 100-point weekly cap, all-eligible-member denominator and minimum five verified members/five active contributors for awards. Earlier unresolved-numeric statements below are historical. No production rule set was created, approved or activated. Validate supported semantics, mappings, eligibility/denominator timing, cross-unit caps, rounding and immutable archive behavior before using existing approval/activation infrastructure; unsupported policies remain pending. Collective points are independent of XP reward amounts.

D-18 approves four categories, not weights, point values, caps or action mappings. Its initial policies remain proposals. No production configuration, approval, activation or binding is seeded.

Draft rule items can explicitly map actions to categories. Staff with `leaderboards.preview_collective` can inspect non-final previews; supported hypothetical semantics are defined in `SUPPORTED_PREVIEW_POLICIES`, not assigned as business defaults. Synthetic test numbers are fixtures only.

`approve_rule_set` requires staff approval permission, a reason, explicit policy acknowledgement and a complete exact configuration. Approval hashes include mappings, weights, caps and policies. Editing invalidates approval. Activation requires matching evidence. `bind_season_rules` permits immutable university bindings only while a season is scheduled, using an approved active global or university rule set. Closing a season archives collective results atomically with personal snapshots.

Public department/faculty boards are isolated to the caller's university. Without approved bound rules they return pending status and no scores. Live results remain provisional; closed approved archives alone may be final. Spending, adjustments, quarantine and historical membership handling reuse the existing ledger/board infrastructure under explicitly configured supported semantics. No ledger or XP balance is changed.

Cross-unit allocation when a student's period cap binds remains unresolved; affected results return `policy_pending`. Lifetime aggregation across rule revisions also remains pending. Rounding, category mappings, numeric policies and alternate scoring semantics require explicit decisions before publication. PostgreSQL concurrency and query-plan checks remain release prerequisites.
