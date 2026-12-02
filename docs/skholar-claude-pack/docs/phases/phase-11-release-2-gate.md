# Phase 11: Release 2 gate

**Owner amendment, 2 November 2026:** this is the next planned public release, with no separate public Release 1. Carry forward all unresolved Phase 7 foundation gates. Validate the [Release 2 v1 decisions](../DECISIONS.md#release-2-v1-owner-decisions-2-november-2026), including XP seed/configuration reconciliation, welcome/daily board exclusions and idempotent backfill, D-18 exact rule approval/binding, finalized tournament awards, disabled-until-verified theory, moderation/corrections, tenant-local periods and privacy. Verify AI provider/model availability, fallback/quota failure behavior, pgvector/resources and measured costs. Documentation approval does not satisfy these acceptance gates or authorize activation.

**Release:** R2 | **SRS:** section 12, section 14, NFR-C2, NFR-R3 | **Owner:** Israel and Javin | **Size:** M | **Depends on:** 8, 9, 10

## Goal
Prove Release 2 is ready to switch on, flag by flag.

## Tasks
- [ ] **11.1 Contract and abuse tests** for every Release 2 endpoint (rooms, friends, badges, courses, audio).
- [ ] **11.2 Authorisation sweep.** Automated checks that no student can read or change another student's room, friendship, progress or submission.
- [ ] **11.3 Cost review.** Real measured AI and speech cost per active learner against the agreed ceiling; audio cache hit rate reported (BE-09.5).
- [ ] **11.4 Migration rehearsal, backup, restore and rollback** for the Release 2 data changes, on staging.
- [ ] **11.5 Load check** of audio streaming and room endpoints against the cohort size.
- [ ] **11.6 Regression** of everything from Release 1 and the existing Skholar tools.
- [ ] **11.7 Flag rollout plan.** Per cohort or department; who enables each flag and how to switch it off.
- [ ] **11.8 Beta review** with real students (gamers and non-gamers) and sign-off in Appendix C.

## Do not
Enable flags in production yourself; merge to `main` before both developers sign.

## Start prompt
> Read CLAUDE.md and docs/phases/phase-11-release-2-gate.md. Draft the checklists, scripts and tests for 11.1 to 11.8, one at a time, and wait for my approval after each.
