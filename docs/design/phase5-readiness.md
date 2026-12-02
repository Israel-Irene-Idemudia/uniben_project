# Phase 5 readiness - backend read-only map

Historical mapping below predates the new session milestones. Current status, policy gates and the Phase 6 review boundary are in phase6-handoff.md; legacy preservation and restored-copy inventory steps are in past-questions-migration.md. New sessions, practice/competitive results, topic performance and UUID quest proofs now exist locally, without converting either legacy bank or old attempts.

Current phase specification: docs/skholar-claude-pack/docs/phases/phase-05-past-questions.md. No legacy data conversion or new competitive feature has run. Phase 5.2 additive bank authoring is now implemented below.

Two existing banks must be preserved separately:

- cbt: Exam -> core.Course, Question -> Option, ExamQuestion linking, ExamSession (owned student, server-issued token, started/submitted timestamps, score/status and answers_json), plus DebaterQuestion. Legacy routes: /api/cbt/courses/{course_id}/exams/, my-courses/, {exam_id}/start/, sessions/{token}/autosave/ and submit/.
- api: its own Course and Question (options JSON and answer text). Routers expose /api/courses, /api/questions and course questions/submit actions. Do not merge this bank with core.Course/cbt questions by label alone.

The cbt taking serializer hides is_correct; its review serializer includes it after submission. api.QuestionSerializer explicitly includes answer and its read endpoints use IsAuthenticatedOrReadOnly. That existing contract is unsuitable for a new competitive pre-submit payload. It must be mapped with Flutter/Javin and isolated from the new competitive API; it was not silently changed in Phase 4.

Legacy cbt submission invokes grade_session on owned records, but the submit path does not enforce a new immutable official competitive deadline/result. Phase 5 must enforce server timing, immutable finalisation, question ownership/selection, replay protection and the intended attempt policies before calling results competitive. The Phase 4 quest bridge validates persisted owned, published-target session completion; it does not certify the legacy flow as anti-cheat hardened. Register the new Past Questions validator when the Phase 5 source model exists.

First next actions: finish 5.1 with Flutter route confirmation and a non-destructive migration map; then additive bank metadata/rights fields, dedicated practice/competitive session and answers, marking/tournament/quarantine/performance contracts. No local or production row counts were read here and no import/flush/reset scripts ran. Production rehearsal/counts and reviewer sign-off remain prerequisites for migration.

D-14 exception is established by current project rules: legacy cbt names/routes remain for compatibility; new names say Past Questions. D-7 theory workflow is unresolved; the phase spec keeps theory off until decided. D-18 categories are approved; weights, caps and proposed policies remain unresolved. Repeat/group/correction policies remain deferred as recorded in DECISIONS.md.

## Phase 5.2 implemented boundary

Additive cbt.Question fields: topic, free-form difficulty, source_reference, rights_status (unreviewed by default), explanation and reserved marking_guide. No taxonomy, rights clearance or numeric scoring policy is inferred. The additive migration alters no existing question content or attempt history.

Admin editing requires an audit reason. Rights review requires its own permission. CSV imports require staff question/option authoring permissions, explicit marks, objective type, options and zero-based correct_indices. Optional metadata: topic, difficulty, source_reference, explanation. Imports validate every row before atomic insertion, preserve existing questions and never link or publish imported questions. Technical batch bounds are 2 MiB and 1000 rows. Reusing an import key with identical bytes replays existing IDs; different content conflicts; a new key explicitly appends a new batch. No fuzzy merge or deduplication policy is invented. Audit stores content hashes/counts rather than raw questions or answers; uploaded CSVs are not saved.

Existing taking serializers continue hiding answer flags and also omit explanations/marking guides. Existing public legacy api.Question answer exposure remains a separately documented migration risk; no competitive route uses that serializer. Theory remains off for imports. No new student session API is included in this checkpoint. Phase 5.3 server-selected sessions and answers are next; production row counts, Flutter contract confirmation and migration rehearsal remain outstanding.
