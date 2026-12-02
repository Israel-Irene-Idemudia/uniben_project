# API conventions and endpoint catalogue

Phase 7 adds the executable shipped-backend catalogue common/release_contracts.py and per-row HTTP boundary tests common/tests/test_release_contracts.py. See ../../design/phase7-validation.md for domain-success evidence and unresolved catalogue/client-owned routes; absent routes are not counted as passing contracts.

Source: SRS section 9. Contract first (API-02): write the contract here **before** building an endpoint, and Javin reviews it so Flutter and the web world can mock against it.

## Rules (from the SRS)

- **API-01** Versioned REST under `/api/v1/`, JSON over HTTPS. Real-time is a separate channel and never carries authoritative awards.
- **API-03** Every list endpoint paginates and supports the filters its screen needs. One pagination pattern everywhere (see D-4).
- **API-04** Award, submission and completion endpoints accept an idempotency key and are safe to retry.
- **API-05** Breaking changes ship as a new version. Old Flutter clients keep working. Legacy `/api/...` routes stay untouched.
- **API-06** One error shape everywhere: machine `code`, human `message`, `field_errors` where relevant, and a `request_id` that also appears in server logs.
- **API-07** Documented rate limits; stricter on auth and competitive endpoints.
- Every v1 endpoint is **authenticated unless explicitly marked public**. Object-level authorisation on every read and write.

confirmed now in Phase 1

## Error shape (confirmed in Phase 1)
`field_errors` is always present and is `{}` when empty. Codes: `validation_error`,
`bad_request`, `not_authenticated`, `token_not_valid`, `permission_denied`, `not_found`,
`method_not_allowed`, `conflict`, `rate_limited`, `server_error`, `service_unavailable`.
Every response (v1 and legacy) carries an `X-Request-ID` header; v1 error bodies repeat it as `request_id`.

## Pagination (D-4)
- Cursor (`V1ListAPIView`): `?page_size=` (default 20, max 100), `?cursor=`. Response:
  `{"results": [...], "next_cursor": "<token>|null"}`. Newest first, `id` tie-break. Stop when `next_cursor` is null.
- Page number (`V1AdminListAPIView`, small admin lists only): `?page=`, `?page_size=`. Response:
  `{"count","page","page_size","total_pages","results"}`.
- A bad `cursor` or `page` is a 400 `validation_error` naming the parameter.

## Idempotency (API-04)
Award, submission and completion endpoints require header `Idempotency-Key` (1 to 128 chars: letters,
digits, `.`, `_`, `:`, `-`). Same key + same request replays the stored 2xx response with header
`Idempotent-Replayed: true`. Same key + different request is 409 `conflict`. Only 2xx responses are
stored; any other outcome frees the key. The ledger (BE-04.3) is the real double-award guard.

## Rate limits (API-07)
`v1_default` 120/min, `v1_auth` 10/min, `v1_competitive` 30/min. Per user when logged in, per IP otherwise.
429 returns `rate_limited` plus `Retry-After`. Health and ready are not limited.

## Paths and platform endpoints
Catalogue paths have no trailing slash; routes accept both. `GET /api/v1/health` (liveness, no DB) and
`GET /api/v1/ready` (DB check, 503 `service_unavailable` when down) are public.
Feature flags and settings are managed in Django admin with a mandatory reason, written to the audit log.

```json
{
  "code": "validation_error",
  "message": "Please correct the highlighted fields.",
  "field_errors": { "department": ["This field is required."] },
  "request_id": "9f2c1c0e-..."
}
```

## Contract template (copy per endpoint)

```
METHOD /api/v1/path
Owner: Israel | Consumers: Flutter, Web
Auth: required | public | admin
Request: { ... }
Response 200/201: { ... }
Errors: 400 validation_error | 401 | 403 | 404 | 409 conflict | 429 rate_limited
Idempotency: header Idempotency-Key (required | n/a)
Notes: ...
```

## Catalogue (minimum; design may add, never silently remove)

Paths are relative to `/api/v1`.

| Area | Endpoints | Phase |
|------|-----------|-------|
| Platform | GET /health, GET /ready | 1 |
| Auth | POST /auth/world-handoff (+ exchange), existing login/refresh/reset stay on legacy routes until a v1 equivalent is agreed | 2 |
| Profile and identity | GET/PATCH /me, GET /me/progress, GET /faculties, GET /departments, POST /me/department-change | 2 |
| Progression | GET /me/xp, GET /leaderboards/{scope}/{period}, GET /seasons/current, GET /scoring-rules | 3, 4 |
| Rewards | POST /rewards/redeem, GET /rewards/catalog, GET /rewards/redemptions | 3 |
| Quests and events | GET /quests/for-me, POST /quests/{id}/accept, POST /quests/{id}/complete, GET/POST /events/* | 4 |
| Past Questions | GET /past-questions/topics, POST /past-questions/sessions, GET /past-questions/sessions/{id}, POST .../answers, POST .../submit, GET /past-questions/performance | 5 |
| Feed and news | GET /feed, GET /news/{id}, POST /feed/{id}/interaction | 6 |
| Notifications | GET /notifications, POST /notifications/{id}/read, GET/PATCH /me/notification-preferences, POST /devices/push-token | 6 |
| Moderation | POST /reports | 6 |
| Badges and social (R2) | GET /me/badges, POST /friends/requests, POST /friends/{id}/accept, POST /blocks, GET/PATCH /me/visibility | 8 |
| Classrooms (R2) | POST /classrooms, POST /classrooms/join, GET /classrooms/{id}, POST /classrooms/{id}/assignments, POST /classrooms/{id}/rotate-code | 9 |
| Courses and audio (R2) | GET /courses, GET /courses/{id}, GET /sections/{id}/audio/{mode}, POST /sections/{id}/progress, GET /me/continue-learning | 10 |
| Business (R3) | GET /businesses, GET /listings, POST /enquiries | 12 |
| Location (R3, flag off) | POST /location/share/start, POST /location/share/stop, GET /location/visible-to-me | 12 |
| Admin | /admin/* equivalents for each area, role-gated and audited | each phase |

Avatar (`/me/avatar`, schema, assets map) and world content (`/world/manifest`, `/pois`, check-in) are **Javin's** (BE-03, BE-18). The backend phases only provide the contract hooks they need.

## Phase 2 contracts (built)

GET /api/v1/faculties, GET /api/v1/departments?faculty_id=  (public, page-number paginated, active rows only)
  Faculty: { id, name, code }   Department: { id, name, code, faculty_id }

GET /api/v1/me   (auth)
  { id, username, display_name, avatar:null, xp_level:null, badges:[], faculty, department, academic_level,
    private:{ email, first_name, last_name, phone, network, student_id, matric_number },
    profile_complete, missing_fields }
PATCH /api/v1/me  any of first_name, last_name, phone, network, student_id, matric_number; any other key is a 400 field error.

GET /api/v1/me/progress  (auth)
  { ledger_ready:false, xp_total, level, xp_to_next_level, personal_rank, department_rank (null until Phase 3/4),
    department, suggested_activities:[], profile_complete, missing_fields }

POST /api/v1/me/department-change  (auth)  { department_id, level_id?, reason? }  -> same body as GET /me
  400 validation_error, 409 conflict (already changed this semester; admin approval needed)

POST /api/v1/auth/world-handoff  (auth, v1_auth throttle) -> 201 { token, expires_in }   (Cache-Control: no-store)
POST /api/v1/auth/world-handoff/exchange  (public) { token } -> 200 { access, refresh, user:{id, username} }
  400 bad_request "invalid or expired" (one message for every failure)

GET /api/v1/me/export  (auth, v1_auth throttle) -> the student's own data as JSON (attachment, no-store)

Legacy responses that changed behaviour (bodies unchanged):
  POST /api/token/  -> 429 {"detail": "Too many failed attempts. Try again in N minute(s)."} + Retry-After
  /api/password_reset/, /confirm/, /validate_token/ -> 429 when limits are hit; code lifetime 15 minutes

## Phase 4 contracts (built)

```
GET /api/v1/scoring-rules[?university_id=]
Owner: Israel | Consumers: Flutter, Web | Auth: required (suspended students may read)
Default scope: the caller's own university (via faculty); else the global rule.
200: { "rule_set": null }                       nothing published (drafts are never returned)
200: { "rule_set": {
         id, name, scope: "global"|"university", university: {id,name,code}|null,
         summary,                                show verbatim
         student_cap: int|null, uncapped: bool,  exactly one is set: a cap, or uncapped=true
         activated_at,
         activities: [ { action_code, label, weight: "1.50", per_student_cap: int|null } ] } }
Errors: 400 validation_error (university_id not a number) | 401 | 404 not_found (unknown/inactive university) | 405 | 429
Idempotency: n/a (read-only)
Notes: weight is a decimal string = contribution points per 1 XP from that activity. Caps are in
contribution points. Rules change only by activating a new rule set (old one is retired, never edited).
```

```
GET /api/v1/leaderboards/{scope}/{period}
Owner: Israel | Consumers: Flutter, Web | Auth: required, not suspended (403 permission_denied)
scope: department | faculty | university      period: lifetime | week | season
Query: offset (default 0), limit (default 10, 1..100), around (default 2, 0..10),
       top (default 10, 0..100; 0 = omit)                       Phase 4.4
       department_id | faculty_id (another unit in the caller's OWN university; default = the caller's own),
       season_id (an open or closed season of the period's kind; default = the open one)
200: { scope, period,
       university: {id,name,code}|null, unit: {id,name,code}|null,
       season: {id,name,kind,state,starts_at,ends_at}|null,     null for lifetime, or no open season
       total, offset, limit, next_offset: int|null,
       me: entry|null,                                          null = caller has no XP on this board
       top: [entry],                                             positions 1..top, NOT affected by offset (Phase 4.4)
       entries: [entry],                                         positions offset+1..offset+limit (offset 0 = top)
       around_me: [entry] }                                      caller +/- `around` positions
entry: { rank, position, user: {id, username, display_name}, xp, is_me }
Errors: 400 validation_error (bad offset/limit/around/top/ids; season_id on lifetime) | 401 | 403 |
        404 not_found (unknown scope/period; unit outside the caller's university; unknown or scheduled season) | 405 | 429
Idempotency: n/a (read-only)
Notes: xp = award XP earned in the window (D-19). Spends, adjustments and opening balances never count.
Exclusions (BE-05.5, Phase 4.5, D-22): suspended and deleted accounts are left off every board, and a
quarantined award is left out of the score (the student's other awards still count; a student whose
only awards are quarantined is not on the board, so `me` is null). Applies to top, entries, me,
around_me and total alike. Exclusion is read-time only: ledger history, balance and level are unchanged.
There is no public quarantine endpoint (admin only, audited); the review workflow arrives in Phase 5.8.
rank is shared by ties (1, 1, 3); position is unique (tie order = user id). Windows are UTC [starts_at, ends_at).
BE-05.3 (Phase 4.4): `top`, `entries`, `me` and `around_me` come from ONE board query; the lists may
overlap (the same entry can appear in several), so clients render each list on its own.
"Your position" screen: one call with defaults gives the top 10, the caller and 2 either side.
`top` is additive: clients that ignore it keep working unchanged.
A caller with no faculty/department gets unit=null and empty lists for that scope (show "complete your profile").
Collective boards remain blocked on D-18. Phase 4.6 uses immutable snapshots for closed seasons requested by season_id; the response shape is unchanged. Archived unit labels/ownership, scores and positions are frozen. Public account labels still come from the current account. A closed season without an archive returns 409 in the standard v1 error shape (no live recomputation is presented as an archive). Current week/season boards are empty between close and the next explicit admin open.
```



## Quests (Phase 4.7)

All routes require JWT and IsNotSuspended. GET /api/v1/quests/for-me uses page_size/cursor and returns results/next_cursor, including configured target/reward/window and only the caller's progress (available/in_progress/claimed/expired). Accepted history is included within the caller's university. GET creates no progress rows.

POST /api/v1/quests/{id}/accept has an empty body. POST /api/v1/quests/{id}/complete accepts exactly one of source_id (positive record ID) or source_token (owned legacy Past Questions session token). Both writes require Idempotency-Key. Server validates ownership, target, timestamps, status/attendance and configured minimum score. Responses expose progress state, timestamps and actual awarded_xp; nominal reward is subject to existing XP caps/diminishing rules. No client XP, score, completion or attendance flag is accepted. Completion validates, completes and claims atomically. Unknown/unavailable/foreign quests return 404; rejected proof returns 400 and is audited; disabled XP rule or idempotency-key conflict returns 409. Both slash forms are supported.


Phase 4.8: POST /api/v1/events/{id}/register accepts an empty body, JWT, IsNotSuspended and Idempotency-Key. IDs refer to EventSchedule. Returns id/event_id/registered_at/attended_at; 201 new, 200 existing, 409 full, 404 foreign/unavailable, 400 registration closed. No student attendance-write endpoint exists. GET /quests/for-me adds events: {results, next_cursor}, using events_cursor/events_page_size independently of quest pagination and exposing only the caller's registration.


## Profile progress (Phase 4.9)

GET /api/v1/me/progress retains existing XP/level/balance/profile fields. personal_rank is the caller's university personal rank; department_rank is their personal rank within the current department, as clarified by the owner. Both reuse lifetime positive-award boards; rank_period: lifetime makes the display window explicit. Null means no eligible score/scope. Collective department standings are not represented by department_rank.

suggested_activities is a preview of up to 10 available authored quests, excluding the caller's already claimed/completed quests. Fields: quest_id, title, target_type, nominal reward_xp, improves (personal_rank/department_rank), subject_to_xp_rules: true. It does not guarantee XP or rank movement. Disabled/exhausted quest XP rules and absent current membership suppress suggestions. The full activity feed remains independently cursor-paginated at /quests/for-me. Reads create no quest progress records.
# Collective infrastructure (D-18)

Authenticated `GET /api/v1/contribution-categories` exposes the four approved categories with null weights/caps. `GET /api/v1/collective-leaderboards/{department|faculty}/{week|season|lifetime}` uses the existing paging/top/neighbour conventions, with `status`, `is_final` and a pending reason. No approved season binding means empty rankings, not zero-valued final standings. University access is restricted to the student's own university; suspended students cannot access competition endpoints. Closed results use immutable archives.

`GET /api/v1/collective-previews/{scope}/{period}?rule_set_id=...` requires staff status and `leaderboards.preview_collective`. Preview results are always unpublished/non-final. Approval and season binding are audited services, not student write endpoints. Published rule representations add item `category` and rule-set `policies`; unapproved active legacy rows are withheld. No real contribution values are approved or seeded.
# Past Questions sessions (BE-08.2)

New authenticated, non-suspended student routes are specified in [session contract](../../design/past-questions-sessions.md): POST/GET `/api/v1/past-questions/sessions`, owned GET `/{uuid}`, and idempotent PUT `/{uuid}/answers/{question_id}`. Server-generated selection/order/clock and private snapshots are independent of legacy quiz attempts. Theory/mixed and competitive starts remain explicitly unavailable at this milestone. Response allowlists hide keys, explanations and seeds. Cursor pagination, v1 errors and default throttling apply; frontend review is outstanding.
# Practice feedback, completion and review (BE-08.3)

Under `/api/v1/past-questions/sessions/{uuid}`, POST `answers/{question_id}/check` explicitly submits a saved practice answer for feedback; POST `submit` freezes the practice result and checks approved all-questions-answered XP eligibility. Both require Idempotency-Key and an empty JSON object. GET `review` reveals all frozen keys/explanations only after final submission. Autosave/resume/history still hide answer keys. Ownership, suspension and v1 error rules apply. Repeated submission returns the stored result with no new award. Existing active XP amounts/caps apply; incomplete results and disabled/capped rewards retain review. The detailed contract is in docs/design/past-questions-sessions.md; competitive operations remain disabled.
# Timed competitive sessions (BE-08.4)

The existing Past Questions session routes now accept `mode: competitive` with an explicit positive `time_limit_seconds`; no default duration is introduced. Owner-only timed answer saves and first POST `/{uuid}/submit` are accepted strictly before the server deadline. Submit takes `{}` plus Idempotency-Key and returns a frozen official objective result without keys/explanations. Expired first submissions return 409 and no result; previously accepted results replay safely after expiry. Existing stricter `v1_competitive` throttling applies to competitive starts and owned competitive detail/answer/submit/check/review requests; practice keeps its existing throttle. Competitive practice-check/review calls remain prohibited. XP reports `eligibility_pending` and writes no ledger row. See [competitive contract](../../design/past-questions-competitive.md). Client review and PostgreSQL concurrency checks remain release gates.
# Performance and new practice quest proofs (Phase 5.9)

Phase 6 routes are catalogued below; earlier milestone-specific unavailable states are historical where later sections explicitly supersede them.

GET `/api/v1/past-questions/performance` is owned, authenticated and suspension-protected; topic results use existing cursor pagination. Optional topic/mode/course filters, descriptive counts/marks and first/latest observations are defined in docs/design/past-questions-performance.md. No raw answers or other users' performance is exposed. Quest completion adds optional `past_questions_session_id` (UUID), mutually exclusive with legacy source_id/source_token, for the new authored `past_questions_practice` course target. Existing exam proofs and response fields remain compatible; competitive proofs are rejected for practice rewards.

# Phase 6 feed, notifications, moderation and communities

All paths below use `/api/v1`, existing v1 error envelopes/throttling, and accept either trailing-slash convention. Student paths require authentication and a non-suspended account except the owned appeal path, which remains available while suspended. Writes marked idempotent require `Idempotency-Key`; unknown input fields are rejected. Owner/current-audience filters protect private objects. See [service contracts](../../design/phase6-services.md) for configuration and deferred behavior.

| Method and path | Contract |
| --- | --- |
| GET /news; GET /news/{id} | Cursor list/detail of verified, currently published audience-eligible notices. |
| GET /feed | Owned cached items, live source eligibility; may enqueue refresh without waiting. Exposure is not read. |
| POST /feed/{key}/interaction | Idempotent explicit action: seen/opened/paused/skipped/clicked; prior owned exposure required. |
| GET /notifications | Cursor owned inbox; no device tokens or internal event keys. |
| POST /notifications/{id}/read | Idempotent empty object; stable first read timestamp. |
| GET/PATCH /me/notification-preferences | Quiet times, optional daily cap and disabled categories; both quiet ends distinct or both null. |
| POST /devices/push-token | Idempotent token/platform registration; no token returned or cross-owner reassignment. |
| POST /reports | Idempotent category, target_type, target_id and description; only supported eligible targets. |
| GET /moderation/reports | Staff plus news.moderate_content; cursor open-case queue. |
| POST /moderation/reports/{id}/action | Same permission; idempotent action/reason, separate public_message for warnings. Feature suspension remains unavailable. |
| GET/POST /appeals | Owned cursor history/outcomes or idempotent action_id/message; authenticated suspended owners included. |
| POST /moderation/appeals/{id}/decision | Staff plus news.moderate_content; idempotent outcome/reason, no automatic reinstatement. |
| GET /moderation/quarantines | Staff plus news.review_quarantine; cursor pending manual review queue. |
| POST /moderation/quarantines/{id}/review | Same permission; idempotent clear/confirm and reason; conflicting verdict returns 409. |
| GET /communities | Only caller's active registry faculty/department memberships, no roster. |
| GET /communities/{faculty\|department}/{id} | Own unit only; news_cursor/news_page_size and quests_cursor/quests_page_size independently page eligible activity. Existing standings links retain publication gates. |

Analytics emission and background task execution are trusted backend services, not student APIs. Legacy client tracking cannot emit server-owned action names and removes coordinate keys. New server metadata is allowlisted and excludes private answers and credentials. Actual client contract review remains a release gate.
