# Phase 4.7 - Data-driven personal quests

BE-07.1-07.3, DATA-06, D7. Quests are authored as database rows, scoped to an explicit university, with optional faculty/department and numeric academic-level bounds. Academic bounds use the established core.Level name format (100L/100 etc.); unrecognised/missing levels do not match bounded audiences. No quest, score threshold or reward amount is seeded.

A draft can be previewed, published or retired in audited admin. Published configuration is frozen; changes require a new draft. The validator registry supports owned, submitted/graded Past Questions sessions with an explicitly configured minimum_score, and staff-verified event attendance. Target ownership and completion timestamps are checked server-side. POI/course/classroom validators wait for their source systems and cannot be published yet.

Completion requires acceptance, takes the XP-compatible user lock, validates the source, writes completed/claimed transitions and one idempotent XP ledger award atomically. Completion and claimed timestamps preserve both states, with the normal API returning the final claimed state. Proof has a PROTECT FK to the source record. Reward amounts come from the frozen quest; existing quest_complete caps/diminishing rules still apply, including zero/partial capped awards. Invalid client attempts are audited without issuing XP. Disabling the XP rule rolls back completion.

GET /api/v1/quests/for-me returns cursor-paginated available quests and the student's own progress/history in their university. POST /quests/{id}/accept and /complete require authentication, IsNotSuspended and Idempotency-Key. Completion accepts exactly one source_id or, for the legacy Past Questions bridge, an owned source_token. Client XP, scores, completion and attendance flags are rejected. Same quest/source cannot pay twice even with a new HTTP idempotency key. Expiry is evaluated on reads without a job or GET-side writes.

EventSchedule and EventRegistration are additive prerequisites for verified event proofs. They reference the existing legacy Event without changing its fields or response shape. Phase 4.8 supplies the registration/capacity and staff-attendance interfaces.

## Explicitly unresolved policies

- Recurring completion/reset cadence is unspecified: repeatable quests cannot publish. Daily/weekly category labels do not silently define a recurrence rule; authors can create separate configured windows.
- Group completion, membership/proportions and reward distribution remain undefined. Group quests stay disabled by the existing quests.group flag (absent/default off) and cannot publish until those rules exist.
- Badge rewards depend on Phase 8; this release implements configured XP rewards only and does not manufacture badges.
- Cross-university/global quests are not enabled; authors must select a university. Any later cross-university audience requires the D-16 decision.
- No global rule forbidding one source from satisfying different quests was specified. The required uniqueness is per student/quest; existing action caps remain authoritative. Source-reuse policy across distinct quests is recorded for product review.
- An owned completion in the availability window can validate a quest even if acceptance occurred later in that window; no unapproved requirement to start after acceptance is imposed.

No new dependencies/infrastructure were added. Migrations are additive and exercised on isolated test databases only. Deployment risk remains unverified, so all new milestones are local checkpoints rather than pushes.

Validation: 33 quest/v1-wiring tests, 32 passed and 1 PostgreSQL-only concurrency test skipped. System and migration consistency checks passed. New migrations create the quest/progress and event-proof tables; the small follow-up quest migration allows an empty event-attendance rule object. No persistent/shared database migration was run.


## Phase 4.8 - Event participation

Event schedules require explicit registration/event windows and optional capacity. Registration is university-scoped, idempotent and protected by the event row lock. Active staff with events.record_event_attendance must verify an actual in-window timestamp with a reason; corrections are deferred. Retirement blocks new registration and preserves existing verified proof. Event rewards reuse authored quests, not a second automatic award.

POST /api/v1/events/{id}/register uses an empty body and Idempotency-Key (201 new, 200 existing, 409 full). GET /api/v1/quests/for-me adds events results/next_cursor with independent events_cursor/events_page_size. Only the caller's registration is exposed. Legacy response fields remain unchanged. Protected event deletion returns a validation error rather than destroying history.

Phase 4 admin dates explicitly use Africa/Lagos wall-clock time without changing global UTC/storage. Plain split widgets avoid UTC clock shortcuts. Validation: 44 integration tests passed, 2 PostgreSQL skips; 26 authoring/timezone checks passed. The new migration only adds nullable registration windows; no persistent/shared database was migrated. Cancellation, waitlists, refunds and attendance-correction workflows remain deferred.
