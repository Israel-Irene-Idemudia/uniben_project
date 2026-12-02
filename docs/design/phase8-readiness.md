# Phase 7 engineering checkpoint and Phase 8 handoff

**Subsequent authorization:** the owner has now authorized autonomous local Phase 8–11 development, superseding the stop below. Current implementation and next task are recorded in [Release 2 handoff](release2-handoff.md). Push/deployment isolation remains an external gate, not a local development blocker.

**Owner update, 2 November 2026:** no separate public Release 1 is planned. Phase 7 is an internal technical readiness gate; the first planned public release is Release 2 after Phase 11. Read the [Release 2 v1 decisions](../skholar-claude-pack/docs/DECISIONS.md#release-2-v1-owner-decisions-2-november-2026) before resuming. Numeric D-18 defaults, tournament policies, D-7 direction and XP defaults are now approved as documented, superseding earlier statements that they lack owner direction. Implementation, exact configuration approval/binding and activation remain pending; no feature is enabled. Operational gates below remain open. Phase 8 must await owner review of this recovery checkpoint.

This is preparation for review, **not Release 1 approval**. The owner authorised Phase 7 development and local checkpoints. No Phase 8 implementation, production flag, push/deploy or shared migration is enabled by this handoff.

## Prepared Phase 7 work

| Task | Engineering preparation | Remaining acceptance evidence |
| --- | --- | --- |
| 7.1 | Executable 53-method/path catalogue, auth/response/error probes and completeness guard | Client review, successful-domain staging matrix, missing topic/world/avatar contract scope |
| 7.2 | Real API farming/replay/early-key/IDOR/injected-XP/price scripts and sanitised rejection logs | PostgreSQL races and staging abuse demonstration |
| 7.3 | Separate staging parity/controlled-refresh record | D-10 live service, database, bucket, proxy, cache, worker and outbound isolation facts |
| 7.4 | Read-only fixed-manifest inventory, offline comparison and explicit-alias XP reconciliation | Restored-copy before/after counts/digests, migration plan, private spot checks and signatures |
| 7.5 | Backup/restore procedure including uploads and private evidence | Approved schedule/retention/RPO/RTO, actual restore demonstration |
| 7.6 | Rollback procedure preserving post-release validated writes | Compatible image/schema matrix and separate-copy recovery demonstration |
| 7.7 | Bounded HTTPS monitor, explicit sanitised alert adapter and tests | Scheduler/provider/team-channel wiring, scrubbed application-error alerts and staging delivery evidence |
| 7.8 | Configured k6 read/session journey and six Node tests | D-6 cohort/device/budget, k6 execution on isolated PostgreSQL, ordinary-read p95 under 500 ms |
| 7.9 | Value-free settings checks, tracked-source detector, security/privacy review checklist | Complete current advisory scan/remediation, effective production review, NDPA human notice review and signatures |
| 7.10 | Release/season/jobs/moderation/incident runbooks and variable-cost formulas | Provider measurements/prices, budgets, contacts and operator review |

All operator procedures are in ../operations/. Mocked/synthetic tests do not prove staging or production readiness. No new migration was required. Existing runtime policy values were neither seeded nor approved.

## Local checkpoints after 002c78e

| Commit | Change |
| --- | --- |
| 52bf80e | Shipped R1 HTTP boundary contracts |
| 390eeb9 | Abuse scripts and sanitised rejection logging |
| f64f120 | Staging parity and controlled refresh gates |
| 91fd355 | Read-only preservation inventory and explicit-alias reconciliation |
| 2a3ca23 | Backup/restore demonstration procedure |
| be4ad53 | Rollback preserving validated writes |
| fb2980f | Bounded monitoring and opt-in sanitised alert adapter |
| f105011 | Explicit-cohort k6 journey and Node configuration checks |
| 7845af0 | Value-free security checks and privacy review preparation |
| b8c1a52 | Operational runbooks and variable-cost worksheet |
| 3b6ba86 | Stable materials ordering for equal timestamps |

The final documentation checkpoint records this handoff and the final regression result. All history is additive on skholar-world-dev; no main/production merge or history rewrite occurred.

## Validation and recovery evidence

Final integration (2 November 2026): **726 tests run, 716 passed, zero failures/errors, ten PostgreSQL-only skips**. Django system and migration consistency checks passed. Tests used disposable in-memory SQLite, dummy settings without .env loading, temporary media and mocked providers. No shared database or live delivery was used. See phase7-validation.md for recovered/focused evidence. The first integration run found only the acknowledged materials timestamp-ordering failure; a descending-ID tie-breaker and explicit equal-timestamp fixture preserve newest-first behavior. Three focused materials tests passed before the successful final regression. Node configuration tests passed (six), k6 syntax check passed, and pip check found no broken requirements. A vulnerability query failed after sandbox and authorised external attempts; no dependency upgrade or clean advisory result is claimed.

Every local checkpoint has a verified independent Git bundle. Remote skholar-world-dev remains at 85f81b2 in the last live read; no push was attempted because the actual Render linked branch/auto-deploy/database binding and external AWS pipeline/webhook filters are unknown. Root Render autoDeploy is true without a branch restriction and normal startup can migrate. Do not infer the external production trigger from the owner's development-branch label.

A durable private code/history backup is also verified under `%LOCALAPPDATA%/SKHOLAR-Development-Backups`, outside the repository and temporary directory. Keep new bundles additive; never overwrite an existing backup or confuse code recovery with the still-pending database/upload restore demonstration.

## Prior decisions still in force

No tournaments/attempt/anomaly policies, D-7 theory marking, competitive XP, collective weights/caps, weak-topic classifier, season-notification audience, feature-suspension/reinstatement or changed-quarantine-verdict policy was invented. Existing manual clear/confirm and owner appeals remain intact. D-11 legacy/client confirmation, PostgreSQL concurrency/query plans, restored-copy verification, both-client golden paths, beta and Israel/Javin release signatures remain mandatory.

## Phase 8 starting points after review

Read the actual [Phase 8 specification](../skholar-claude-pack/docs/phases/phase-08-badges-friends-communities.md) and BE-06/BE-12, DATA-04/DATA-11. Its dependencies are Phases 3 and 6; release acceptance is a separate gate. Plan badge definition/rule evaluation and exactly-once triggering records first, then owned badge progress/notification/feed integration, consent-based requests/removal/blocking, private-default visibility, full community integration and social report adapters.

Reuse the immutable XP/activity evidence, existing feed/inbox/jobs, registry-derived own community views and moderation queue. Do not rebuild the Phase 6 subset. Badge criteria must be authored; collective criteria cannot bypass D-18 publication gates. Blocking/room hooks need coordination with classroom/presence owners; no open unsolicited DMs. Secret badges stay hidden before award, blocking must not notify the blocked student, and all Release 2 features must remain behind flags defaulting off until the Release 2 gate. Do not start Phase 8 or enable a flag from this document alone.
