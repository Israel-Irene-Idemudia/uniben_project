# D-18 Release 2 activity scoring

Approved sources: Release 2 v1 owner decisions and completion-policy approval in DECISIONS.md. 45/20/15/20 are absolute category point maxima, never additional percentage multipliers. No production policy or feature is activated by this implementation.

## Versioned rules and periods

Reuse ContributionRuleSet drafts, exact-configuration approval hashes, activation/retirement, immutable SeasonContributionRules bindings and CollectiveSnapshot archives. The verified_activity_points policy is a separate engine version; legacy weighted-XP configurations and historical results keep their old semantics. v1 drafts require the approved category/action defaults, explicit university scope, 100-point cap and no XP weight items. prepare_collective_v1 previews by default; --execute authors only a draft, never approves, binds or enables it. Existing admin/service approval and future binding remain separate explicit operations. Optional membership divisions require ordered disjoint min_members/max_members ranges and explicit min_groups. No division thresholds are seeded or guessed.

Universities now have an explicit competition_timezone. New university-scoped Season rows retain their calendar timezone and require aware future Monday-midnight windows ending the next local Monday. UTC storage accounts for DST (167/169-hour weeks where appropriate). One open period per university/kind is separate from the retained legacy global season constraint. Existing global UTC/Lagos windows and archives are not reinterpreted. New client lookups prefer the caller's scoped period and fall back to legacy global periods; foreign scoped season IDs are hidden. University-scoped archives contain only that university's units. Reward schedules must match a configured university calendar; changing an existing reward timezone requires separate migration review.

create_university_week defaults to a no-write preview. Supply university-id/monday/name and the configured timezone is used. Explicit execution needs actor-id/reason and scoped season permission; it creates scheduled state only. New university periods cannot open before their window or finalize before its end. Bound calendars cannot be rescheduled. Scoped season operations require same-university permissions (superuser exception).

## Frozen membership

Private immutable StudentEligibilityEvent records capture real verification, email/active-state, identity-claim, profile and suspension transitions. They contain eligibility/university and timestamps, not emails, matric numbers, keys or identity fingerprints. record_student_eligibility can initialize current evidence before a FUTURE cutoff; preview is default and execution never backdates facts or awards XP. This matters for restored copies that already contain verified students but predate event recording.

Opening a bound v1 week freezes the last eligible event at or before Monday 00:00 and the corresponding StudentDepartmentHistory membership. The persisted freeze/member rows cannot be edited or deleted. A delayed opener still excludes newly verified students and transfers after the cutoff. Missing historical eligibility/membership is not guessed or reconstructed from today's dropdown. Changes apply next week. Eligible inactive learners stay in the denominator; currently suspended/deleted/unverified/duplicate identities are excluded without rewriting the freeze.

An authorized explicit membership correction appends original/corrected facts, reviewer, reason and version. It cannot manufacture missing eligible cutoff evidence. Original rows stay intact. Closed published results change only through a separate authorized versioned archive correction.

## Trusted proof adapters and caps

- Practice: six distinct full valid university-bound practice sessions, five contribution points each; zero-percent accuracy is eligible. Points do not depend on practice XP payment or daily XP caps.
- Assessments: three staff-verified topic assessments at >=80%, five points each. Verification reclassifies an existing learning proof through an immutable assessment record rather than duplicating it across practice/assessment categories.
- Quests: four distinct validated completed QuestProgress records, five points each. The quest completion is its own approved action; the legacy policy allowing quest validators to use learning/attendance proofs is preserved.
- Participation: three immutable verified attendance records (including authored eligible online events), five points each. Student registration is not attendance proof.
- Original contributions: two owned, verified, university-scoped materials with explicit authorized originality review, ten points each. Legacy verification alone does not assert originality; no raw documents are copied into scoring evidence.

Protected source links and unique source keys prevent duplicate activity proofs. Practice/quest/attendance completion signals feed the new engine only behind collective_v1, seeded OFF. Assessments/original contributions require same-university review permission. New practice sessions retain their issued university; older unbound sessions are not silently assigned a tenant. No D-18 operation creates personal XP. Ordinary reward/quest/material policies remain separate, including unfinished event/contribution XP default reconciliation.

The engine applies chronological per-action counts/category caps and the total cap once per student and period. The same capped points flow through frozen department/faculty/university. Group score is numerator/eligible-member denominator. Compare Fraction values exactly; display Decimal values with ROUND_HALF_UP to two decimals. Distinct scores displaying identically do not tie. Genuine ties use competition ranks 1,1,3. Official collective award eligibility requires >=5 eligible members and >=5 contributors with at least one valid non-quarantined activity. Optional divisions suppress division award eligibility until the authored minimum group threshold is met. No automatic cash/group XP prize was invented.

## Integrity, archives and correction

Existing XP quarantine exclusions apply to associated source awards, including quest awards attached after completion; explicit collective evidence review can quarantine, clear or confirm an activity. No permanent ban automation is introduced. Revoked material verification stops its activity from contributing. Staff-only review/correction APIs require idempotency, permissions, university isolation and reasons.

Closing a v1 season captures one private immutable CollectiveScoringEvidence dataset (eligible frozen memberships, capped scores, category points and accepted activity IDs), then uses that same dataset for all three scope archives. A missing freeze fails closure. Persisted JSON inputs replay the numerical results; no second XP award or cross-scope cap allocation occurs. Archives retain exact numerator/denominator plus displayed scores, counts, rank and approved configuration hash.

Later evidence/membership decisions do not silently alter a closed result. correct_archive appends a versioned ranking correction, retains the original archive and notifies affected original/corrected members through the existing private inbox. Repeated identical corrections do not create duplicate notifications. Current-keyed private evidence and admin querysets stay university-scoped; own export includes only the caller's activity, membership and eligibility history.

## Acceptance limits

Flags and all real rule publications/bindings remain off/unperformed. PostgreSQL freeze/concurrency, query plans, load/resources and restored-copy eligibility bootstrap/migration/rollback are unverified. SQLite is functional evidence only. Actual university timezone/operator/division configuration, identity/assessment/originality review evidence, privacy/retention, legacy material isolation and both-client acceptance remain required. No production/shared migration, deployment, origin push or database backfill was run.
