# Phase 4.6 - Leaderboard snapshots

SRS: BE-05.4, BE-20.2, DATA-05. Implementation is preserved in the local Phase 4.6 checkpoint after the six pushed commits. It is not deployed; pushing this checkpoint is withheld because hosting triggers remain unverified.

## Behavior

Closing an open week or term locks its Season row, captures existing personal department/faculty/university boards, stores immutable snapshot headers and entries, writes one durable season.closed event, closes the season and writes the existing audit record in one transaction. Failure rolls everything back. Repeating a close follows the established SeasonError behavior and cannot create duplicates. Every registered university and its faculty/department boards gets a snapshot, including empty boards. Faculties with no university remain outside university-scoped boards.

Scoring reuses the live board eligibility SQL: positive award rows, historical department/faculty membership, Africa/Lagos-derived UTC [start, end) windows, competition ties (1, 1, 3), suspended/deleted exclusion and per-award quarantine exclusion. All three scopes are captured by one SQL statement, avoiding different award sets from per-board reads under PostgreSQL READ COMMITTED. Registry ownership is recorded at closure; a later faculty move cannot transfer the archive to another university.

No ledger rows, balances, levels, badges or lifetime rankings are reset. The existing current-board lookup returns empty after closure until an administrator opens the next season, using the established explicit lifecycle. Closing a week does not close a term, and vice versa.

GET /api/v1/leaderboards/{scope}/{period}?season_id=N uses snapshots when N is closed. The response retains top, entries, me, around_me, offsets, totals and existing permissions. Archived scores/ranks/membership and unit labels are frozen; public account labels are resolved from the current account, so no username or display-name copies are retained in snapshot rows. Archive access remains limited to the caller's current university, using the archive's stored ownership rather than a unit's later registry location. Explicit foreign/missing units return 404.

Snapshot headers, entries and season.closed events reject model/queryset updates and deletes, upserts and primary-key overwrite attempts. Their admin views are read-only; history relationships use PROTECT. These are application-level protections, matching existing ledger conventions, not database triggers.

## Migration and events

leaderboards 0002_leaderboard_snapshots adds three models and integrity constraints. It does not alter existing tables or backfill old results. The migration has only been exercised by isolated test-database creation; it has not been applied to the local persistent database, production or any shared database.

SeasonClosedEvent is a durable, immutable Phase 6 integration event, unique per season. Payload version 1 contains season ID, kind, UTC-aware boundaries and snapshot count. No email, push, network request, dispatcher or recipient selection runs during close. Phase 6 owns delivery and consumption tracking.

## Unresolved business decisions

- Collective boards remain blocked on D-18. Only the existing personal boards are archived; no contribution weights or caps are invented.
- Closed seasons predating this feature have no original immutable archive. Requests return an explicit 409 conflict rather than silently reconstructing a permanent result from today's inputs. Backfill/reconciliation and publication of such archives require an agreed policy and a separate tool; no automatic data migration attempts this.
- DATA-05 requires immutable closed standings. Later awards, department changes and quarantine changes do not rewrite those standings. Correction/republication, post-close suspension presentation, appeals and retention/redaction policy remain undecided; no correction workflow or automatic exception is introduced.
- No rule for automatically choosing or creating the next scheduled season is established. Existing administrator-controlled open/close remains available without developer involvement. A single-action successor selection policy, if required, needs a decision.
- Badges and notification recipients/delivery are later phases; this task does not settle awards or invent notification audience rules.

## Validation

Focused archive tests cover equivalence with live boards, empty boards, weekly/term rollover, frozen membership/scores/exclusions, universe ownership after registry changes, atomic rollback, duplicate close, read-only admin/ORM, legacy archive conflicts and rank-47 paging. A PostgreSQL-only concurrent-close test proves one closer wins when run on PostgreSQL; SQLite cannot validate its row locks. Current exact test results are recorded in PROGRESS.md.

Final validation: affected leaderboards suite 119 tests, 118 passed, 1 PostgreSQL-only skip. The broader 455-test run had only the accepted materials-ordering failure (451 passed, 1 failed, 3 skipped); its initial fixture error was corrected before the final run. System/migration consistency checks pass. Archived top/page/me/neighbours are selected by one board-entry query, checked by the rank-47 acceptance test.
