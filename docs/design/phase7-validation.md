# Release 1 verification evidence

## Final engineering integration (2 November 2026)

Full suite: **726 run, 716 passed, ten PostgreSQL-only skipped, zero failures/errors**. Django system and migration consistency checks passed. No Phase 7 migration was needed. The first integration run exposed only the pre-existing equal-timestamp materials ordering failure; the stable ID tie-breaker and equal-timestamp regression passed all three focused materials tests and then the full suite. Six separate Node load-configuration tests and k6 script syntax check passed. pip check passed; no advisory-clean result is claimed. All database tests were isolated in-memory with dummy settings, no .env loader, temporary uploads and mocked providers. Source and staged-file signature checks excluded unrelated logs/uploads/databases. No push, production/shared migration, deploy, live notification or live load test ran.

All 11 implementation/preparation/fix checkpoints are listed in phase8-readiness.md. The final documentation checkpoint preserves this result and the Phase 8 handoff; it does not approve release. Every checkpoint has a verified private bundle, with durable copies outside Temp under %LOCALAPPDATA%/SKHOLAR-Development-Backups. PostgreSQL concurrency, restored-copy rehearsal, monitoring/restore/rollback/load evidence, dependency remediation and human sign-offs remain pending.

The owner authorised autonomous Phase 7 implementation, superseding the historical Phase 6 stop and per-task approval cadence. Production release, deployments and shared migrations remain outside scope.

## 7.1 executable contracts

common/release_contracts.py inventories 53 shipped method/path probes. common.tests.test_release_contracts has one HTTP boundary test per probe plus a v1 view/method completeness guard: 54 tests passed. Coverage checks auth/public exceptions, malformed JWTs, implemented methods, OPTIONS where allowed, response keys and error envelopes/request IDs. Absent-object writes deliberately probe validation/permission/missing-object contracts. Successful mutations remain covered by existing accounts, XP/rewards, quests/events, Past Questions, leaderboards, news and notification suites. The matrix does not claim every successful mutation on staging or both clients.

`/past-questions/topics` is named in the minimum catalogue but has no shipped v1 route; confirm its client contract or explicitly agree release scope. BE-03/BE-18 world/avatar routes are client-owned. These gaps are not counted as passing contracts.

## 7.2 abuse scripts

common.tests.test_release_abuse covers early keys, session IDOR/submission, forged XP/score, repeated-session caps, completion replays and client-price tampering. Rejection logs contain status/method/view/request ID, never raw URLs, tokens or payloads. Immutable ledger/audit evidence covers accepted operations. Replays are safe rather than rejected. Existing compatibility remains: client prices are ignored, server prices charged, and capped legitimate completions retain zero-XP receipts. Four abuse tests passed after correcting two new assertions to those established contracts. The existing 19 error-shape/request-ID tests passed in the pre-restart combined run.

## Restart and push evidence

Recovery found HEAD 002c78e, no partial commit/index lock/live test process, and all four Phase 7 source files intact. The combined run had completed (77 tests, two new assertion failures); only the four affected abuse tests were rerun. No push was attempted. A live read confirmed development remote HEAD 85f81b20e4f4ba8d552ccf78c5bd1413e4910d70.

Root render.yaml has autoDeploy:true without a branch restriction. Docker and WSGI startup run migrations; the static blueprint also has a migration build step. There are no GitHub Actions workflows. The live Render service's linked branch, auto-deploy setting and production database binding, plus any external AWS pipeline/webhook branch filter, remain unverified. The owner identifies skholar-world-dev as development; external settings cannot be inferred from that fact. Push remains held under the explicit safety condition.
