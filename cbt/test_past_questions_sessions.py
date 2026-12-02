"""Synthetic session fixtures; no scoring/attempt policies are seeded."""
from datetime import timedelta
from unittest import mock, skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
import random

from django.core.cache import cache
from django.db import close_old_connections, connection
from django.db.models.deletion import ProtectedError
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.account_state import set_account_state, SUSPENDED
from accounts.models import UserProfile
from common.models import AuditLog
from core.models import Course, Department, Faculty, Level, University
from xp.tests.helpers import make_admin, make_student
from .models import Answer, Exam, ExamQuestion, ExamSession, Option, PastQuestionsSession, Question
from .past_questions_services import save_answer, start_session


class SessionFixture(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.student = make_student("session-student")
        self.peer = make_student("session-peer")
        self.admin = make_admin("session-admin")
        self.university = University.objects.create(name="Synthetic University", code="session-u")
        faculty = Faculty.objects.create(name="Synthetic Faculty", university=self.university)
        self.department = Department.objects.create(name="Synthetic Department", faculty=faculty)
        level = Level.objects.create(name="Synthetic Level", department=self.department)
        self.course = Course.objects.create(code="SYN101", title="Synthetic course", level=level)
        for user in (self.student, self.peer):
            UserProfile.objects.filter(user=user).update(department=self.department, faculty=faculty)
        self.exam = Exam.objects.create(title="Synthetic published bank", course=self.course, is_published=True)
        self.questions = [self.question(i) for i in range(8)]
        self.config = {"mode": "practice", "format": "objective", "topic": "Synthetic topic", "course_id": self.course.pk, "question_count": 4}
        self.client = APIClient()
        self.client.force_authenticate(self.student)
        self.url = "/api/v1/past-questions/sessions"

    def question(self, i, **changes):
        data = {"text": f"Synthetic question {i}", "qtype": "mcq", "marks": "2.00", "topic": "Synthetic topic", "difficulty": "Synthetic label", "rights_status": "cleared", "explanation": "PRIVATE_EXPLANATION", "marking_guide": "PRIVATE_GUIDE"}
        data.update(changes)
        q = Question.objects.create(**data)
        Option.objects.create(question=q, text="Choice A", is_correct=True)
        Option.objects.create(question=q, text="Choice B", is_correct=False)
        ExamQuestion.objects.create(exam=self.exam, question=q)
        return q

    def start(self, changes=None, key="synthetic-start"):
        return self.client.post(self.url, {**self.config, **(changes or {})}, format="json", HTTP_IDEMPOTENCY_KEY=key)

    def detail_url(self, response):
        return f"{self.url}/{response.data['id']}"

    def answer(self, response, selected, question=None, key="synthetic-answer"):
        question = question or response.data["questions"][0]["id"]
        return self.client.put(f"{self.detail_url(response)}/answers/{question}", {"selected_option_ids": selected}, format="json", HTTP_IDEMPOTENCY_KEY=key)

    def assert_private(self, data):
        encoded = json.dumps(data, default=str)
        for name in ["correct_option_ids", "is_correct", "PRIVATE_EXPLANATION", "PRIVATE_GUIDE", '"seed"', '"snapshot"']:
            self.assertNotIn(name, encoded)


class PastQuestionsSessionTests(SessionFixture):
    def test_create_filters_unique_questions_and_never_exposes_keys(self):
        response = self.start({"difficulty": "Synthetic label"})
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(len(response.data["questions"]), 4)
        self.assertEqual(len({q["id"] for q in response.data["questions"]}), 4)
        self.assert_private(response.data)
        session = PastQuestionsSession.objects.get()
        self.assertIsNone(session.deadline)
        self.assertEqual(len(session.seed), 64)
        self.assertEqual(session.answers.count(), 4)
        self.assertFalse(ExamSession.objects.exists())
        self.assert_private(list(AuditLog.objects.filter(action__startswith="past_questions.").values("before", "after")))

    def test_creation_replays_and_conflicts_without_extra_sessions(self):
        first, again = self.start(), self.start()
        self.assertEqual(first.data, again.data)
        self.assertEqual(again["Idempotent-Replayed"], "true")
        self.assertEqual(self.start({"question_count": 2}).status_code, 409)
        self.assertEqual(PastQuestionsSession.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="past_questions.start").count(), 1)

    def test_server_clock_and_strict_deadline_boundary(self):
        now = timezone.now()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=now):
            response = self.start({"time_limit_seconds": 60})
        session = PastQuestionsSession.objects.get()
        self.assertEqual(session.deadline, now + timedelta(seconds=60))
        option = response.data["questions"][0]["options"][0]["id"]
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline - timedelta(microseconds=1)):
            self.assertEqual(self.answer(response, [option]).status_code, 200)
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline):
            self.assertEqual(self.answer(response, [], key="late").status_code, 409)
        self.assertEqual(session.answers.first().selected_option_ids, [option])

    def test_resume_preserves_question_options_and_key_after_bank_edit(self):
        response = self.start()
        qid = response.data["questions"][0]["id"]
        Question.objects.filter(pk=qid).update(text="Revised", explanation="Revised", rights_status="restricted")
        Option.objects.filter(question_id=qid).update(text="Revised", is_correct=False)
        resumed = self.client.get(self.detail_url(response))
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(resumed.data, response.data)
        self.assert_private(resumed.data)
        self.assertTrue(Answer.objects.filter(question_id=qid).first().snapshot["correct_option_ids"])

    def test_answer_records_the_server_time_that_passed_the_deadline_check(self):
        response = self.start({"time_limit_seconds": 60})
        session = PastQuestionsSession.objects.get()
        question = response.data["questions"][0]
        accepted_at = session.deadline - timedelta(microseconds=1)
        with mock.patch("cbt.past_questions_services.timezone.now", side_effect=[accepted_at, session.deadline + timedelta(seconds=1)]):
            answer = save_answer(student=self.student, session_id=session.pk, question_id=question["id"], data={"selected_option_ids": [question["options"][0]["id"]]})
        self.assertEqual(answer.answered_at, accepted_at)

    def test_saved_selection_can_be_replaced_cleared_and_replayed(self):
        response = self.start()
        options = response.data["questions"][0]["options"]
        first = self.answer(response, [options[0]["id"]])
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.answer(response, [options[0]["id"]])["Idempotent-Replayed"], "true")
        self.assertEqual(self.answer(response, [options[1]["id"]]).status_code, 409)
        self.assertEqual(self.answer(response, [options[1]["id"]], key="replace").status_code, 200)
        self.assertEqual(self.answer(response, [], key="clear").status_code, 200)
        self.assertEqual(self.client.get(self.detail_url(response)).data["questions"][0]["selected_option_ids"], [])
        self.assertEqual(AuditLog.objects.filter(action="past_questions.answer").count(), 3)

    def test_foreign_question_options_duplicates_and_multi_single_are_rejected(self):
        response = self.start()
        q = response.data["questions"][0]
        foreign_option = response.data["questions"][1]["options"][0]["id"]
        option = q["options"][0]["id"]
        for i, selection in enumerate([[foreign_option], [option, option], [o["id"] for o in q["options"]], [True], [1.5], ["bad"]]):
            with self.subTest(selection=selection):
                self.assertEqual(self.answer(response, selection, key=f"bad-{i}").status_code, 400)
        missing = Question.objects.exclude(pk__in=[q["id"] for q in response.data["questions"]]).first()
        self.assertEqual(self.answer(response, [], question=missing.pk).status_code, 404)
        self.assertFalse(Answer.objects.exclude(selected_option_ids=[]).exists())

    def test_configuration_rejects_unsupported_modes_types_counts_and_authority(self):
        for i, changes in enumerate([{"mode": "competitive"}, {"format": "theory"}, {"format": "mixed"}, {"question_count": 0}, {"question_count": 9}, {"question_count": 1001}, {"time_limit_seconds": 0}, {"time_limit_seconds": -1}, {"score": 100}, {"seed": "chosen"}, {"question_ids": [1]}, {"status": "submitted"}, {"difficulty": "missing"}]):
            with self.subTest(changes=changes):
                self.assertEqual(self.start(changes, key=f"invalid-{i}").status_code, 400)
        self.assertFalse(PastQuestionsSession.objects.exists())
        self.assertFalse(Answer.objects.exists())

    def test_topic_only_and_course_only_configuration(self):
        for i, field in enumerate(["topic", "course_id"]):
            config = self.config.copy()
            config.pop(field)
            response = self.client.post(self.url, config, format="json", HTTP_IDEMPOTENCY_KEY=f"one-filter-{i}")
            self.assertEqual(response.status_code, 201, response.data)
        config.pop("course_id", None)
        config.pop("topic", None)
        self.assertEqual(self.client.post(self.url, config, format="json", HTTP_IDEMPOTENCY_KEY="no-filter").status_code, 400)

    def test_only_cleared_published_valid_objective_questions_are_eligible(self):
        for q in self.questions:
            q.rights_status = "unreviewed"
            q.save()
        self.question("theory", qtype="text")
        self.question("unreviewed", rights_status="unreviewed")
        self.question("restricted", rights_status="restricted")
        malformed = self.question("bad")
        malformed.options.update(is_correct=False)
        self.assertEqual(self.start({"question_count": 1}).status_code, 400)
        self.question("good")
        self.exam.is_published = False
        self.exam.save()
        self.assertEqual(self.start({"question_count": 1}).status_code, 400)
        self.assertFalse(PastQuestionsSession.objects.exists())

    def test_foreign_university_and_unpublished_course_join_cannot_leak(self):
        foreign_u = University.objects.create(name="Foreign", code="session-foreign")
        foreign_f = Faculty.objects.create(name="Foreign", university=foreign_u)
        foreign_d = Department.objects.create(name="Foreign", faculty=foreign_f)
        foreign_l = Level.objects.create(name="Foreign", department=foreign_d)
        foreign_c = Course.objects.create(code="FOREIGN", title="Foreign", level=foreign_l)
        foreign_exam = Exam.objects.create(title="Foreign", course=foreign_c, is_published=True)
        # A shared question must not join an own-university exam to a foreign course.
        ExamQuestion.objects.create(exam=foreign_exam, question=self.questions[0])
        self.assertEqual(self.start({"course_id": foreign_c.pk, "question_count": 1}).status_code, 400)
        hidden_c = Course.objects.create(code="HIDDEN", title="Hidden", level=self.course.level)
        hidden_exam = Exam.objects.create(title="Hidden", course=hidden_c, is_published=False)
        ExamQuestion.objects.create(exam=hidden_exam, question=self.questions[0])
        self.assertEqual(self.start({"course_id": hidden_c.pk, "question_count": 1}).status_code, 400)

    def test_ownership_pagination_and_authentication(self):
        response = self.start()
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(self.detail_url(response)).status_code, 404)
        self.assertEqual(self.answer(response, []).status_code, 404)
        self.assertEqual(self.client.get(self.url).data["results"], [])
        self.client.force_authenticate(self.student)
        listed = self.client.get(self.url + "?page_size=1")
        self.assertEqual(len(listed.data["results"]), 1)
        self.assert_private(listed.data)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.detail_url(response)).status_code, 401)
        self.assertEqual(self.start().status_code, 401)

    def test_suspension_blocks_reads_and_writes(self):
        response = self.start()
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic suspension")
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.get(self.detail_url(response)).status_code, 403)
        self.assertEqual(self.answer(response, []).status_code, 403)
        self.assertEqual(self.start(key="suspended").status_code, 403)

    def test_incomplete_profile_and_missing_idempotency_fail_safely(self):
        self.assertEqual(self.client.post(self.url, self.config, format="json").status_code, 400)
        UserProfile.objects.filter(user=self.student).update(department=None, faculty=None)
        self.assertEqual(self.start().status_code, 400)
        self.assertFalse(PastQuestionsSession.objects.exists())

    def test_private_seeds_are_independent_and_issued_order_persists(self):
        one = start_session(student=self.student, config={**self.config, "question_count": 8})
        two = start_session(student=self.peer, config={**self.config, "question_count": 8})
        self.assertNotEqual(one.seed, two.seed)
        self.assertEqual(list(one.answers.values_list("position", flat=True)), list(range(1, 9)))
        for session in (one, two):
            expected = [q.pk for q in self.questions]
            random.Random(session.seed).shuffle(expected)
            self.assertEqual(list(session.answers.values_list("question_id", flat=True)), expected)

    def test_failed_issue_rolls_back_and_history_protects_question(self):
        with mock.patch("cbt.past_questions_services.Answer.objects.bulk_create", side_effect=RuntimeError("synthetic failure")):
            with self.assertRaises(RuntimeError):
                start_session(student=self.student, config=self.config)
        self.assertFalse(PastQuestionsSession.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action="past_questions.start").exists())
        response = self.start()
        with self.assertRaises(ProtectedError):
            Question.objects.get(pk=response.data["questions"][0]["id"]).delete()

    def test_submitted_session_and_unknown_fields_cannot_be_written(self):
        response = self.start()
        url = f"{self.detail_url(response)}/answers/{response.data['questions'][0]['id']}"
        self.assertEqual(self.client.put(url, {"selected_option_ids": [], "is_correct": True}, format="json", HTTP_IDEMPOTENCY_KEY="authority").status_code, 400)
        PastQuestionsSession.objects.update(status="submitted")
        self.assertEqual(self.answer(response, []).status_code, 409)

    def test_multi_choice_and_duplicate_bank_links_do_not_duplicate_issued_questions(self):
        Question.objects.all().update(qtype="multi")
        Option.objects.all().update(is_correct=True)
        ExamQuestion.objects.create(exam=self.exam, question=self.questions[0])
        response = self.start({"question_count": 8})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(len({q["id"] for q in response.data["questions"]}), 8)
        ids = [o["id"] for o in response.data["questions"][0]["options"]]
        self.assertEqual(self.answer(response, ids).status_code, 200)


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL unique-index/row locking")
class ConcurrentSessionStartTests(TransactionTestCase):
    def test_parallel_start_and_submission_issue_and_award_once(self):
        cache.clear()
        self.addCleanup(cache.clear)
        user = make_student("concurrent-session")
        university = University.objects.create(name="Synthetic", code="concurrent-session")
        faculty = Faculty.objects.create(name="Synthetic", university=university)
        department = Department.objects.create(name="Synthetic", faculty=faculty)
        UserProfile.objects.filter(user=user).update(department=department, faculty=faculty)
        level = Level.objects.create(name="Synthetic", department=department)
        course = Course.objects.create(code="SYN", title="Synthetic", level=level)
        exam = Exam.objects.create(title="Synthetic", course=course, is_published=True)
        question = Question.objects.create(text="Synthetic?", rights_status="cleared")
        Option.objects.create(question=question, text="A", is_correct=True)
        Option.objects.create(question=question, text="B")
        ExamQuestion.objects.create(exam=exam, question=question)
        barrier = Barrier(2)

        def start():
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user)
                barrier.wait(timeout=15)
                response = client.post("/api/v1/past-questions/sessions", {"mode": "practice", "format": "objective", "course_id": course.pk, "question_count": 1}, format="json", HTTP_IDEMPOTENCY_KEY="parallel-synthetic-start")
                return response.status_code, str(response.data.get("id"))
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(start) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual([status for status, _ in results], [201, 201])
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(PastQuestionsSession.objects.count(), 1)
        self.assertEqual(Answer.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="past_questions.start").count(), 1)
        session = PastQuestionsSession.objects.get()
        save_answer(student=user, session_id=session.pk, question_id=question.pk, data={"selected_option_ids": [question.options.get(is_correct=True).pk]})
        barrier = Barrier(2)

        def submit(key):
            close_old_connections()
            try:
                client = APIClient()
                client.force_authenticate(user)
                barrier.wait(timeout=15)
                response = client.post(f"/api/v1/past-questions/sessions/{session.pk}/submit", {}, format="json", HTTP_IDEMPOTENCY_KEY=key)
                return response.status_code, response.data.get("result")
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(submit, f"parallel-submission-{i}") for i in range(2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual([status for status, _ in results], [200, 200])
        self.assertEqual(results[0][1], results[1][1])
        from xp.models import XPLedgerEntry
        self.assertEqual(XPLedgerEntry.objects.filter(user=user, reason_code="past_questions_practice").count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="past_questions.submit").count(), 1)


class TopicDiscoveryTests(SessionFixture):
    url_topics = "/api/v1/past-questions/topics"

    def test_labels_are_unique_paginated_and_private(self):
        self.question(90, topic="Another topic")
        self.question(91, topic="   ")
        first = self.client.get(self.url_topics, {"page_size": 1})
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.data["results"], [{"topic": "Another topic"}])
        second = self.client.get(self.url_topics, {"page_size": 1, "cursor": first.data["next_cursor"]})
        self.assertEqual(second.data["results"], [{"topic": "Synthetic topic"}])
        self.assertIsNone(second.data["next_cursor"])
        self.assert_private(first.data)

    def test_publication_rights_and_course_join_are_enforced(self):
        self.question(90, topic="Restricted", rights_status="restricted")
        self.question(91, topic="Theory", qtype="text")
        hidden = Exam.objects.create(title="Hidden", course=self.course, is_published=False)
        question = Question.objects.create(text="Hidden", topic="Hidden", rights_status="cleared")
        ExamQuestion.objects.create(exam=hidden, question=question)
        self.assertEqual(self.client.get(self.url_topics).data["results"], [{"topic": "Synthetic topic"}])
        self.assertEqual(self.client.get(self.url_topics, {"course_id": 999999}).data["results"], [])
        self.assertEqual(self.client.get(self.url_topics, {"course_id": "bad"}).status_code, 400)
        self.exam.is_published = False
        self.exam.save()
        self.assertEqual(self.client.get(self.url_topics, {"course_id": self.course.pk}).data["results"], [])

    def test_foreign_university_and_account_boundaries(self):
        other = University.objects.create(name="Other", code="topic-other")
        other_faculty = Faculty.objects.create(name="Other faculty", university=other)
        UserProfile.objects.filter(user=self.student).update(department=None, faculty=other_faculty)
        self.assertEqual(self.client.get(self.url_topics).data["results"], [])
        UserProfile.objects.filter(user=self.student).update(faculty=None)
        self.assertEqual(self.client.get(self.url_topics).status_code, 400)
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic suspension")
        self.assertEqual(self.client.get(self.url_topics).status_code, 403)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.url_topics).status_code, 401)
