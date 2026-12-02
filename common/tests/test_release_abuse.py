"""SRS 14.1 attack scripts against real APIs; all numeric values are synthetic."""
from django.core.cache import cache
from rest_framework.test import APITestCase

from cbt.models import PastQuestionsSession
from cbt.test_past_questions_sessions import SessionFixture
from common.models import AuditLog
from quests.tests.helpers import QuestCase
from rewards.models import RewardCatalog, Redemption
from xp.models import XPLedgerEntry, XPRule
from xp.services import get_balance
from xp.tests.helpers import make_student


class SessionAbuseTests(SessionFixture):
    def test_early_keys_idor_and_injected_score_fail_and_are_logged(self):
        started = self.start()
        self.assertEqual(started.status_code, 201)
        url = self.detail_url(started)
        with self.assertLogs("common.exceptions", level="WARNING") as logs:
            response = self.client.get(url + "/review")
            self.assertEqual(response.status_code, 409)
            self.assert_private(response.data)
            self.client.force_authenticate(self.peer)
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url + "/submit", {}, format="json", HTTP_IDEMPOTENCY_KEY="stolen-submit").status_code, 404)
            self.client.force_authenticate(self.student)
            self.assertEqual(self.client.post(url + "/submit", {"xp": 999999, "score": "PRIVATE_ATTACK_BODY"}, format="json", HTTP_IDEMPOTENCY_KEY="injected-submit").status_code, 400)
        self.assertEqual(len(logs.records), 4)
        self.assertNotIn("PRIVATE_ATTACK_BODY", " ".join(logs.output))
        self.assertTrue(all("request_id=" in record.getMessage() for record in logs.records))
        self.assertEqual(PastQuestionsSession.objects.get().status, "in_progress")
        self.assertFalse(XPLedgerEntry.objects.filter(user=self.student).exists())

    def test_repeat_sessions_and_submission_replays_cannot_bypass_existing_cap(self):
        XPRule.objects.filter(action_code="past_questions_practice").update(amount=7, daily_cap=7, diminishing_after=None, is_active=True)
        for attempt in range(2):
            started = self.start(key=f"farming-start-{attempt}")
            self.assertEqual(started.status_code, 201, started.data)
            session = PastQuestionsSession.objects.get(pk=started.data["id"])
            for index, answer in enumerate(session.answers.all()):
                self.assertEqual(self.answer(started, answer.snapshot["correct_option_ids"], question=answer.question_id, key=f"farm-{attempt}-{index}").status_code, 200)
            url = self.detail_url(started) + "/submit"
            result = self.client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY=f"farm-submit-{attempt}")
            self.assertEqual(result.status_code, 200, result.data)
            replay = self.client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY=f"fresh-replay-{attempt}")
            self.assertEqual(replay.data, result.data)
        self.assertEqual(get_balance(self.student), 7)
        entries = XPLedgerEntry.objects.filter(user=self.student, reason_code="past_questions_practice")
        self.assertEqual(entries.count(), 2)  # Includes the retained zero-XP cap receipt.
        self.assertEqual(entries.filter(amount__gt=0).count(), 1)
        self.assertTrue(entries.filter(amount=0, metadata__capped=True).exists())
        self.assertEqual(AuditLog.objects.filter(action="past_questions.submit").count(), 2)


class QuestAbuseTests(QuestCase):
    def test_completion_replay_and_tampered_proof_never_duplicate_awards(self):
        self.publish()
        self.assertEqual(self.post("accept").status_code, 200)
        first = self.post("complete", {"source_id": self.proof.pk})
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(self.post("complete", {"source_id": self.proof.pk}, key="replay-new-key").data, first.data)
        before = get_balance(self.user)
        with self.assertLogs("common.exceptions", level="WARNING"):
            attack = self.post("complete", {"source_id": self.proof.pk, "xp": 999999}, key="tampered-xp")
        self.assertEqual(attack.status_code, 400)
        self.assertEqual(get_balance(self.user), before)
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.user, source_feature="quests").count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="quest.complete").count(), 1)
        self.assertTrue(AuditLog.objects.filter(action="quest.reject").exists())


class PriceAbuseTests(APITestCase):
    def test_client_price_cannot_change_charge_and_replays_do_not_double_spend(self):
        cache.clear()
        self.addCleanup(cache.clear)
        user = make_student("release-buyer", points=100)
        RewardCatalog.objects.create(reward_type="Synthetic reward", point_cost=40)
        self.client.force_authenticate(user)
        payload = {"reward_type": "Synthetic reward", "point_cost": 0, "phone": "08000000000", "network": "MTN"}
        first = self.client.post("/api/v1/rewards/redeem", payload, format="json", HTTP_IDEMPOTENCY_KEY="price-attack")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["point_cost"], 40)
        again = self.client.post("/api/v1/rewards/redeem", payload, format="json", HTTP_IDEMPOTENCY_KEY="price-attack")
        self.assertEqual(again.data, first.data)
        self.assertEqual(get_balance(user), 60)
        self.assertEqual(Redemption.objects.count(), 1)
        # Compatibility: client price is ignored, not a new rejection policy.
        receipt = Redemption.objects.get().ledger_entry
        self.assertEqual(receipt.amount, -40)
        self.assertEqual(receipt.reason_code, "reward_redeem")
        self.assertEqual(receipt.source_record_id, str(Redemption.objects.get().pk))
