from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from django.core import mail
from django.core.exceptions import ValidationError
from django.test import override_settings
from django.utils import timezone
from accounts.models import UserProfile
from accounts.student_verification import request_email_verification, confirm_email_verification, review_affiliation
from common.models import FeatureFlag
from cbt.models import PastQuestionsSession
from cbt.past_questions_practice import submit_practice
from cbt.test_past_questions_sessions import SessionFixture
from cbt import test_past_questions_practice as practice_fixtures
from xp.models import XPRule, XPLedgerEntry
from xp.practice_policy import schedule_policy, legacy_snapshot
from xp.services import get_balance
from . import economy
from .models import CoinTransaction
from .practice_coins import award_objective_completion


@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-practice-coin-test-key-only")
class PracticeCoinTests(SessionFixture):
    fill = practice_fixtures.PracticeTests.fill
    submit = practice_fixtures.PracticeTests.submit

    def setUp(self):
        super().setUp()
        UserProfile.objects.update_or_create(user=self.admin, defaults={"department": self.department, "faculty": self.department.faculty})
        self.university.competition_timezone = "UTC"
        self.university.save()
        self.rule = XPRule.objects.get(action_code="past_questions_practice")
        effective = datetime.combine(timezone.now().date()+timedelta(days=1), datetime.min.time(), tzinfo=dt_timezone.utc)
        schedule_policy(university_id=self.university.pk, version=1, day_timezone="UTC", effective_from=effective,
            actor=self.admin, reason="Synthetic practice reconciliation", expected_legacy=legacy_snapshot(self.rule))
        self.now = effective+timedelta(hours=12)
        clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        for flag in ("coins_v1", "coin_earnings_v1", "practice_rewards_v1"):
            FeatureFlag.objects.update_or_create(name=flag, defaults={"enabled": True, "audience": "all"})
        request_email_verification(self.student)
        confirm_email_verification(self.student, mail.outbox[-1].body.rsplit(" ", 1)[-1])
        review_affiliation(user=self.student, actor=self.admin, university_id=self.university.pk, action="approve",
            method="manual", identity_reference="synthetic-practice-coin-student", reason="Synthetic verification")
        economy.publish_rule(actor=self.admin, code="practice", effective_at=self.now, enabled=True,
            why="Synthetic reviewed practice Coin policy", **economy.DEFAULT_RULES["practice"])

    def complete(self, index, count=None):
        response = self.start({"question_count": 1}, key=f"coin-practice-{index}")
        self.assertEqual(response.status_code, 201, response.data)
        self.fill(response, correct=False, count=count)
        result = self.submit(response)
        self.assertEqual(result.status_code, 200, result.data)
        return response, result.data["result"]

    def test_zero_scores_coin_cap_three_and_xp_cap_six_are_independent(self):
        results = [self.complete(index)[1] for index in range(7)]
        self.assertEqual([row["coins"]["amount"] for row in results], [2, 2, 2, 0, 0, 0, 0])
        self.assertEqual([row["xp"]["amount"] for row in results], [10]*6+[0])
        self.assertTrue(all(row["correct_count"] == 0 for row in results))
        self.assertEqual(economy.balance(self.student), 6)
        self.assertEqual(get_balance(self.student), 60)

    def test_retry_next_day_cannot_pay_capped_source_and_new_source_can(self):
        sessions = [self.complete(index)[0] for index in range(4)]
        self.now += timedelta(days=1)
        replay = self.submit(sessions[-1], key="coin-retry-next-day").data["result"]
        self.assertEqual(replay["coins"]["amount"], 0)
        original = award_objective_completion(user=self.student, session_id=sessions[-1].data["id"])
        self.assertEqual(original.amount, 0)
        self.assertEqual(self.complete("new-day")[1]["coins"]["amount"], 2)
        self.assertEqual(economy.balance(self.student), 8)

    def test_disabled_earnings_preserve_xp_and_do_not_backfill_on_retry(self):
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=False)
        session, first = self.complete("off")
        self.assertNotIn("coins", first)
        self.assertEqual(first["xp"]["amount"], 10)
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=True)
        self.assertNotIn("coins", self.submit(session, key="retry-after-enabling").data["result"])
        self.assertFalse(CoinTransaction.objects.exists())
        self.assertEqual(self.complete("on")[1]["coins"]["amount"], 2)

    def test_incomplete_and_unverified_sources_never_get_coins(self):
        _, incomplete = self.complete("incomplete", count=0)
        self.assertNotIn("coins", incomplete)
        self.assertEqual(incomplete["xp"]["status"], "ineligible")
        self.client.force_authenticate(self.peer)
        peer_session, peer_result = self.complete("unverified")
        self.assertNotIn("coins", peer_result)
        self.assertEqual(peer_result["xp"]["amount"], 10)
        self.assertIsNone(award_objective_completion(user=self.student, session_id=peer_session.data["id"]))
        self.assertFalse(CoinTransaction.objects.exists())

    def test_missing_xp_rule_does_not_suppress_verified_coin_completion(self):
        self.rule.is_active = False
        self.rule.save()
        result = self.complete("xp-off")[1]
        self.assertEqual(result["xp"]["status"], "rule_unavailable")
        self.assertEqual(result["coins"]["amount"], 2)

    def test_coin_failure_rolls_back_submission_xp_and_mirror(self):
        response = self.start({"question_count": 1}, key="coin-rollback")
        self.fill(response)
        with patch("rewards.practice_coins._award_locked", side_effect=RuntimeError("Synthetic Coin failure")):
            with self.assertRaises(RuntimeError):
                submit_practice(student=self.student, session_id=response.data["id"], data={})
        self.assertEqual(PastQuestionsSession.objects.get(pk=response.data["id"]).status, "in_progress")
        self.assertFalse(CoinTransaction.objects.exists())
        self.assertFalse(XPLedgerEntry.objects.filter(user=self.student).exists())
        self.student.userprofile.refresh_from_db()
        self.assertEqual(self.student.userprofile.points, 0)
        self.assertEqual(self.submit(response).data["result"]["coins"]["amount"], 2)

    def test_new_rule_version_does_not_reset_consumed_daily_allowance(self):
        for index in range(3):
            self.complete(index)
        economy.publish_rule(actor=self.admin, code="practice", effective_at=self.now, enabled=True,
            why="Synthetic reviewed policy revision", **economy.DEFAULT_RULES["practice"])
        self.assertEqual(self.complete("new-version")[1]["coins"]["amount"], 0)

    def test_other_university_and_competitive_proofs_are_refused(self):
        from core.models import University
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=False)
        response, _ = self.complete("source-boundary")
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=True)
        foreign = University.objects.create(name="Synthetic foreign university", code="coin-foreign")
        rows = PastQuestionsSession.objects.filter(pk=response.data["id"])
        rows.update(university=foreign)
        self.assertIsNone(award_objective_completion(user=self.student, session_id=response.data["id"]))
        rows.update(university=self.university, mode="competitive", deadline=self.now+timedelta(minutes=1))
        self.assertIsNone(award_objective_completion(user=self.student, session_id=response.data["id"]))
        self.assertFalse(CoinTransaction.objects.exists())

    def test_effective_dates_and_disabled_rule_do_not_backfill_old_sources(self):
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=False)
        old, _ = self.complete("before-rule")
        self.now += timedelta(seconds=1)
        economy.publish_rule(actor=self.admin, code="practice", effective_at=self.now, enabled=True,
            why="Synthetic future policy boundary", **economy.DEFAULT_RULES["practice"])
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=True)
        self.assertIsNone(award_objective_completion(user=self.student, session_id=old.data["id"]))
        economy.publish_rule(actor=self.admin, code="practice", effective_at=self.now, enabled=False,
            why="Synthetic rule retirement", **economy.DEFAULT_RULES["practice"])
        _, result = self.complete("disabled-rule")
        self.assertEqual(result["xp"]["amount"], 10)
        self.assertNotIn("coins", result)
        self.assertFalse(CoinTransaction.objects.exists())


class CoinCalendarTests(SessionFixture):
    def test_existing_coin_award_freezes_timezone_in_admin_validation(self):
        self.university.competition_timezone = "UTC"
        self.university.save()
        # Synthetic existing receipt without any XP policy, isolating the Coin guard.
        CoinTransaction.objects.create(user=self.student, university=self.university, amount=2,
            kind="award", source_type="synthetic", source_id="calendar", idempotency_key="calendar",
            reason="Synthetic prior Coin receipt", metadata={"timezone": "UTC"})
        self.university.competition_timezone = "America/New_York"
        with self.assertRaisesMessage(ValidationError, "Existing Coin reward calendars"):
            self.university.full_clean()
