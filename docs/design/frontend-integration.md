# Flutter and Three.js API integration inventory

Economy continuation: the [SK Coins contract](economy-v1.md) documents authenticated
wallet/ledger/policy, version-confirmed cosmetic purchases, owned inventory/equip,
contribution approval and staff configuration/review routes. All economy flags
remain off; no frontend implementation or client acceptance is implied.

Source-verified against local engineering checkpoint 78f8dbf, with the subsequent browser-header and owned classroom-membership-state fixes. This inventories backend contracts, not completed frontend screens or a deployment. Javin's repository was not accessed or modified. See [API conventions](../skholar-claude-pack/docs/API_CONVENTIONS.md), [executable boundary catalogue](../../common/release_contracts.py) and [feature status](phase11-readiness.md#feature-verification-matrix).

## Client-wide contract

Use the exact paths below; v1 paths use no trailing slash unless explicitly shown. JWT requests send `Authorization: Bearer <access>`. Keep refresh/handoff/join credentials out of URLs, logs and analytics; agree secure token storage and world navigation with Javin. v1 errors are `{code, message, field_errors, request_id}`; legacy routes retain their existing error shapes. Handle 401 refresh/authentication, 403 permissions, 404 missing/hidden/feature-off, 409 conflicts, 429 throttling and 503 unavailable providers. Read Retry-After where present; do not loop on failures.

Most v1 writes decorated with `@idempotent` require an `Idempotency-Key` (1–128 safe characters), reused only for the same user/method/path/query/body. Successful retries replay with `Idempotent-Replayed: true`; changed payloads conflict. Exceptions: PATCH /me, department change and world handoff do not use this decorator. AI uses its own user-wide request-key namespace: use distinct prefixed keys across chat/RAG/transcription, successful responses replay, pending/failed requests conflict. Do not automatically retry uncertain in-flight requests with fresh keys. RAG with no evidence can return a refusal before invoking a provider. Legacy writes keep their existing contracts.

Cursor lists generally return `{results, next_cursor}` and accept `cursor`, `page_size` (20 default, 100 maximum); pass cursor tokens, not fabricated offsets. Leaderboards instead expose offset/limit/top/around. Community notices/quests have independent nested cursors. Native Flutter and Flutter web have different browser restrictions: Three.js/Flutter web must use an allowed origin. The backend now allows Authorization/Content-Type/Idempotency-Key/X-Request-ID/Range and exposes X-Request-ID/Retry-After/Idempotent-Replayed/Accept-Ranges/Content-Range without broadening origin policy. Validate actual proxy/CORS behavior in staging.

Release 2 flags `badges`, `friends`, `classrooms`, `courses_audio` are seeded OFF, with optional cohort/department targeting. No activation or live flag inspection occurred. Feature-off responses are unavailable, not successful empty activation. There is no published general feature-discovery endpoint. Agree rollout presentation with the backend operator; hide unavailable controls and do not infer activation from this inventory.

## Authentication, registry and profiles

| Method | Path | Input / client contract |
| --- | --- | --- |
| POST | `/api/token/` | `{username, password}`; username accepts the configured email/username login. Response includes access/refresh and existing profile extras; handle account lockout/Retry-After. |
| POST | `/api/token/refresh/` | `{refresh}`; store the actual returned token fields. |
| POST | `/api/accounts/register/` | username/email/password, faculty_id/department_id/level_id; optional course_area_id. Registration is not approved welcome-XP verification. |
| GET | `/api/v1/universities` | Public registry results. UNIBEN first; do not hardcode a universal university ID. |
| GET | `/api/v1/faculties` | Optional university_id; registry results. |
| GET | `/api/v1/departments` | University/faculty filtering per registry view. |
| GET | `/api/core/levels/` | Legacy academic-level discovery; confirm filtering with existing core view/client. Academic levels differ from XP levels. |
| GET | `/api/core/course-areas/` | Legacy course-area discovery for registration. |
| GET | `/api/v1/me` | Own public fields plus `private`, profile_complete, missing_fields; avatar remains null pending Javin's avatar contract. |
| PATCH | `/api/v1/me` | Only first_name/last_name/phone/network/student_id/matric_number. Never send XP, balance, faculty or department here. |
| GET | `/api/v1/me/verification` | Private eligibility/university/affiliation status; student_verification flag. No identity evidence or token hashes. |
| POST | `/api/v1/me/verification/email` | Empty body, idempotency header; one-time token sent only to current email, 15-minute validity; 60-second account resend spacing. |
| POST | `/api/v1/me/verification/confirm` | `{token}` with idempotency header. Never log token; confirms current email only, not university affiliation. |
| POST | `/api/v1/students/{pk}/verification` | Authorized university reviewer only: university_id/action/reason; approval adds method validated_student_id/manual and private registrar identity_reference. Students cannot approve their own affiliation. |
| POST | `/api/v1/me/rewards/check-in` | Empty body, idempotency header; student_return_rewards_v1 flag. Server returns status/awards. New verified students get one welcome; existing students require approved backfill; daily rewards start after welcome day. Use a new request key each calendar-day interaction, retain it for retries. |
| GET | `/api/v1/me/progress` | xp_total, balance, level/title, next-level progress and personal/department rank context. |
| POST | `/api/v1/me/department-change` | department_id, optional level_id/reason; server enforces change policy and history. |
| GET | `/api/v1/me/export` | Private owned-data export; never expose on public profiles or analytics. |
| POST | `/api/v1/auth/world-handoff` | Authenticated; returns one-time token/expires_in (default 60 s). |
| POST | `/api/v1/auth/world-handoff/exchange` | Public exchange `{token}` for access/refresh; hashed, single-use server evidence. Client navigation/origin binding requires Javin review; a URL fragment is the recorded recommendation. |

## XP, seasons and competitions

| Method | Path | Input / client contract |
| --- | --- | --- |
| GET | `/api/v1/me/xp` | Owned ledger entries: id, amount, kind, reason_code, source_feature, created_at. No private metadata or idempotency keys. |
| GET | `/api/v1/rewards/catalog` | Server-owned active reward_type/point_cost; never calculate or submit a client price. |
| GET | `/api/v1/rewards/redemptions` | Owned redemption history. |
| POST | `/api/v1/rewards/redeem` | reward_type/phone/network plus idempotency header; spend balance, preserve lifetime XP/level. |
| GET | `/api/v1/seasons/current` | Current week/term objects or null; no client-side season reset. |
| GET | `/api/v1/leaderboards/{scope}/{period}` | scope department/faculty/university; period lifetime/week/season. Query offset/limit/top/around, department_id or faculty_id as appropriate, optional season_id. Response includes top/entries/me/around_me, rank and position. Ties rank 1,1,3; other-university units are hidden. |
| GET | `/api/v1/scoring-rules` | Published rule_set or null; show server rules, never draft fixtures. |
| GET | `/api/v1/contribution-categories` | Category descriptions; not proof v1 D-18 scoring is active. |
| GET | `/api/v1/collective-leaderboards/{scope}/{period}` | Department/faculty/university (v1 only) status/is_final/entries; render awaiting_approval/policy_pending honestly. Approved verified-activity v1 uses frozen weekly membership, capped contribution points and exact normalized scores; legacy weighted-XP configurations retain their old behavior. Render disabled/membership_pending honestly. |
| POST | `/api/v1/collective/activities/verify` | Authorized reviewer: kind assessment/contribution, source_id and reason. collective_v1 flag; no student-authored points or originality claims. |
| POST | `/api/v1/collective/activities/{pk}/review` | Authorized same-university reviewer: verdict quarantined/cleared/confirmed and reason; retains history. |
| POST | `/api/v1/collective/memberships/{pk}/correct` | Authorized reviewer: binding ID in path; user_id/department_id/excluded/reason. Appends correction, never edits the freeze. |
| POST | `/api/v1/collective/archives/{pk}/correct` | Authorized reviewer: snapshot ID/reason. Appends ranking version and private notifications; original archive retained. |
| GET | `/api/v1/quests/for-me` | Authored available quests and owned state. |
| POST | `/api/v1/quests/{pk}/accept` | Idempotent acceptance. |
| POST | `/api/v1/quests/{pk}/complete` | Exactly one source_id, source_token or past_questions_session_id appropriate to target. Course-section targets use the owned CourseProgress integer ID; claims remain server-validated. |
| POST | `/api/v1/events/{pk}/register` | Idempotent registration; attendance verification is staff-owned, not a client completion flag. |

Welcome/daily now have tested gated verification, versioned policy and backfill workflows (no live activation). Practice has a tested gated versioned count-cap policy. Approved defaults: welcome 50/daily 5, practice 10 × six/day, quest 20, event/contribution weekly caps and official tournament bonuses are **approved defaults, not activated contracts**. Show actual ledger/session-result awards. Never promise a bonus before server proof. Personal earned XP, spendable balance, academic mastery, objective marks and collective contribution points are different quantities. Individual leaderboard privacy choices remain unfinished. University-scoped Monday/timezone periods now coexist with preserved legacy windows; use returned server periods and calendar metadata.

## Past Questions and legacy quizzes

Integration warning: result.is_official on a timed session means the server accepted that session submission. It does not mean finalized tournament standings, integrity approval or prize eligibility.

| Method | Path | Input / client contract |
| --- | --- | --- |
| GET | `/api/v1/past-questions/topics` | Optional course_id; cursor/page_size. Returns topic labels only from rights-cleared published objective banks in the caller university. Session creation still validates question structure and sufficient availability; labels are not a guaranteed question count. |
| GET | `/api/v1/tournaments` | Own-university published tournament cards; cursor/page_size. tournaments_v1 flag required. |
| POST | `/api/v1/tournaments` | Authorized organizer only: university_id/course_id/name/kind/starts_at/ends_at/blueprint/question_ids/reason; optional authored minimum_submission_seconds. Creates a draft, never automatic publication. |
| GET | `/api/v1/tournaments/{pk}` | Published configuration, own entry/session, result version, appeal deadline and own recorded reward settlement state. Configured XP is not proof of payment; read recorded_net_xp and own ledger. |
| POST | `/api/v1/tournaments/{pk}/enter` | Empty body/idempotency. One verified eligible attempt; reconnect returns original questions/deadline. No new entry if its full approved duration cannot fit. |
| POST | `/api/v1/tournaments/{pk}/submit` | Empty body/idempotency; submits saved responses. No immediate competition XP. Keys/explanations remain private. |
| GET | `/api/v1/tournaments/{pk}/standings` | Published provisional/finalized version only. Unit marks, shared ranks, no speed bonus; profile/discoverability consent controls participant identity. Private participants have participant:null. |
| GET | `/api/v1/tournaments/{pk}/manage` | Authorized integrity staff: scoped entry IDs, attempt/review state and sanitized anomaly evidence; not a student roster API. |
| POST | `/api/v1/tournaments/{pk}/manage` | Authorized action publish/provisional/finalize/settle_rewards/correct_final/accommodate plus reason. Accommodation additionally user_id/extra_seconds, fixed before start. Distinct staff permissions apply. |
| GET | `/api/v1/tournaments/entries/{pk}/review` | Authorized same-university integrity reviewer only; private issued responses/keys for review. Never send this payload to ordinary student views. |
| POST | `/api/v1/tournaments/entries/{pk}/review` | Authorized action integrity (verdict pending/cleared/confirmed) or correct_score (integer 0..20), plus reason. Original result retained. |
| GET | `/api/v1/tournaments/{pk}/appeals` | Owned private appeals only; suspension does not remove the appeal path. |
| POST | `/api/v1/tournaments/{pk}/appeals` | Private message/idempotency during published provisional 72-hour window. |
| POST | `/api/v1/tournament-appeals/{pk}/resolve` | Authorized reviewer outcome upheld/rejected, reason; optional corrected_score with correction permission. |
| POST | `/api/v1/moderation/quarantines/{pk}/rereview` | Separately authorized moderation re-review: outcome clear/confirm and reason; original decision retained. Official reward holds also enforce tournament/university/financial safety. |
| GET | `/api/v1/past-questions/sessions` | Owned UUID session history. |
| POST | `/api/v1/past-questions/sessions` | `{mode, format, question_count, topic?, course_id?, difficulty?, time_limit_seconds?}`. Objective only; topic or core.Course course_id required; competitive mode requires explicit server duration. |
| GET | `/api/v1/past-questions/sessions/{session_id}` | Reconnect to original issued snapshots, selected options and deadline; never reset the clock. |
| PUT | `/api/v1/past-questions/sessions/{session_id}/answers/{question_id}` | `{selected_option_ids:[...]}` with idempotency header. Options/IDs come from issued snapshots. |
| POST | `/api/v1/past-questions/sessions/{session_id}/answers/{question_id}/check` | Empty body; practice feedback only. |
| POST | `/api/v1/past-questions/sessions/{session_id}/submit` | Empty body; finalizes saved answers, not late answer injection. Use actual `result.xp` amount/status; no accuracy threshold for eligible all-answered practice. |
| GET | `/api/v1/past-questions/sessions/{session_id}/review` | Owned practice review; competitive keys are not available here. |
| GET | `/api/v1/past-questions/performance` | Owned descriptive topic performance, separate from XP/mastery promises. |
| GET | `/api/cbt/courses/{course_id}/exams/` | Legacy bank discovery retained for Flutter compatibility. |
| POST | `/api/cbt/{pk}/start/` | Legacy exam start; its token/shape differs from UUID v1 sessions. |
| POST | `/api/cbt/sessions/{token}/autosave/` | Existing legacy response/answer contract; review current client behavior separately. |
| POST | `/api/cbt/sessions/{token}/submit/` | Existing legacy submission contract; do not interchange its token with v1 UUIDs. |

Official tournament APIs below now provide the separate gated v1 workflow. Ordinary timed competitive sessions do not become tournament entries; their legacy acceptance marker does not establish tournament ranking/prize eligibility. No theory marking/review/appeal endpoint exists; MarkingTask is a pending-only foundation. Generic moderation appeals do not supply theory remarking. Topic discovery now uses `/api/v1/past-questions/topics`.

## Social, communities, moderation and classrooms

| Method | Path | Input / client contract |
| --- | --- | --- |
| GET | `/api/v1/me/badges` | Earned badges plus visible progress; secret definitions hidden until earned. badges flag required. |
| GET | `/api/v1/me/visibility` | discoverability/profile/presence: nobody/friends/university, default friends. friends flag required; presence setting is not a live presence protocol. |
| PATCH | `/api/v1/me/visibility` | Owned audience fields only, with idempotency header. |
| GET | `/api/v1/me/friends` | Pending/accepted relationships with user_id/username/state/direction. |
| POST | `/api/v1/students/{pk}/relationship` | action request/accept/decline/cancel/remove/block/unblock. No unsolicited DMs; blocks do not notify the other party. |
| GET | `/api/v1/students/{pk}` | Consent-filtered profile/minimal identity or 404; never private account fields. |
| GET | `/api/v1/communities` | Registry-derived own faculty/department memberships; no roster discovery. |
| GET | `/api/v1/communities/{scope}/{pk}` | Own scoped notices/quests and standing URLs, nested news_cursor/quests_cursor. |
| POST | `/api/v1/reports` | category/target_type/target_id/description. Profile/user, room/room_member and supported content enter moderation; unknown presence/world sources are not fabricated. |
| GET | `/api/v1/appeals` | Owned moderation appeals. |
| POST | `/api/v1/appeals` | action_id/message; moderation appeal, not theory marking appeal. |
| GET | `/api/v1/classrooms` | Owned active/invited rooms; additive membership_state distinguishes invited from active. Room state open/closed is separate; list never supplies join codes. |
| POST | `/api/v1/classrooms` | name/objective/privacy (code or invite); owner receives one-time join_code for code rooms. classrooms flag required. |
| GET | `/api/v1/classrooms/{pk}` | Member-only metadata and assignment/practice counts; invitation alone is not membership. |
| POST | `/api/v1/classrooms/{pk}/join` | `{code}` for code holders or `{}` for invited users; original code invalid immediately after rotation. |
| POST | `/api/v1/classrooms/{pk}/manage` | Owner action rotate/close/invite/remove/ban with target_id when applicable. |
| PATCH | `/api/v1/classrooms/{pk}/consent` | `{share_progress:boolean}`; owned and false by default. |
| GET | `/api/v1/classrooms/{pk}/assignments` | Member assignments with explicit owner_review completion rule. |
| POST | `/api/v1/classrooms/{pk}/assignments` | Owner title/instructions/optional due_at. No automatic classwork XP. |
| GET | `/api/v1/classrooms/{pk}/assignments/{assignment_id}/submissions` | Own submissions, or owner review view; never peer-private answers. |
| POST | `/api/v1/classrooms/{pk}/assignments/{assignment_id}/submissions` | `{text}`; server enforces deadlines and revision state. |
| POST | `/api/v1/classrooms/{pk}/submissions/{submission_id}/review` | Owner `{state:complete|revision}`; not self-grading by members. |
| GET | `/api/v1/classrooms/{pk}/practices` | Authored common practice/challenge configurations. |
| POST | `/api/v1/classrooms/{pk}/practices` | Owner `{title, config}` with a university-owned core.Course bank. |
| POST | `/api/v1/classrooms/{pk}/practices/{practice_id}/start` | Empty body; returns original owned v1 session on retries; individual results stay private. |
| GET | `/api/v1/classrooms/{pk}/courses` | Shared current sections, my_progress and aggregate consenting/completed counts; no named peer performance. |
| POST | `/api/v1/classrooms/{pk}/courses` | Owner `{section_id}` from approved current learning course; both course/classroom access apply. |

Group-quest completion/reward behavior remains unimplemented. No room voice/video, live multiplayer or open DM endpoints are provided. Staff report/quarantine/reviewer APIs are distinct privileged interfaces, not student affordances.

## Courses, materials, AI and audio

Identifiers are separate: core.Course (v1 question-bank course_id), api.Course (`/api/courses/` legacy generic quizzes), imported course.Course catalogue, and course.LearningCourse (new `/learning/courses`). Never substitute IDs based on equal numeric value or course code.

| Method | Path | Input / client contract |
| --- | --- | --- |
| GET | `/api/v1/learning/courses` | Accessible published LearningCourse records; courses_audio flag required. |
| GET | `/api/v1/learning/courses/{pk}` | Current approved sections/checkpoints (no answer keys), reviewed explanation/citations, available audio URLs/durations and owned progress. |
| PATCH | `/api/v1/learning/sections/{pk}/progress` | position_seconds and/or checkpoint answer index. Returns progress_id (source_id for a course-section quest), position, completed_at and ledger_entry_id. Course detail's nested progress also carries progress_id. Listening position alone is not completion. |
| GET | `/api/v1/learning/sections/{pk}/audio/{mode}` | mode original/explained; authenticated private bytes, optional single Range, 200/206/416. Support Authorization on browser audio requests; do not put JWTs in query strings. |
| POST | `/api/v1/ai/chat` | `{message, consent:true}` plus request key; returns text/model/usage_id. Environment/provider configuration still required. |
| POST | `/api/v1/ai/rag` | `{course_id, question, consent:true}` plus request key; approved scoped citations and provisional text/refusal, never official grades. |
| POST | `/api/v1/ai/transcribe` | Multipart audio + consent=true, request key. Currently PCM WAV only, <=25 MB and <=120 s; no audio URL/stream endpoint. Response text/model/usage_id. Whisper is transcription, not TTS. |
| POST | `/api/v1/learning/sources/{pk}/rights` | Privileged reviewer state approved/revoked and reason. |
| POST | `/api/v1/learning/courses/{pk}/publish` | Privileged reviewer reason; approved current sources required. |
| GET | `/api/v1/learning/explanations` | Scoped privileged pending review queue; never expose drafts to learners. |
| POST | `/api/v1/learning/explanations/{pk}/review` | Privileged decision/reason, optional edited text/citations. |
| POST | `/api/v1/learning/sections/{pk}/pipeline` | Privileged task index/explanation/original_audio/explained_audio and reason; returns job_id/state (202), not completed output. No public job-status endpoint is published. |
| GET | `/api/v1/learning/courses/{pk}/costs` | Privileged measured generation cost/unknown records; not verified total operating cost. |
| GET | `/api/materials/` | Legacy verified materials search; existing shape retained. |
| GET | `/api/materials/user/` | Owned uploaded material history. |
| POST | `/api/materials/upload/` | Existing multipart material upload; no automatic RAG rights clearance or approved new contribution bonus. |
| POST | `/api/aiassistant/lumora-chat/` | Legacy `{prompt, conversation_history?, course_id?}`; retains response/file_context. Shared gateway/RAG adapters apply under courses_audio; optional grounded responses add citations/provisional. Legacy rate/shape behavior otherwise remains separately reviewed. |

Current-source revocation/version changes invalidate old retrieval/audio. Render only approved course explanations; RAG chat remains provisional. Audio is cached per approved version and reads do not generate new provider work. Resume listening using owned server position and authorized range requests. Groq registry/quotas, local embedding runtime, PostgreSQL/vector compatibility and an approved TTS adapter/voice are not operationally verified. No paid Gemini service is required.

## Three.js world events and explicit integration gaps

| Method | Path | Input / client contract |
| --- | --- | --- |
| GET | `/api/core/locations/` | Existing active campus location catalogue; not live student tracking or POI reward proof. |
| POST | `/api/analytics/track/` | Authenticated legacy `{action, metadata}`; client events only. Use existing actions such as map_view/pdf_view/news_view/event_view/course_view/ai_chat. Coordinates/position keys are stripped; no XP or official completion comes from this call. |
| GET | `/api/v1/feed` | Owned snapshot/status; do not treat exposure as opening/reading. |
| POST | `/api/v1/feed/{key}/interaction` | Explicit seen/opened/paused/skipped/clicked after owned exposure, with idempotency header. |
| GET | `/api/v1/notifications` | Owned authoritative inbox; push is a hint, not source of truth. |
| POST | `/api/v1/notifications/{pk}/read` | Explicit owned read with idempotency header. |
| POST | `/api/v1/devices/push-token` | Existing protected device registration; confirm OneSignal external-ID binding with Javin. |

Server facts (onboarding, quest claims, submitted practice, leaderboard views, explicit feed interactions and notification delivery) come from the approved backend event registry; clients cannot impersonate those names. Avatar schema/persistence, world/POI interaction proofs, real-time presence/heartbeat/rooms protocol, blocking visibility in the world and cross-client handoff origin/navigation remain Javin-owned integration gaps. There are no invented websocket, avatar, POI-reward or world-completion routes in this inventory.

Before launch, review the existing legacy materials/generic-question surfaces separately: materials lists are not university-scoped in their current querysets and include uploader email; api.QuestionSerializer includes answer. They are not the tenant-safe v1 learning/question-bank contract. Do not expose these payloads as public student profiles or official competition keys. Preserve existing clients while agreeing privacy minimization, permissions and migration with Javin. Complete Flutter/Three.js request/response mapping, authenticated audio transport/CORS, feature-off UI, accessibility, beta and both-client golden paths on isolated staging; none is claimed complete here.
