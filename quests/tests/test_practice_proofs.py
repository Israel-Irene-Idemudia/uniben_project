"""New UUID proofs do not reinterpret legacy exam IDs or award competitive XP."""
from datetime import timedelta
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from cbt.test_performance import LearningFixture
from quests.models import Quest, QuestProgress
from quests.services import QuestError, publish_quest
from xp.models import XPLedgerEntry


class PracticeProofTests(LearningFixture):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        # Explicit synthetic author reward/threshold, never a seeded policy.
        self.quest = Quest.objects.create(title="Synthetic course practice", description="Synthetic fixture", kind="learning", university=self.university, target_type="past_questions_practice", target_id=self.course.pk, completion_rule={"minimum_score": "0"}, reward_xp=3, starts_at=now-timedelta(hours=1), ends_at=now+timedelta(hours=1))
        self.quest = publish_quest(self.quest, actor=self.admin, reason="Synthetic author configuration")

    def quest_post(self, action, data=None, key=None):
        return self.client.post(f"/api/v1/quests/{self.quest.pk}/{action}", data or {}, format="json", HTTP_IDEMPOTENCY_KEY=key or action)

    def complete(self, session, key="complete"):
        return self.quest_post("complete", {"past_questions_session_id": str(session.pk)}, key)

    def test_owned_complete_zero_score_practice_claims_once_with_protected_uuid(self):
        session = self.finished(correct=False)
        self.assertEqual(self.quest_post("accept").status_code, 200)
        response = self.complete(session)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["awarded_xp"], 3)
        self.assertEqual(self.complete(session).data, response.data)
        self.assertEqual(self.complete(session, key="new-retry").data, response.data)
        row = QuestProgress.objects.get(quest=self.quest)
        self.assertEqual(row.past_questions_session_id, session.pk)
        self.assertIsNone(row.session_id)
        entry = XPLedgerEntry.objects.get(reason_code="quest_complete")
        self.assertEqual(entry.metadata["source_id"], str(session.pk))
        with self.assertRaises(ProtectedError):
            session.delete()

    def test_incomplete_or_foreign_session_cannot_claim(self):
        session = self.finished(answered=1)
        self.quest_post("accept")
        self.assertEqual(self.complete(session).status_code, 400)
        self.client.force_authenticate(self.peer)
        foreign = self.finished(key="peer")
        self.client.force_authenticate(self.student)
        self.assertEqual(self.complete(foreign).status_code, 400)
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="quest_complete").exists())

    def test_competitive_uuid_does_not_bypass_disabled_competitive_rewards(self):
        official = self.finished(mode="competitive")
        self.quest_post("accept")
        self.assertEqual(self.complete(official).status_code, 400)
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_payload_sources_are_unambiguous_and_claim_cannot_switch_proof(self):
        session = self.finished()
        self.quest_post("accept")
        for data in [{"source_id": 1}, {"source_token": "legacy-token"}, {"past_questions_session_id": "invalid"}, {"source_id": 1, "past_questions_session_id": str(session.pk)}]:
            self.assertEqual(self.quest_post("complete", data).status_code, 400)
        self.assertEqual(self.complete(session).status_code, 200)
        another = self.finished(key="another")
        self.assertEqual(self.complete(another, key="switch-proof").status_code, 400)

    def test_authored_threshold_window_and_frozen_result_are_validated(self):
        session = self.finished()
        self.quest_post("accept")
        original = session.result.copy()
        session.result = {**session.result, "score": "999"}
        session.save()
        self.assertEqual(self.complete(session).status_code, 400)
        session.result = original
        session.submitted_at = self.quest.starts_at-timedelta(seconds=1)
        session.save()
        self.assertEqual(self.complete(session).status_code, 400)
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="quest_complete").exists())

    def test_unpublished_foreign_and_missing_rules_cannot_publish_new_targets(self):
        now = timezone.now()
        for rules, target in [({}, self.course.pk), ({"minimum_score": "NaN"}, self.course.pk), ({"minimum_score": "0"}, 999999)]:
            draft = Quest.objects.create(title="Synthetic invalid", description="Fixture", kind="learning", university=self.university, target_type="past_questions_practice", target_id=target, completion_rule=rules, reward_xp=3, starts_at=now, ends_at=now+timedelta(hours=1))
            with self.assertRaises(QuestError):
                publish_quest(draft, actor=self.admin, reason="Synthetic invalid config")

    def test_authored_nonzero_threshold_is_enforced_without_changing_practice_xp(self):
        now = timezone.now()
        quest = Quest.objects.create(title="Synthetic threshold", description="Fixture", kind="learning", university=self.university, target_type="past_questions_practice", target_id=self.course.pk, completion_rule={"minimum_score": "1"}, reward_xp=3, starts_at=now-timedelta(hours=1), ends_at=now+timedelta(hours=1))
        self.quest = publish_quest(quest, actor=self.admin, reason="Synthetic threshold")
        session = self.finished(correct=False)
        self.quest_post("accept")
        self.assertEqual(self.complete(session).status_code, 400)
        self.assertTrue(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").exists())
        self.assertFalse(XPLedgerEntry.objects.filter(reason_code="quest_complete").exists())

    def test_topic_only_session_does_not_infer_course_proof(self):
        self.config.pop("course_id")
        session = self.finished()
        self.quest_post("accept")
        self.assertEqual(self.complete(session).status_code, 400)


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from cbt.models import Question, Option, ExamQuestion
from cbt.past_questions_services import save_answer, start_session
from cbt.past_questions_practice import submit_practice
from quests.services import accept_quest, complete_quest
from quests.tests.helpers import QuestFixtureMixin
from xp.models import XPRule


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL user/session locks")
class PracticeClaimConcurrencyTests(QuestFixtureMixin, TransactionTestCase):
    def test_claim_racing_finalisation_does_not_deadlock_or_duplicate_rewards(self):
        for code in ("past_questions_practice", "quest_complete"):
            XPRule.objects.get_or_create(action_code=code, defaults={"amount": 1, "daily_cap": 100})
        question = Question.objects.create(text="Synthetic", rights_status="cleared")
        correct = Option.objects.create(question=question, text="A", is_correct=True)
        Option.objects.create(question=question, text="B")
        ExamQuestion.objects.create(exam=self.exam, question=question)
        self.publish(self.make_quest(target_type="past_questions_practice", target_id=self.course.pk, completion_rule={"minimum_score": "0"}))
        accept_quest(self.quest, self.user)
        session = start_session(student=self.user, config={"mode": "practice", "format": "objective", "course_id": self.course.pk, "question_count": 1})
        save_answer(student=self.user, session_id=session.pk, question_id=question.pk, data={"selected_option_ids": [correct.pk]})
        barrier = Barrier(2)

        def run(operation):
            close_old_connections()
            try:
                barrier.wait(timeout=15)
                if operation == "submit":
                    return submit_practice(student=self.user, session_id=session.pk, data={}).status
                try:
                    return complete_quest(self.quest, self.user, past_questions_session_id=session.pk).state
                except QuestError:
                    return "not_yet_submitted"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(run, operation) for operation in ("submit", "claim")]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(results[0], "submitted")
        self.assertIn(results[1], ["claimed", "not_yet_submitted"])
        self.assertEqual(complete_quest(self.quest, self.user, past_questions_session_id=session.pk).state, "claimed")
        self.assertEqual(XPLedgerEntry.objects.filter(reason_code="past_questions_practice").count(), 1)
        self.assertEqual(XPLedgerEntry.objects.filter(reason_code="quest_complete").count(), 1)
