"""Synthetic competitive timings/marks; no business reward or attempt rules."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest import mock, skipUnless

from django.core.cache import cache
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.account_state import ACTIVE, SUSPENDED, set_account_state
from accounts.models import UserProfile
from common.models import AuditLog, IdempotencyKey
from common.throttling import V1RateThrottle
from core.models import Course, Department, Faculty, Level, University
from xp.models import XPLedgerEntry
from xp.tests.helpers import make_student
from .models import Answer, Exam, ExamQuestion, Option, PastQuestionsSession, Question
from .past_questions_competitive import submit_competitive
from .past_questions_services import save_answer
from .test_past_questions_sessions import SessionFixture


class CompetitiveTests(SessionFixture):
    def setUp(self):
        super().setUp()
        self.config.update(mode="competitive", time_limit_seconds=300)

    def submit(self, response, key="synthetic-official-submit", data=None):
        return self.client.post(self.detail_url(response) + "/submit", {} if data is None else data, format="json", HTTP_IDEMPOTENCY_KEY=key)

    def fill(self, response, count=None, correct=True):
        answers = list(Answer.objects.filter(session_id=response.data["id"]))
        for index, answer in enumerate(answers if count is None else answers[:count]):
            ids = answer.snapshot["correct_option_ids"] if correct else [next(o["id"] for o in answer.snapshot["options"] if o["id"] not in answer.snapshot["correct_option_ids"])]
            self.assertEqual(self.answer(response, ids, question=answer.question_id, key=f"fill-{index}").status_code, 200)

    def test_explicit_limit_required_and_client_cannot_set_authority(self):
        config = self.config.copy()
        config.pop("time_limit_seconds")
        self.assertEqual(self.client.post(self.url, config, format="json", HTTP_IDEMPOTENCY_KEY="missing-limit").status_code, 400)
        for i, change in enumerate([{"time_limit_seconds": 0}, {"time_limit_seconds": -1}, {"deadline": "2099-01-01"}, {"started_at": "2099-01-01"}, {"score": 99}, {"seed": "chosen"}, {"format": "theory"}]):
            self.assertEqual(self.start(change, key=f"invalid-{i}").status_code, 400)
        self.assertFalse(PastQuestionsSession.objects.exists())

    def test_server_issues_timed_private_snapshot_and_resumes_unchanged(self):
        now = timezone.now()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=now):
            response = self.start()
        self.assertEqual(response.status_code, 201, response.data)
        session = PastQuestionsSession.objects.get()
        self.assertEqual(session.started_at, now)
        self.assertEqual(session.deadline, now + timedelta(seconds=300))
        self.assertEqual(self.client.get(self.detail_url(response)).data, response.data)
        self.assert_private(response.data)
        self.assert_private(self.client.get(self.url).data)
        self.assertEqual(len({q["id"] for q in response.data["questions"]}), 4)

    def test_official_score_uses_authored_marks_with_wrong_and_unanswered_questions(self):
        response = self.start({"question_count": 8})
        self.fill(response, count=4)
        answers = list(Answer.objects.filter(session_id=response.data["id"]))
        for i, answer in enumerate(answers[4:6]):
            wrong = next(o["id"] for o in answer.snapshot["options"] if o["id"] not in answer.snapshot["correct_option_ids"])
            self.assertEqual(self.answer(response, [wrong], question=answer.question_id, key=f"wrong-{i}").status_code, 200)
        result = self.submit(response)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["result"], {"correct_count": 4, "answered_count": 6, "total_questions": 8, "score": "8.00", "max_score": "16.00", "is_official": True, "xp": {"status": "eligibility_pending", "entry_id": None, "amount": 0}})
        self.assert_private(result.data)
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_zero_or_empty_timely_results_are_recorded_without_practice_xp(self):
        response = self.start()
        self.fill(response, correct=False)
        result = self.submit(response).data["result"]
        self.assertEqual(result["score"], "0")
        self.assertTrue(result["is_official"])
        empty = self.start(key="empty-competitive")
        result = self.submit(empty).data["result"]
        self.assertEqual(result["answered_count"], 0)
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_no_practice_key_release_before_or_after_official_submission(self):
        response = self.start()
        self.fill(response)
        check_url = f"{self.detail_url(response)}/answers/{response.data['questions'][0]['id']}/check"
        for i in range(2):
            checked = self.client.post(check_url, {}, format="json", HTTP_IDEMPOTENCY_KEY=f"check-{i}")
            self.assertEqual(checked.status_code, 409)
            self.assert_private(checked.data)
            self.assertEqual(self.client.get(self.detail_url(response) + "/review").status_code, 409)
            self.assert_private(self.client.get(self.detail_url(response)).data)
            self.submit(response)

    def test_retries_different_keys_and_retries_after_deadline_preserve_result(self):
        response = self.start()
        self.fill(response)
        first = self.submit(response)
        self.assertEqual(self.submit(response).data, first.data)
        self.assertEqual(self.submit(response)["Idempotent-Replayed"], "true")
        self.assertEqual(self.submit(response, key="different-key").data, first.data)
        session = PastQuestionsSession.objects.get()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline):
            self.assertEqual(self.submit(response, key="after-deadline").data, first.data)
            self.assertEqual(self.client.get(self.detail_url(response)).data["status"], "submitted")
        self.assertEqual(AuditLog.objects.filter(action="past_questions.competitive_submit").count(), 1)
        self.assertFalse(AuditLog.objects.filter(action="past_questions.expire").exists())
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_answer_at_deadline_expires_once_and_persists_409_transition(self):
        response = self.start()
        session = PastQuestionsSession.objects.get()
        option = response.data["questions"][0]["options"][0]["id"]
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline):
            for _ in range(2):
                result = self.answer(response, [option])
                self.assertEqual(result.status_code, 409)
                self.assertEqual(result.data["code"], "conflict")
        session.refresh_from_db()
        self.assertEqual(session.status, "expired")
        self.assertEqual(session.result, {})
        self.assertIsNone(session.submitted_at)
        self.assertFalse(session.answers.exclude(selected_option_ids=[]).exists())
        self.assertEqual(AuditLog.objects.filter(action="past_questions.expire").count(), 1)
        self.assertFalse(IdempotencyKey.objects.filter(key="synthetic-answer").exists())
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.started_at):
            self.assertEqual(self.submit(response).status_code, 409)

    def test_late_submission_does_not_create_official_result_even_with_all_saved(self):
        response = self.start()
        self.fill(response)
        session = PastQuestionsSession.objects.get()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline):
            self.assertEqual(self.submit(response).status_code, 409)
        session.refresh_from_db()
        self.assertEqual(session.status, "expired")
        self.assertEqual(session.result, {})
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_just_before_deadline_submission_is_accepted_and_then_locked(self):
        response = self.start()
        self.fill(response)
        session = PastQuestionsSession.objects.get()
        accepted_at = session.deadline - timedelta(microseconds=1)
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=accepted_at):
            result = self.submit(response)
        self.assertEqual(result.status_code, 200)
        session.refresh_from_db()
        self.assertEqual(session.submitted_at, accepted_at)
        self.assertEqual(self.answer(response, [], key="closed-answer").status_code, 409)
        self.assertEqual(self.submit(response).data, result.data)

    def test_future_start_cannot_be_used_for_answers_or_submission(self):
        response = self.start()
        session = PastQuestionsSession.objects.get()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.started_at - timedelta(seconds=1)):
            self.assertEqual(self.answer(response, []).status_code, 409)
            self.assertEqual(self.submit(response).status_code, 409)
        session.refresh_from_db()
        self.assertEqual(session.status, "in_progress")

    def test_bank_edits_do_not_change_official_key_or_marks(self):
        response = self.start()
        self.fill(response)
        Question.objects.update(text="Revised", marks="99.00", explanation="Revised")
        Option.objects.update(is_correct=False)
        result = self.submit(response).data["result"]
        self.assertEqual(result["score"], "8.00")
        self.assertEqual(result["max_score"], "8.00")
        self.assert_private(self.client.get(self.detail_url(response)).data)

    def test_multi_choice_reuses_exact_set_scoring(self):
        Question.objects.update(qtype="multi")
        Option.objects.update(is_correct=True)
        response = self.start({"question_count": 2})
        answers = list(Answer.objects.filter(session_id=response.data["id"]))
        self.answer(response, answers[0].snapshot["correct_option_ids"], question=answers[0].question_id)
        self.answer(response, answers[1].snapshot["correct_option_ids"][:1], question=answers[1].question_id)
        result = self.submit(response).data["result"]
        self.assertEqual(result["correct_count"], 1)
        self.assertEqual(result["score"], "2.00")

    def test_foreign_anonymous_suspended_and_inactive_requests_are_denied(self):
        response = self.start()
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(self.detail_url(response)).status_code, 404)
        self.assertEqual(self.answer(response, []).status_code, 404)
        self.assertEqual(self.submit(response).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.start().status_code, 401)
        self.assertEqual(self.submit(response).status_code, 401)
        self.client.force_authenticate(self.student)
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic suspension")
        self.assertEqual(self.submit(response).status_code, 403)
        self.assertEqual(self.answer(response, []).status_code, 403)
        self.assertEqual(self.client.get(self.detail_url(response)).status_code, 403)
        set_account_state(self.student, ACTIVE, actor=self.admin, reason="Synthetic reinstatement")
        self.student.is_active = False
        self.student.save(update_fields=["is_active"])
        self.assertEqual(self.submit(response).status_code, 403)
        self.assertEqual(self.start(key="inactive-start").status_code, 403)
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_state_and_result_roll_back_on_audit_failure(self):
        response = self.start()
        self.fill(response)
        with mock.patch("cbt.past_questions_competitive.log_audit", side_effect=RuntimeError("Synthetic failure")):
            with self.assertRaises(RuntimeError):
                submit_competitive(student=self.student, session_id=response.data["id"], data={})
        session = PastQuestionsSession.objects.get()
        self.assertEqual(session.status, "in_progress")
        self.assertEqual(session.result, {})
        self.assertIsNone(session.submitted_at)

    def test_client_scores_answers_and_corrupt_saved_records_cannot_finalize(self):
        response = self.start()
        self.assertEqual(self.submit(response, data={"score": 500, "selected_option_ids": []}).status_code, 400)
        self.fill(response)
        session = PastQuestionsSession.objects.get()
        answer = session.answers.first()
        answer.answered_at = session.deadline
        answer.save()
        self.assertEqual(self.submit(response).status_code, 409)
        answer.answered_at = session.started_at
        answer.selected_option_ids = [999999]
        answer.save()
        self.assertEqual(self.submit(response).status_code, 409)
        answer.selected_option_ids = []
        answer.save()
        session.config["question_count"] += 1
        session.save()
        self.assertEqual(self.submit(response).status_code, 409)
        self.assertFalse(AuditLog.objects.filter(action="past_questions.competitive_submit").exists())

    def test_effective_expired_history_then_detail_materialises_once(self):
        response = self.start()
        session = PastQuestionsSession.objects.get()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline):
            self.assertEqual(self.client.get(self.url).data["results"][0]["status"], "expired")
            session.refresh_from_db()
            self.assertEqual(session.status, "in_progress")
            for _ in range(2):
                self.assertEqual(self.client.get(self.detail_url(response)).data["status"], "expired")
        session.refresh_from_db()
        self.assertEqual(session.status, "expired")
        self.assertEqual(AuditLog.objects.filter(action="past_questions.expire").count(), 1)

    def test_existing_competitive_throttle_is_separate_from_practice(self):
        with mock.patch.dict(V1RateThrottle.THROTTLE_RATES, {"v1_competitive": "2/min", "v1_default": "10/min"}):
            self.assertEqual(self.start(key="rate-1").status_code, 201)
            self.assertEqual(self.start(key="rate-2").status_code, 201)
            limited = self.start(key="rate-3")
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited.data["code"], "rate_limited")
            self.assertEqual(self.start({"mode": "practice"}, key="practice-separate").status_code, 201)

    def test_owned_reads_and_answer_writes_share_competitive_throttle(self):
        response = self.start()
        cache.clear()
        with mock.patch.dict(V1RateThrottle.THROTTLE_RATES, {"v1_competitive": "2/min"}):
            self.assertEqual(self.client.get(self.detail_url(response)).status_code, 200)
            self.assertEqual(self.answer(response, []).status_code, 200)
            self.assertEqual(self.submit(response).status_code, 429)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL session row locking")
class CompetitiveConcurrencyTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.student = make_student("competitive-concurrency")
        university = University.objects.create(name="Synthetic", code="competitive-pg")
        faculty = Faculty.objects.create(name="Synthetic", university=university)
        department = Department.objects.create(name="Synthetic", faculty=faculty)
        UserProfile.objects.filter(user=self.student).update(department=department, faculty=faculty)
        level = Level.objects.create(name="Synthetic", department=department)
        course = Course.objects.create(code="SYN", title="Synthetic", level=level)
        exam = Exam.objects.create(title="Synthetic", course=course, is_published=True)
        question = Question.objects.create(text="Synthetic?", rights_status="cleared")
        self.correct = Option.objects.create(question=question, text="A", is_correct=True)
        Option.objects.create(question=question, text="B")
        ExamQuestion.objects.create(exam=exam, question=question)
        client = APIClient()
        client.force_authenticate(self.student)
        response = client.post("/api/v1/past-questions/sessions", {"mode": "competitive", "format": "objective", "course_id": course.pk, "question_count": 1, "time_limit_seconds": 300}, format="json", HTTP_IDEMPOTENCY_KEY="synthetic-concurrent-start")
        self.assertEqual(response.status_code, 201)
        self.session = PastQuestionsSession.objects.get()
        self.base_url = f"/api/v1/past-questions/sessions/{self.session.pk}"

    def parallel(self, operations):
        barrier = Barrier(2)

        def run(operation):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(self.student)
                barrier.wait(timeout=15)
                response = operation(client)
                return response.status_code, response.data
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(run, operation) for operation in operations]
            return [future.result(timeout=30) for future in futures]

    def test_parallel_finalisations_store_one_official_result(self):
        save_answer(student=self.student, session_id=self.session.pk, question_id=self.correct.question_id, data={"selected_option_ids": [self.correct.pk]})
        results = self.parallel([
            lambda client: client.post(self.base_url + "/submit", {}, format="json", HTTP_IDEMPOTENCY_KEY="submit-1"),
            lambda client: client.post(self.base_url + "/submit", {}, format="json", HTTP_IDEMPOTENCY_KEY="submit-2"),
        ])
        self.assertEqual([status for status, _ in results], [200, 200])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(AuditLog.objects.filter(action="past_questions.competitive_submit").count(), 1)
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_answer_racing_submission_matches_frozen_result(self):
        results = self.parallel([
            lambda client: client.put(f"{self.base_url}/answers/{self.correct.question_id}", {"selected_option_ids": [self.correct.pk]}, format="json", HTTP_IDEMPOTENCY_KEY="racing-answer"),
            lambda client: client.post(self.base_url + "/submit", {}, format="json", HTTP_IDEMPOTENCY_KEY="racing-submit"),
        ])
        self.assertIn(results[0][0], [200, 409])
        self.assertEqual(results[1][0], 200)
        self.session.refresh_from_db()
        answered = bool(self.session.answers.get().selected_option_ids)
        self.assertEqual(self.session.result["correct_count"], int(answered))
        self.assertEqual(self.session.status, "submitted")
        self.assertEqual(AuditLog.objects.filter(action="past_questions.competitive_submit").count(), 1)
