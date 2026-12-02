"""Approved completion eligibility, with synthetic XP values only in tests."""
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from accounts.account_state import SUSPENDED, set_account_state
from common.models import AuditLog
from xp.models import XPLedgerEntry, XPRule
from .models import Answer, Option, PastQuestionsSession, Question
from .past_questions_practice import submit_practice
from .test_past_questions_sessions import SessionFixture


class PracticeTests(SessionFixture):
    def setUp(self):
        super().setUp()
        # Synthetic reward fixture, never a production policy or seed.
        self.rule = XPRule.objects.get(action_code="past_questions_practice")
        self.rule.amount = 7
        self.rule.daily_cap = 100
        self.rule.diminishing_after = None
        self.rule.is_active = True
        self.rule.save()

    def fill(self, response, correct=True, count=None):
        session = PastQuestionsSession.objects.get(pk=response.data["id"])
        answers = list(session.answers.all())
        for index, answer in enumerate(answers if count is None else answers[:count]):
            correct_ids = answer.snapshot["correct_option_ids"]
            ids = correct_ids if correct else [next(o["id"] for o in answer.snapshot["options"] if o["id"] not in correct_ids)]
            self.assertEqual(self.answer(response, ids, question=answer.question_id, key=f"fill-{index}").status_code, 200)

    def submit(self, response, key="synthetic-submit", data=None):
        return self.client.post(self.detail_url(response) + "/submit", {} if data is None else data, format="json", HTTP_IDEMPOTENCY_KEY=key)

    def review(self, response):
        return self.client.get(self.detail_url(response) + "/review")

    def check(self, response, key="synthetic-check", question=None):
        qid = question or response.data["questions"][0]["id"]
        return self.client.post(f"{self.detail_url(response)}/answers/{qid}/check", {}, format="json", HTTP_IDEMPOTENCY_KEY=key)

    def test_complete_submission_awards_once_and_returns_frozen_review(self):
        response = self.start()
        self.fill(response)
        first = self.submit(response)
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data["result"]["correct_count"], 4)
        self.assertEqual(first.data["result"]["score"], "8.00")
        self.assertEqual(first.data["result"]["xp"]["amount"], 7)
        self.assertEqual(self.submit(response).data, first.data)
        self.assertEqual(self.submit(response, key="another-submit-key").data, first.data)
        entry = XPLedgerEntry.objects.get(reason_code="past_questions_practice")
        self.assertEqual(entry.source_record_id, str(response.data["id"]))
        self.assertEqual(entry.source_feature, "past_questions")
        self.assertEqual(AuditLog.objects.filter(action="past_questions.submit").count(), 1)
        review = self.review(response)
        self.assertEqual(review.status_code, 200)
        self.assertEqual(len(review.data["questions"]), 4)
        self.assertTrue(all(q["feedback"]["is_correct"] for q in review.data["questions"]))
        self.assertEqual(self.answer(response, [], key="after-submit").status_code, 409)
        self.assert_private(self.client.get(self.detail_url(response)).data)

    def test_zero_score_complete_submission_still_earns_existing_rule_xp(self):
        response = self.start()
        self.fill(response, correct=False)
        result = self.submit(response).data["result"]
        self.assertEqual(result["score"], "0")
        self.assertEqual(result["correct_count"], 0)
        self.assertEqual(result["answered_count"], 4)
        self.assertEqual(result["xp"]["amount"], 7)

    def test_incomplete_and_abandoned_sessions_do_not_award_but_review_every_question(self):
        response = self.start()
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())
        self.fill(response, count=1)
        result = self.submit(response).data["result"]
        self.assertEqual(result["answered_count"], 1)
        self.assertEqual(result["xp"]["status"], "ineligible")
        reviewed = self.review(response).data["questions"]
        self.assertEqual(len(reviewed), 4)
        self.assertEqual(sum(not q["selected_option_ids"] for q in reviewed), 3)
        self.assertTrue(all(q["feedback"]["explanation"] == "PRIVATE_EXPLANATION" for q in reviewed))
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())
        empty = self.start(key="empty-session")
        self.assertEqual(self.submit(empty).data["result"]["xp"]["status"], "ineligible")

    def test_expired_incomplete_attempt_retains_results_without_award(self):
        response = self.start({"time_limit_seconds": 60})
        self.fill(response, count=1)
        session = PastQuestionsSession.objects.get()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline):
            self.assertEqual(self.answer(response, [], key="expired-answer").status_code, 409)
            self.assertEqual(self.check(response).status_code, 409)
            submitted = self.submit(response)
        self.assertEqual(submitted.status_code, 200)
        self.assertEqual(submitted.data["result"]["xp"]["status"], "ineligible")
        self.assertEqual(self.review(response).status_code, 200)
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())

    def test_fully_saved_before_deadline_can_finalise_after_it_without_late_answers(self):
        response = self.start({"time_limit_seconds": 60})
        self.fill(response)
        session = PastQuestionsSession.objects.get()
        with mock.patch("cbt.past_questions_services.timezone.now", return_value=session.deadline):
            self.assertEqual(self.submit(response).data["result"]["xp"]["amount"], 7)

    def test_repeated_complete_sessions_respect_existing_caps(self):
        self.rule.daily_cap = 10
        self.rule.save()
        amounts = []
        for i in range(3):
            response = self.start({"question_count": 1}, key=f"capped-{i}")
            self.fill(response, correct=False)
            result = self.submit(response).data["result"]
            amounts.append(result["xp"]["amount"])
        self.assertEqual(amounts, [7, 3, 0])
        self.assertEqual(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").count(), 3)
        self.assertEqual(result["xp"]["status"], "capped")

    def test_feedback_requires_explicit_answer_submission_and_is_practice_only(self):
        response = self.start()
        self.assertEqual(self.review(response).status_code, 409)
        self.assertEqual(self.check(response).status_code, 400)
        self.fill(response, count=1)
        feedback = self.check(response)
        self.assertEqual(feedback.status_code, 200)
        self.assertTrue(feedback.data["is_correct"])
        self.assertEqual(feedback.data["explanation"], "PRIVATE_EXPLANATION")
        self.assertEqual(self.check(response).data, feedback.data)
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())
        self.assert_private(self.client.get(self.detail_url(response)).data)
        PastQuestionsSession.objects.update(mode="competitive", deadline=timezone.now() + timedelta(minutes=5))
        self.assertEqual(self.check(response, key="competitive-check").status_code, 409)
        competitive = self.submit(response)
        self.assertEqual(competitive.status_code, 200)
        self.assertTrue(competitive.data["result"]["is_official"])
        self.assertEqual(competitive.data["result"]["xp"]["status"], "eligibility_pending")
        self.assertEqual(self.review(response).status_code, 409)

    def test_frozen_review_uses_issued_key_explanation_and_marks(self):
        response = self.start()
        self.fill(response)
        Question.objects.update(text="Edited", explanation="Edited", marks="99.00")
        Option.objects.update(is_correct=False)
        result = self.submit(response).data["result"]
        self.assertEqual(result["score"], "8.00")
        reviewed = self.review(response).data["questions"]
        self.assertTrue(all(q["feedback"]["is_correct"] for q in reviewed))
        self.assertTrue(all(q["feedback"]["explanation"] == "PRIVATE_EXPLANATION" for q in reviewed))

    def test_foreign_anonymous_and_suspended_users_cannot_submit_check_or_review(self):
        response = self.start()
        self.fill(response)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.submit(response).status_code, 404)
        self.assertEqual(self.check(response).status_code, 404)
        self.assertEqual(self.review(response).status_code, 404)
        self.client.force_authenticate(None)
        self.assertEqual(self.submit(response).status_code, 401)
        self.assertEqual(self.check(response).status_code, 401)
        self.assertEqual(self.review(response).status_code, 401)
        self.client.force_authenticate(self.student)
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic suspension")
        self.assertEqual(self.submit(response).status_code, 403)
        self.assertEqual(self.check(response).status_code, 403)
        self.assertEqual(self.review(response).status_code, 403)
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())

    def test_disabled_rule_preserves_review_and_does_not_retroactively_award(self):
        self.rule.is_active = False
        self.rule.save()
        response = self.start()
        self.fill(response)
        result = self.submit(response).data["result"]
        self.assertEqual(result["xp"]["status"], "rule_unavailable")
        self.rule.is_active = True
        self.rule.save()
        self.assertEqual(self.submit(response, key="after-enabling").data["result"], result)
        self.assertEqual(self.review(response).status_code, 200)
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())

    def test_cleared_answer_and_inactive_account_do_not_qualify(self):
        response = self.start()
        self.fill(response)
        self.assertEqual(self.answer(response, [], key="clear-before-submit").status_code, 200)
        self.assertEqual(self.submit(response).data["result"]["xp"]["status"], "ineligible")
        another = self.start(key="inactive-session")
        self.fill(another)
        self.student.is_active = False
        self.student.save(update_fields=["is_active"])
        self.assertEqual(self.submit(another).status_code, 403)
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())

    def test_submission_failure_rolls_back_reward_result_profile_and_audit(self):
        response = self.start()
        self.fill(response)
        with mock.patch("cbt.past_questions_practice.log_audit", side_effect=RuntimeError("Synthetic failure")):
            with self.assertRaises(RuntimeError):
                submit_practice(student=self.student, session_id=response.data["id"], data={})
        session = PastQuestionsSession.objects.get()
        self.assertEqual(session.status, "in_progress")
        self.assertEqual(session.result, {})
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())
        self.student.userprofile.refresh_from_db()
        self.assertEqual(self.student.userprofile.points, 0)

    def test_client_authority_invalid_selection_and_untimed_empty_submission(self):
        response = self.start()
        self.assertEqual(self.submit(response, data={"score": 100, "xp": 500, "completed": True}).status_code, 400)
        self.fill(response)
        answer = Answer.objects.filter(session_id=response.data["id"]).first()
        answer.selected_option_ids = [999999]
        answer.save()
        self.assertEqual(self.submit(response).data["result"]["xp"]["status"], "ineligible")

    def test_late_persisted_answer_is_not_eligible_even_if_record_is_complete(self):
        response = self.start({"time_limit_seconds": 60})
        self.fill(response)
        session = PastQuestionsSession.objects.get()
        session.answers.update(answered_at=session.deadline + timedelta(seconds=1))
        self.assertEqual(self.submit(response).data["result"]["xp"]["status"], "ineligible")
