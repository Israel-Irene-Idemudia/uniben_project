# Progress tracker

## 8 November recovered earning checkpoint

HEAD remained `363d2d3`; the earlier Git commit did not execute because the
sandbox denied index writes. All source and unrelated files were preserved;
fresh local source snapshot: `.recovery/2026-11-08/source-dfbf5efe.zip`.
The prior staff run's one failure compared unrendered datetime response objects;
the test now compares actual JSON. No successful staff run is inferred from it.

Fresh earning/shop check: **15 passed**, zero skips/failures, system/migration
consistency passed (`earning-checkpoint-20261108.log`). Quest row locking now
targets only its own table, avoiding a nullable outer-join lock on PostgreSQL.
The extracted local PostgreSQL runtime contained 396 archive mismatches,
including NUL-filled timezone files. Damaged files were preserved, archive
members CRC-validated and repaired; a fresh isolated TLS loopback synthetic
cluster was created. PostgreSQL tests and staff/report verification follow.
No production/shared migration, flag activation, push, deploy or frontend edit.

## 6 November earning adapter verification

Recovered the interrupted quest, level and official tournament Coin adapters on
`skholar-world-dev` at `363d2d3`. Fresh isolated SQLite validation of
`rewards.test_earning rewards.test_economy`: **15 passed**, zero skips/failures;
system and migration consistency passed. Quest daily caps, level uniqueness,
atomic XP rollback, tied 1/1/3 placements and pending compensating deductions
after spending are covered. Additive rewards `0005` is prepared only.

The first PostgreSQL attempt failed at read-only preflight (server rejected UTC);
no PostgreSQL test acceptance is claimed yet. Investigation and staff API/report
work continue in the next checkpoint. Earlier incomplete log is not test evidence.
No frontend edit, shared/production migration, economy activation, push or deploy.

## 6 November restart recovery — earning adapters in progress

Actual branch/HEAD: `skholar-world-dev`, `363d2d393f0c179cf407a6e8e6f8dfceb38d4c30`.
Recovered six tracked edits plus untracked `rewards/earning.py`,
`rewards/level_signals.py`, and migration `0005_earning_milestones.py`.
These quest/level/tournament adapters were interrupted before verification;
they are not completed checkpoints. Preserved their source in ignored local
snapshot `.recovery/2026-11-06/source-3ed6470674.zip` before continuing.
The PostgreSQL archive was incomplete after restart; download resumed rather
than executing it. Earning tests: `economy-earning-20261106.log` (pending).
No reset, clean, push, production database connection/migration, frontend edit,
or activation. Continue this increment before repeating completed foundation work.

## Objective-practice Coin checkpoint (5 November 2026)

The interrupted checkpoint was recovered with staged changes intact. Corrected
Windows text-mode CRLF expansion in the local staging helper; preserved the
pre-resume index patch. Saved verified local commits `83a7522` (human theory),
`fe999b1` (Coin foundation), `127f41b` (private paired contribution approvals).
Supplied-pack originals remain untouched; canonical Markdown copies preserve
hard breaks without trailing whitespace. No push or deployment occurred.

Verified increment: `rewards/practice_coins.py` verifies submitted
objective practice evidence before issuing independent Coin rewards, with a
frozen result receipt and rule-effective-date guard. University validation now
prevents ordinary timezone edits after Coin award history. Defaults are 2 Coins
for the first three daily completions, independently of the existing six-session
XP cap. The adapter uses current verified eligibility and immutable issued
evidence; incomplete, foreign, competitive and pre-policy sources are refused.
Disabled flags/rules preserve XP and ordinary replay cannot backfill prior
submissions. A Coin-write failure rolls back the submission, XP and mirror.

Focused validation: **66 run, 65 passed, one PostgreSQL skip**. Final practice/
competitive/tournament/D-18 integration: **65 run, 60 passed, five PostgreSQL
skips**, zero failures/errors, 53.204 seconds. These runs overlap; do not add
their totals. The first integration run's invalid competitive fixture omitted
a required deadline; it was corrected before the passing final run. System and
migration consistency checks passed; no new schema migration. Local evidence:
`practice-coins-focused-20261105.log`, `practice-coins-integration-final-20261105.log`.
The earlier 941-test baseline remains recorded below; it was not rerun wholesale
for this increment. Runtime feature flags remain default off.

Remaining: theory-practice/quest/level/final-tournament Coin adapters, legacy
fingerprint/balance reconciliation, complete staff/fraud workflows and existing
PostgreSQL/staging/client/asset acceptance gates. No frontend edit, remote push,
deployment, persistent migration, historical conversion or production activation.

## Crash recovery and disabled economy foundation (5 November 2026)

Recovered branch `skholar-world-dev` at `ec0d76a8079bfac8d03a72ef94a12b3c2d43a617`.
The practice, verified welcome/daily, frozen D-18 and official objective tournament
milestones are committed; interrupted human-theory changes were still dirty.
The all-NUL theory test file was preserved and its tests reconstructed. A UUID
audit serialization defect was corrected. Private theory practice now has tested
rubric, submission, human-grade verification and appeal paths; official theory
tournament integration remains incomplete. No earlier phase was restarted and
no acceptance checkbox or reviewer signature is added.

The owner approved **freezing legacy spendable balances pending reconciliation**,
with no automatic Coin conversion. Default-off Coin rules/ledger, atomic cosmetic
purchases/equipment and private contribution approval were added in the existing
rewards/materials/XP domains. Approval pairs 25 XP with the reviewed Coin rule
(v1 default 10), at most twice per university-local approval week. Scanner/private
storage absence, unreconciled legacy materials and unauthorized reviews fail
closed. Contributions do not publish into public materials or shared RAG.

Validation: full disposable regression **941 run, 925 passed, 16 PostgreSQL/vector
skips**, zero failures/errors, 1077.383 seconds. An additional configured synthetic
scanner/private-memory-storage upload and duplicate test passed (one test,
4.286 seconds). System/migration consistency and diff whitespace checks passed.
The intermediate 777-test run failed only on API catalogue omissions, which the
final run supersedes. Logs remain local/ignored; no real scanner/provider,
PostgreSQL concurrency or production migration evidence is claimed.

See [recovery audit and requirement matrix](../../release2/updates/2026-11-05/09_RECOVERY_AUDIT.md)
and [implemented contracts/remaining work](../../design/economy-v1.md).
Next: restored-copy legacy fingerprints/balance reconciliation, verified Coin
source adapters, staff tooling and PostgreSQL validation. Flags remain default
off; prior release/external gates remain. No frontend modification, remote push,
deployment, secret change or shared/persistent migration occurred. Cached backup
refs matched the recovery base; live backup currency was not reverified today.

## Emergency remote backup status (2 November 2026)

Recovered integration commit: efa7447c9886bdf71afdc81308209b20f2852bb8; 41 commits ahead of recorded origin/skholar-world-dev before this status commit. Existing untracked artifacts remain untouched. Six offline tooling tests passed during recovery; no heavy suite or further feature development ran.

Created private https://github.com/Israel-Irene-Idemudia/skholar-world-emergency-backup with GitHub Actions disabled; verified no hooks, workflows, deployments or branches before upload. Added emergency-backup remote; origin unchanged. GitHub CLI is unavailable; existing Git Credential Manager authentication successfully created/configured the private repository via GitHub API. No source push has occurred: a non-placeholder localhost PostgreSQL password exists in older executable uniben_portal/settings.py defaults. Owner confirmed it may still be used and will rotate it. Await confirmation of rotation everywhere reused before uploading full history. Do not print credentials or rewrite/delete history. Remote backup is NOT yet confirmed and development remains paused until off-device backup verification.

Origin push is still blocked by unavailable live Render branch/database-binding evidence and denied AWS us-east-1 trigger-list permissions. The new emergency repository has no configured deployment integration; Actions are disabled. Do not deploy, merge or run production/shared migrations.

Not covered by Git: .env (secret), db.sqlite3 (potential student/private data), media uploads, original untracked material PDFs, local .claude settings, phase2_data_check.py and diagnostic artifacts. Preserve locally; these require an explicitly approved encrypted destination and secret/privacy review before transfer. Do not add secrets or private databases to Git. Local Git bundles are supplementary and are not off-device protection.

Next immediate action: after owner confirms credential rotation, recheck private backup settings, push skholar-world-dev to emergency-backup, and compare git ls-remote HEAD with git rev-parse HEAD exactly. Only then resume the integration handoff. No successful backup may be claimed merely because a repository exists.


## Emergency recovery checkpoint (2 November 2026)

Recovered integration follow-up after 78f8dbf: scoped CORS headers, own classroom membership state, owned course progress proof IDs, focused tests, deployment discovery, isolated PostgreSQL guard tooling and frontend API inventory. No feature flags activated or schema changed. Prior focused runs: 11 / 11 / 5 passed (overlapping); six offline tooling tests passed again during recovery. Full suite not rerun; prior baseline 793 passed / 11 skipped.

Remote backup takes priority over further development. Origin remains unsafe pending live Render branch/database bindings and AWS trigger read permissions. A separate private emergency GitHub backup is authorized; success must be verified against exact remote HEAD. Local bundles alone are insufficient. Historical .env entries require credential review before uploading full history. Original untracked artifacts remain preserved. Consult git log/status for the current recovery commit and actual remote result; do not infer successful backup from this note.

Next: verify off-device backup, then complete integration acceptance handoff using phase11-readiness.md and frontend-integration.md. No production/shared migrations, deployment or merge authorized.


## Phase 7 authorised implementation and recovery (1 Nov 2026)

7.2: four focused abuse scripts passed, covering farming caps, replay, premature keys, IDOR, forged XP/score and server-owned reward prices. Sanitised rejection logging adds status/method/view/request ID without payloads. The pre-restart 19 error-envelope tests passed; only the affected abuse tests were rerun after two assertion corrections. Existing zero-XP receipts and price-ignore compatibility are unchanged. No database model/migration changes.

The owner authorised autonomous Phase 7 preparation/local checkpoints, superseding the prior review stop. 7.1: 53 shipped method/path probes plus a completeness guard passed (54 tests). Existing domain-success suites are reused; catalogue/client gaps are recorded in docs/design/phase7-validation.md. No push was attempted because external deployment settings remain unverified; live development remote HEAD is 85f81b2. The workstation restart lost no source work.

Tick a task only when its commit exists on `skholar-world-dev`, tests pass, and the diff is reviewed.
Sign-off lines are for Israel (owner) and Javin (reviewer).

## Current checkpoint (31 Oct 2026)

Six reviewed commits are pushed to origin/skholar-world-dev: 2ea75bd (docs), cc605d9 (XP/rewards), ea73103 (university), b9a8a7c (seasons), 7027854 (personal boards), 85f81b2 (quarantine). Main and unrelated files are unchanged. Owner authorized the development-branch push with the unverified hosting risk recorded; no manual deployment or production migration occurred. Historical inspection notes below refer to the pre-checkpoint state.

## Preservation review (31 Oct 2026)

Phase 3, the minimum university foundation, and Phases 4.1-4.5 have implementation and tests in the working tree, not committed at this inspection. Existing ticks below are historical implementation markers, not proof of the commit/review rule above. No new completion ticks are added. Collective boards remain blocked on D-18; snapshots remain task 4.6. See [preservation review](../../PRESERVATION_REVIEW.md) for validation and remaining gates.

## Release 1
- [x] **Phase 0** Safety and baseline (0.1 to 0.6) | Israel [accepted] Javin [accepted]
- [x] **Phase 1** Platform foundation (1.1 to 1.9) | Israel [accepted] Javin [ ]
      Health routes were missing from the pushed commit; fixed in Phase 2.
- [ ] **Phase 2** Identity, accounts and registry | Israel [done in code, 29 Oct] Javin [ ]
      - [ ] 2.1 Registry data check on PRODUCTION (read only): NOT YET RUN. Local DB was empty. Blocks deploy of 2.3.
      - [x] F9 password-reset hardening (extra task, found in review)
      - [x] 2.2 registry code/is_active, no-delete admin, public v1 faculties and departments
      - [x] 2.3 StudentDepartmentHistory + backfill + sync signal
      - [x] 2.4 v1 /me and /me/progress
      - [x] 2.5 department change (once per semester, admin approval)
      - [x] 2.6 world hand-off token
      - [x] 2.7 session revocation on password change and admin action
      - [x] 2.8 login lockout and auth log
      - [x] 2.9 account states, anonymising deletion, data export
- [ ] **Phase 3** XP ledger and rewards (3.1 to 3.10) | Israel [ ] Javin [ ]
      - [x] /me and /me/progress read XP, level and balance from the ledger (30 Oct)
- [ ] **Phase 4** Seasons, leaderboards, quests, events (4.1 to 4.9) | Israel [ ] Javin [ ]
      - [x] D-16 minimum: core.University, Faculty.university, UNIBEN seed, /api/v1/universities (core 0006, 0007)
      - [x] 4.1 Seasons: model, audited admin lifecycle, GET /api/v1/seasons/current (seasons 0001)
      - [ ] 4.2 Contribution rules: preserved in 7027854; mechanism reviewed for checkpoint. ContributionRuleSet/Item, audited admin, activation permission, GET /api/v1/scoring-rules (leaderboards 0001). No rule values seeded (D-18 open).
      - [ ] 4.3 Personal boards: preserved in 7027854 (31 Oct). leaderboards/boards.py, GET /api/v1/leaderboards/{scope}/{period}, explain_leaderboard command. No migration. Collective boards wait on D-18. Open D-19 items resolved (opening balances excluded; 1, 1, 3 ranking). PostgreSQL plans deferred to staging (D-21, mandatory pre-production).
      - [ ] 4.4 Board endpoint (BE-05.3): preserved in 7027854 (31 Oct). Additive `top` list (default 10, 0..100, independent of offset) on GET /api/v1/leaderboards/{scope}/{period}; top, page, me and neighbours from one board query (D-20). `--top` on explain_leaderboard. No migration, no index. Tests: leaderboards/tests/test_board_endpoint.py (rank-47 acceptance, paging, one-query check, isolation) + top cases in test_boards.py. Javin to review the contract.
      - [ ] 4.5 Exclusions (BE-05.5): preserved in 85f81b2 (31 Oct). Minimum quarantine record per D-22: `xp.XPQuarantine` (xp 0004, one additive CreateModel, not applied anywhere shared), `xp.quarantine.quarantine_award` (permission `xp.quarantine_xp_award`, mandatory reason, AuditLog `xp.quarantine`, idempotent, award rows only), admin add + read-only view, no API endpoint. Boards skip quarantined awards per ledger row (one NOT EXISTS in the existing single board query); suspended/deleted exclusion unchanged. Ledger, balance and level unchanged. Tests: leaderboards/tests/test_quarantine_exclusion.py, xp/tests/test_quarantine.py. Review workflow, clearing, detectors and appeals stay in 5.8 / 6.7.
      - [x] 4.6 Snapshot implementation preserved in local checkpoint 87227ca: immutable LeaderboardSnapshot/Entry and SeasonClosedEvent; atomic season closure; archived endpoint/admin; additive leaderboards 0002 (test databases only). Core rollover, paging, ownership and rollback tests implemented; PostgreSQL concurrency validation remains pending. Open legacy-backfill, correction, successor-selection and notification-audience decisions recorded in docs/design/leaderboard-snapshots.md.
      - [x] 4.7 Personal quest core: authored/published/retired data, owned record validators (Past Questions and verified event attendance), protected proof links, atomic capped/idempotent XP claims, personalised API and read-only progress/admin preview. 33 focused quest/wiring tests: 32 passed, 1 PostgreSQL-only skipped. Supporting EventSchedule/Registration models are prerequisites for the event validator; registration/attendance interfaces follow in 4.8. Repeat/group/badge and later validator policies remain deferred, not invented.
      - [x] 4.8 Configured event windows, locked capacity, verified staff attendance, event quest rewards and combined activities API. 44 focused tests passed, 2 PostgreSQL skips; 26 authoring/timezone checks passed. Local checkpoint only.
      - [x] 4.9 Lifetime university and department personal ranks, explicit rank_period and authored activity suggestions. Owner clarified department_rank is the student's position within the department. 26 profile/rank checks passed; final integration: 506 tests, 501 passed, 5 PostgreSQL-only skipped. Local checkpoint; no collective scoring inferred.
- [ ] **Phase 5** Past Questions (5.1 to 5.10) | Israel [ ] Javin [ ]
- [ ] **Phase 6** Feed, notifications, moderation, analytics hooks (6.1 to 6.9) | Israel [ ] Javin [ ]
- [ ] **Phase 7** Release 1 gate (7.1 to 7.10) | Israel [ ] Javin [ ] (both initial Appendix C)

## Release 2 (built behind flags, kept off)
- [ ] **Phase 8** Badges, friends, communities | Israel [ ] Javin [ ]
- [ ] **Phase 9** Classrooms | Israel [ ] Javin [ ]
- [ ] **Phase 10** Courses, RAG and audio | Israel [ ] Javin [ ]
- [ ] **Phase 11** Release 2 gate | Israel [ ] Javin [ ]

## Release 3 (built behind flags, kept off)
- [ ] **Phase 12** Business discovery and live location | Israel [ ] Javin [ ]
- [ ] **Phase 13** Release 3 gate (includes BE-16.6 privacy sign-off) | Israel [ ] Javin [ ]

## Notes and blockers
27 Oct 2026: Phase 0 done on skholar-world-dev (5 commits). Open: MEDIA_ROOT fix not deployed, live admin password reset, F3 and F4 pending Javin.
28 Oct 2026: Phase 1 complete in code (common app: v1 base, error shape, pagination, idempotency, throttling, flags, settings, audit, health). 4 additive migrations.
29 Oct 2026: Phase 2 complete in code (accounts 0010 to 0015, core 0005, all additive; 0012 is a data backfill). 231 tests OK, 2 skipped. 10 local commits, not reviewed by Javin, not deployed.
  Before deploy: run 2.1 on AWS; Javin reviews; deploy Phase 2 as one batch. Flutter-facing changes Javin must check: 429 on login and password reset, reset code now lasts 15 minutes, password change signs out other devices, account deletion now anonymises, new /api/v1 routes.
31 Oct 2026 preservation validation: 439 tests run, 437 passed, 2 skipped, no failures/errors; system check passed; migration consistency reported no changes. Isolated SQLite, temporary upload storage, dummy service configuration, fast test password hasher plus configured hashers; no .env loader. Details and interim harness corrections: docs/PRESERVATION_REVIEW.md. No staging, commit, push or deployment performed.

31 Oct 2026 Phase 4.6 validation: 15 new snapshot tests passed; the new PostgreSQL concurrent-close test is skipped on SQLite. Full compatibility run: 455 tests, 451 passed, 1 known materials-ordering failure, 3 PostgreSQL-only skips, no errors. After the final single-query archive paging change, the affected leaderboard suite passed: 119 tests, 118 passed, 1 PostgreSQL skip. System checks passed and migration consistency reported no changes. All validation used isolated in-memory SQLite, dummy service configuration, temporary upload storage and no .env loader. The feature and its additive migration remain local and uncommitted; no persistent/shared/production database was migrated.

Phase 4.6 local checkpoint authorized by owner. New pushes are withheld: remote still ends at 85f81b2, and production auto-deploy behavior remains unverified. Phase 4.7 follows as a separate milestone.


## Current Phase 4 checkpoints and boundary

87227ca preserves 4.6 snapshots; 31469b3 preserves 4.7 quests; e5fa31a preserves 4.8 events. Phase 4.9 is checkpointed after the final 506-test integration run (501 passed, 5 PostgreSQL skips, no failures/errors). System and migration consistency checks passed. The known materials-ordering test passed in this run and remains unfixed/flaky. Validation used in-memory SQLite, dummy credentials and temporary uploads, with no .env loader. No persistent/shared/production database was migrated.

The development remote remains 85f81b2. New checkpoints are local because hosting auto-deploy triggers remain unverified. D-18 collective weights/caps still block collective boards and full Phase 4 sign-off. Repeat/group/correction policies remain deferred. Phase 5 backend readiness mapping is in docs/design/phase5-readiness.md; no Phase 5 implementation or destructive migration was started.
# D-18 infrastructure update (31 Oct 2026)

Owner approved the four contribution categories. Numeric values and initial policy proposals remain unapproved. Implemented exact-configuration approval evidence, guarded activation, immutable future-season university bindings, non-final staff previews, isolated public collective endpoints and atomic collective archives. No actual rule set is activated or published; public boards remain pending without approvals. Cross-unit cap allocation and lifetime rule-version aggregation remain explicit blockers for those cases. See docs/design/collective-scoring.md. Earlier statements that D-18 blocks all infrastructure are historical; it blocks publication and full Phase 4 sign-off.

D-18/bank focused regression: 174 tests run, 173 passed, one PostgreSQL-only skipped. System checks and migration consistency passed. Validation used in-memory SQLite and temporary uploads, without loading .env or migrating persistent databases. Exact synthetic scoring fixtures are test-only.
# Phase 5.2 bank checkpoint (31 Oct 2026)

Implemented additive question metadata/rights fields, audited per-question admin edits and transactional, replay-safe objective CSV imports. Imports remain unlinked and unreviewed; legacy banks and attempts are preserved. Taking serializers hide answer keys and new review hints. No production import or migration ran. See docs/design/phase5-readiness.md. Phase 5.3 session models/services are next; legacy migration counts and Flutter confirmation remain outstanding. D-7 theory stays off. Combined bank/collective regression passed (174 run, 173 passed, one PostgreSQL skip).

Bank-only regression: all 11 tests passed; system and migration consistency checks passed. Both new migrations were applied only to disposable in-memory test databases.

## Phase 5.3 sessions (31 Oct 2026)

Historical milestone notes follow; current Phase 6 boundary status is recorded at the end of this document.

- [x] Implemented BE-08.2 session configuration, server-issued per-student selection/order, private immutable-in-use question snapshots, resumable owned reads, cursor history and locked/idempotent answer saves. Additive cbt 0004 creates PastQuestionsSession and Answer without converting legacy history. Theory remains off and competitive starts wait for 5.5. API/eligibility boundaries are in docs/design/past-questions-sessions.md; client review remains outstanding.

Focused validation: 37 tests run, 36 passed, one PostgreSQL concurrent-start test skipped on SQLite. System and migration consistency checks passed. Only disposable in-memory databases were migrated; no .env loader or persistent/shared database was used. Checkpoint remains local pending hosting verification.

## Phase 5.4 practice and approved completion XP (31 Oct 2026)

- [x] Explicit per-answer practice feedback, finalised frozen scores/counts and full review with issued explanations. Autosave/resume hide keys; final answers cannot be changed. Approved Phase 5.3 eligibility is now implemented: every issued question answered and successfully submitted; no minimum score, including zero-score completions. Incomplete/abandoned and expired-unanswered attempts earn no XP while retaining results/review. Existing practice XP rule, caps and amounts are unchanged. Locked submission plus a stable per-session ledger key awards at most once. No new business reward values were seeded.

Additive cbt 0005 stores the frozen result. Focused integration across sessions/bank, XP, quests and v1: 134 run, 132 passed, two PostgreSQL-only skips. After the final deadline timestamp and cleared-answer/inactive-account edge cases, the affected bank/session/practice/v1 suite passed: 52 run, 51 passed, one PostgreSQL-only skip. System and migration consistency checks passed. Concurrency creation and submission tests are written but require PostgreSQL validation. All migrations ran only in disposable in-memory databases; no .env loader, persistent/shared database migration, deployment or push. Next milestone is 5.5 competitive mode; theory and tournament policies remain separate.

## Phase 5.5 competitive mode (31 Oct 2026)

- [x] BE-08.4: explicit timed competitive configuration reuses university-scoped published/cleared objective questions and private issued snapshots. Strict server answer/submission window, audited expired state, locked official objective score/result, safe duplicate/fresh-key replay, no premature key release and existing competitive throttle. Practice scoring is shared without changing its reward policy. Competitive XP remains eligibility_pending with no ledger writes; no duration/attempt/reward/multiplier defaults were invented. See docs/design/past-questions-competitive.md.

Additive cbt 0006 updates status choices and requires competitive deadlines. Integration across bank/sessions/practice/competitive, XP, quests and v1: 156 run, 152 passed, four PostgreSQL-only skips (practice start/submission, competitive finalisations, answer/submission race and quest concurrency). Initial run found only an obsolete test expecting disabled competitive submission; the updated contract now passes. System and migration consistency checks passed. Only in-memory test databases were migrated; no persistent/shared database, production deployment or push. PostgreSQL concurrency and frontend review remain release gates. D-7 still blocks an enabled theory marking workflow.

## Phase 5.6 disabled theory foundation (31 Oct 2026)

- [x] Required MarkingTask data model reserved with protected theory-answer source, pending-only database state and read-only admin. Additive cbt 0007 creates no tasks or workflow.
- [ ] Enabled theory marking workflow remains blocked by D-7. No marker assignment, AI provider, reviewed score or publication policy has been invented. Both theory/mixed starts stay off; the shared objective scorer rejects theory records and rolls back results and practice XP. See docs/design/past-questions-marking.md.

Focused bank/session/practice/competitive/theory-boundary and v1 checks: 76 run, 73 passed, three PostgreSQL-only concurrency skips. System and migration consistency passed. Only disposable in-memory databases were migrated. Competitive XP eligibility, D-7 theory workflow and published tournament/attempt/anomaly rules remain separate decisions; no production data, deployment or push was involved. Local checkpoint only.

## Phase 5.7-5.9 boundary (1 Nov 2026)

- [ ] 5.7 published tournaments: blocked by missing attempt-count/attempt-selection and tie-break/standings policies. No fabricated tournament or reward defaults.
- [ ] 5.8 automated anti-cheating: existing private selection, clock enforcement and manual quarantine retained; attempt and anomaly rules remain unapproved. No guessed detector thresholds.
- [x] 5.9 implemented owned cursor-paginated per-topic counts/marks and first/latest observations from frozen submitted sessions; explicit mode/course/topic filters. No invented weakness thresholds or raw-answer exposure. New authored practice-by-course quest validator accepts explicit UUID proof links, requires all issued answers and a matching frozen result/threshold, excludes competitive sessions and preserves legacy exam/token semantics. Additive quests 0003 extends protected proof links/constraint without converting existing history. Existing XP amounts/caps are unchanged.

Focused integration: 127 run, 122 passed, five PostgreSQL-only skips (practice creation/submission, two competitive races, legacy quest claims and new practice finalisation/quest lock ordering). System/migration consistency passed; validation used only disposable in-memory databases and no .env loader. No persistent/shared migration or push. Relevant contracts/blockers are in DECISIONS.md and docs/design/past-questions-performance.md.

## Phase 5.10 preparation and review boundary (1 Nov 2026)

- [x] Read-only past_questions_inventory management command: separate legacy/current entity counts and streaming hashes, no source-row exports or repairs, explicit missing schema and duplicate-link reporting. Four inventory tests passed, including query-level write exclusion and private-value non-disclosure.
- [x] Written restored-copy migration/preservation plan and Phase 6 handoff prepared in docs/design/past-questions-migration.md and docs/design/phase6-handoff.md.
- [ ] Actual source counts, restored-copy before/after rehearsal, legacy adapter/Flutter contract confirmation, PostgreSQL evidence and Israel/Javin DATA-18 sign-off remain pending. No old bank/history conversion is claimed or performed.

**Phase 5 boundary full suite:** 609 tests run, 600 passed, nine PostgreSQL-only tests skipped, no failures/errors. System checks and migration consistency passed. Tests used disposable in-memory SQLite, temporary upload storage, dummy service settings and no .env loader; no persistent/shared/production database was inspected/migrated. The known unrelated materials-ordering test passed this run and was not changed.

Local Phase 5.9 checkpoint: e91fb78. Migration preparation/handoff follows as a separate local checkpoint. Phase 5 is not fully accepted: D-7 enabled marking, 5.7 published tournaments, 5.8 detector/attempt policies, competitive reward eligibility and DATA-18 migration gates remain unresolved. All independent work completed for this boundary; Phase 6 code was not started. No push/deploy, history rewrite, work discard or external notification occurred; hosting/staging remains unverified.

## Phase 6 authorised implementation (1 Nov 2026)

Owner authorised independent Phase 6 work. Initial independent Git bundle verified at %TEMP%/skholar-backups/checkpoint-20261101-154710.bundle. Phase 6.1 verified news authoring/expiry/audience/read APIs implemented; legacy response fields retained, edits invalidate verification and delete requests retire content. Additive news 0002, no automatic verification. Admin Lagos widget mismatch found and corrected using existing split fields. Fifteen focused news/v1 tests passed; system and migration consistency passed. Isolated in-memory tests only; no deployment/push/shared migration.

Phase 6.2 feed snapshots, authored cap/order/duration/deep links, current-audience revalidation and explicit idempotent interactions implemented (news 0003). Ten news/feed checks passed; system/migration consistency passed. Numeric settings remain unseeded; assembly is a worker-facing service, and the user read path never waits on a job. No implicit read-on-exposure/skip. Local checkpoint and verified independent bundle only.

Phase 6.3 personal recommendation sources implemented without weak-topic thresholds or invented course mappings. Twelve news/feed/recommendation tests passed; migration/system checks passed. Source ownership and completion are rechecked at read time. Local checkpoint/backup only.

Phase 6.4 authoritative owned inbox, stable explicit reads, category/quiet/cap preferences and protected device registration implemented (notifications 0002). Twenty-five notification/news/v1 checks passed; system/migration consistency passed. Existing rows are source=legacy and never newly auto-pushed; token/private event keys are excluded from student response payloads. Numeric limits remain unseeded. No external push or production operation executed.

Phase 6.8 job dependency implemented before 6.5 delivery: common 0005, database leases/fencing, explicit authored retry policy and bounded management runner, feed scheduling and board-computation adapter. Focused queue/feed validation: 17 run, 16 passed, one PostgreSQL-only parallel-claim skip; system and migration consistency passed. No broker, external scheduler, production settings or live job command was enabled.

Phase 6.5 inbox-first delivery and trusted trigger fan-out implemented, backed by 6.8 jobs. Notification provider UUID retry key (notifications 0003), bounded timeout and delivery records preserve inbox on failure; preferences/caps/security exemption apply before contact. Integration: 25 run, 24 passed, one PostgreSQL job-claim skip; positive quest/event trigger tests also passed. All provider calls mocked, no external sends. Season-close recipient audience remains deferred; no lead/cap/retry values seeded.

Phase 6.6 supported-surface report intake, permission/reason-guarded moderation, immutable actions, source-preserving hide, account suspension and owned appeal/outcome records implemented (news 0004). Integration: 84 run, 81 passed, three PostgreSQL skips; six final moderation/appeal/legacy-event hide tests passed. Feature-specific suspension/reinstatement policy remains deferred, with no guessed access scopes. No live notices or production operations executed.

Phase 6.7 quarantine review queue and immutable clear/confirm decisions implemented (news 0005). Forty-four review/quarantine/exclusion/v1 tests passed; system/migration consistency passed. Legacy Phase 4 route assertion updated to permit only protected moderation routes; fixture earning timestamp made explicit. Clear restores live eligibility without mutating ledger/balance/level, confirm retains exclusion, audit failure rolls back the transition. Automated detectors and re-review policy stay deferred.

## Phase 6.9 and integration checkpoint (1 Nov 2026)

Server-owned deduplicated analytics, coordinate-safe legacy tracking, registry-derived private communities, scoped notices/quests and existing standings links are implemented (app_analytics 0003). No dashboard, student roster or collective publication policy was added. Owner-specific recommendation completion and current event titles are covered by regression tests. Focused analytics/community/feed integration passed before the boundary run.

Full isolated suite: **655 run, 645 passed, ten PostgreSQL-only skipped, zero failures/errors**. System and migration consistency checks passed. Only disposable in-memory databases and temporary uploads were used; provider calls were mocked. No shared database migration, deployment or push. All unblocked Phase 6 milestones are implemented; policy-dependent portions remain explicitly deferred.

## Phase 6 review boundary

Unblocked backend work through 6.9 is locally checkpointed; see docs/design/phase7-readiness.md for the milestone hashes, eight additive migrations, configuration requirements and deferred policy portions. Independent Git bundles were verified outside the workspace. Existing unrelated uploads/artifacts remain untracked. Hosting triggers remain unverified, so nothing was pushed or deployed. PostgreSQL-only checks and restored-copy migration sign-off remain outstanding. Stop here for review; Phase 7 release-gate work has not begun.

## Phase 7.3 staging preparation

The staging parity/controlled-refresh record is prepared in docs/operations/staging.md. Live service/branch filters, separate database/bucket, outbound isolation, topology and private copy evidence remain D-10 gates. No environment was provisioned, copied or migrated.

## feat(operations): add read-only restored-copy preservation inventory

7.4 preparation: fixed manifests, private streaming fingerprints and offline comparison implemented; XP reconciliation accepts an explicit database alias. Nine focused inventory/reconciliation checks passed; system/migration checks passed. Actual restored-copy migration and sign-off remain blocked by D-10; no shared database was inspected or migrated.

## docs(operations): prepare database and upload restore demonstration

7.5 preparation: private backup records, schedule/RPO/RTO decision fields, mandatory pre-release backup and empty-copy restore procedure are documented. No backup cadence was invented, no database was restored and no automation was enabled. Human staging demonstration remains required.

## docs(operations): define rollback rehearsal that preserves student writes

7.6 preparation: compatible-image rollback, write preservation and isolated recovery rehearsal documented, accounting for startup auto-migrations. No schema reversal or data deletion is authorised. Actual staging demonstration and sign-off remain pending.

## feat(operations): prepare bounded monitoring and sanitised failure alerts

7.7 preparation: standalone HTTPS health/readiness monitor, explicit opt-in alert adapter and operational wiring checklist implemented. Fifteen monitor/security/health checks passed, including mocked failure/receiver paths. No live requests, scheduler or external messages were sent. Provider selection, error-log integration and actual team-channel staging evidence remain pending.

## test(performance): prepare explicit cohort Past Questions load journey

7.8 preparation: k6 objective-session journey and ordinary-read p95 gate authored with explicit cohort, pacing, bank and synthetic-account inputs. Six Node configuration tests and script syntax check passed. k6/live load not run; D-6 cohort, staging, PostgreSQL plans and both-client evidence remain release gates.

## feat(security): prepare value-free release checks and privacy review

7.9 preparation: settings checks, tracked-source detector and human security/privacy checklist implemented. Two security checks passed within the 15-test monitor/health run; pip check passed. Advisory batch lookup failed after sandbox and authorised retry (URLError/RemoteDisconnected), so vulnerability remediation remains unresolved; upstream Django security-patch evidence was verified. No dependencies, secrets, production settings or disabled features were changed.

## docs(operations): prepare release runbooks and variable cost worksheet

7.10 preparation: deploy/rollback, season close, backup restore, job/notification triage, moderation and incident runbooks plus per-feature cost formula inputs documented. Actual provider prices, measurements, budgets, contacts and schedule decisions remain pending; no invented estimates or external communications.

## fix(materials): make owned newest-first ordering deterministic

Phase 7 integration found the acknowledged legacy materials ordering failure when timestamps tied. Added a stable descending ID tie-breaker and forced equal timestamps in the existing ownership/ordering regression. All three MaterialAPITests passed; no schema or response-shape changes. Final full regression rerun is in progress because this confirmed application fix changes the integration state.

## Phase 7 engineering review boundary (2 Nov 2026)

Final full isolated suite: **726 run, 716 passed, ten PostgreSQL-only skipped, zero failures/errors**. System and migration consistency checks passed; no new migrations. Six Node configuration tests, k6 syntax check and pip check also passed. The acknowledged equal-timestamp materials regression was fixed and validated; no unrelated feature was rebuilt. All preparation through 7.10 is locally checkpointed with remaining acceptance evidence explicitly pending. See docs/design/phase8-readiness.md for all new commit hashes and the next-phase handoff. Verified independent bundles include durable private copies outside Temp. No push, deployment or shared/production migration occurred. Stop at this boundary; no Phase 8 feature or Release 2 flag was enabled.
# Release 2 recovery and decision checkpoint (2 November 2026)

## Subsequent owner authorization: autonomous Phases 8–11

Final local Phase 11 checkpoint after code commit 99ad4a5: **804 tests run, 793 passed, 11 PostgreSQL/vector-specific skips, zero failures/errors**; system/migration consistency passed. Focused new abuse/course/gateway: 22 passed. Four Node R2 load-config tests and script syntax passed; live k6 not run. Added gated legacy Lumora shared-gateway/RAG compatibility and privacy fixes, concrete optional local-only embedding adapter, guarded pgvector SQL path, readiness facts and rollout/recovery preparation. See ../../design/phase11-readiness.md and ../../design/release2-handoff.md for exact remaining work. No production readiness, live AI resource/quality, actual cost/load/restore/deployment checks or client/human acceptance is claimed. Stop at final local approval/acceptance boundary; all default-off flags and push/deployment/shared-migration restrictions remain in force.

Phase 10 gateway committed c0a5bca with verified independent backup. Course milestone now implements versioned rights-approved sources/sections, tenant/current-source retrieval, human-review citations, bounded audio jobs/cache/range streaming, owned checkpoints and once-per-logical-section XP, protected course-quest proofs, consent-based room course aggregates and explicit unknown cost reporting/alerts. All flags remain default off; providers/resources are not activated. Full integration: 793 run, 783 passed, 10 PostgreSQL-only skipped; later source-rebuild fix passed all 9 course tests, and all 7 gateway tests passed. See ../../design/release2-handoff.md for recovered state and pending external gates. Continue into Phase 11 validation/preparation; no production approval is implied.

Post-restart recovery verified latest commit fd6a1a8 and its independent bundle; no Git lock or surviving test process. Preserved unfinished Phase 10 gateway/design work and existing untracked files. Shared gateway milestone: environment registry/free-tier attestation, model fallback/provider cooldown, quotas/usage, authorized applications, owned response replay and gated chat/Whisper-WAV APIs. Six focused mocked tests passed plus system/migration consistency; aiassistant 0003 is additive/local only. Next: course/source rights, retrieval/review/audio/progress and room course-sharing. Current resumable detail: ../../design/release2-handoff.md. No push/deployment/shared migration or external verification claimed.

Phase 8 commit a4170d3 is backed up and verified independently; 86 integration tests passed. Phase 9 room/classwork milestone implements gated university-scoped hashed-code/invite rooms, block enforcement, owner actions, private practice bindings, explicit owner-review assignments, consent and room moderation. Nineteen focused tests passed; system/migration consistency passed. Additive classrooms 0001 is local only. Shared courses await Phase 10; group-quest policy and presence/client acceptance remain deferred. Current handoff: ../../design/release2-handoff.md. Continue to independent Phase 10 work; deployment blocker unchanged.

The owner authorized local implementation through Phase 11 without routine phase-boundary approval. No push/deploy/shared migrations; D-10 remains an external release gate. Recovery baseline b5a1df7 has a verified independent durable Git bundle. See ../../design/release2-handoff.md for current resumable state.

Phase 8 recognition/consent milestone: badges, immutable triggering awards, automatic ledger/season evaluation, owned catalogue/profile/inbox/feed integration; private social graph, visibility, block hooks and profile reporting. Additive xp 0005/accounts 0016, no shared migration or seeded business policy. Ten focused tests passed plus isolated system/migration consistency. Community activity reuses Phase 6 implementation. Room reporting/block enforcement and client/presence acceptance remain pending. Next unfinished task: Phase 9 rooms; do not claim final Phase 8 acceptance until integrations pass.

Owner direction: no separate public Release 1; Phase 7 is internal technical readiness and the next planned public release follows Phase 11. Phases 8–11 remain planned, UNIBEN first with multi-university support. See [current owner decisions](DECISIONS.md#release-2-v1-owner-decisions-2-november-2026) for approved AI direction, configurable XP/D-18/tournament defaults, D-7, moderation and season rules, plus required implementation and pending checks. Historical progress entries below remain evidence of their dates, not current policy blockers.

Recovery starts from 79ec9de on skholar-world-dev. No tracked source changes or working-tree Wazobia Ludo text were found; untracked artifacts remain preserved. Documentation only: no feature, migration, reward configuration or flag activated. Push remains conditional on live Render/AWS production trigger isolation; a separate origin/main branch alone is insufficient. No new runtime tests or infrastructure verification are claimed. Stop before Phase 8 pending owner review.


## Restored environment and resumed integration (4 November 2026)

Recovered baseline afa42fa verified against emergency-backup; new workspace/interpreter confirmed. Existing files preserved. Phase 11 remains latest engineering checkpoint; final acceptance incomplete. Topic discovery closes a documented Flutter integration gap using existing tenant/publication/rights policy. Current validation and remaining feature/acceptance work: ../../design/release2-handoff.md. No feature activation, production migration, deployment or push.


## Versioned practice rewards (4 November 2026)

Implemented reviewed immutable future policy versions, 10 XP/six daily rewarded sessions, source replay/cap guards and DST-aware local days, preserving legacy rules/history. Flag OFF, no policy seeded/shared migration. Focused 48 passed; integration 256 run/252 passed/four PostgreSQL skips. Next: approved verification/welcome/daily, D-18/tournaments and D-7. See ../../design/practice-rewards-v1.md and release2-handoff.md.


## Verified welcome and daily return (5 November 2026)

Implemented current-email proof and authorized university/manual affiliation, duplicate/hold safeguards, immutable policy schedules, new-student welcome, later local-day return and approved-plan-only existing-user backfill. Ledger/idempotency/history preserved; live/new-archive competition exclusions include recognized equivalents. Flags OFF; no shared migrations/backfill/live mail. Full regression 839 run/827 passed/12 PostgreSQL-vector skips; final hardening has focused follow-up evidence in release2-handoff.md. Practice checkpoint a0ee27b was securely backed up and exact remote HEAD verified. Next: D-18 activity scoring/frozen membership, tournaments and D-7.


## D-18 activity scoring and frozen membership (5 November 2026)

Reused exact rule approval/binding/archives with verified-activity points, university-local scoped weeks, frozen historical verification/membership, one per-student cap across three scopes, exact normalized scores, inactive-member denominators, five-member/contributor gates, explicit optional divisions, source proof hooks, quarantine and versioned corrections. Private shared scoring inputs reproduce archived totals; no XP duplication. Flag OFF, no production policy/configuration or shared migration. Full regression: 864 run/850 passed/14 PostgreSQL-vector skips, zero failures/errors; system/migration and pip checks passed. Welcome checkpoint 386daa9 securely backed up and exact remote HEAD verified. Next: official tournaments, then D-7. See ../../design/d18-activity-scoring.md and release2-handoff.md.


## Official objective tournaments and reward settlement (5 November 2026)

Implemented reviewed immutable official bank/settings, verified one-entry eligibility/reconnect, 20 objective unit marks/20-minute server timing, pre-start accommodations, anomaly/integrity reviews, versioned provisional/72-hour appeal/final results, tied placement XP, canonical settlement and audited compensating post-final revisions. Reused sessions/answers/ledger/quarantine/inbox. New audited quarantine re-review preserves original decisions. Flags OFF; no real payouts/shared migrations/activation. Full regression 897 run/881 passed/16 PostgreSQL-vector skips; later scoped-admin checks 23 run/21 passed/two skips. Inventory resolves 115 contracts. D-18 checkpoint 08016a5 securely backed up with exact remote HEAD. Next: D-7 complete human marking and appeals. See ../../design/official-tournaments-v1.md and release2-handoff.md.
