"""New policy fixtures never activate shared configuration."""
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from common.models import FeatureFlag, ImmutableRecordError, AuditLog
from xp.models import XPLedgerEntry, XPRule, PracticeRewardPolicy
from xp.practice_policy import schedule_policy, legacy_snapshot, day_bounds
from xp.services import award_xp, get_balance, UnknownXPAction
from .test_past_questions_sessions import SessionFixture
from . import test_past_questions_practice as practice_fixtures


class VersionedPracticeTests(SessionFixture):
    fill = practice_fixtures.PracticeTests.fill
    submit = practice_fixtures.PracticeTests.submit

    def setUp(self):
        super().setUp()
        self.rule = XPRule.objects.get(action_code="past_questions_practice")
        self.legacy = legacy_snapshot(self.rule)
        tomorrow = timezone.now().date() + timedelta(days=1)
        self.effective = datetime.combine(tomorrow, datetime.min.time(), tzinfo=dt_timezone.utc)
        self.policy = schedule_policy(university_id=self.university.pk, version=1, day_timezone="UTC",
            effective_from=self.effective, actor=self.admin, reason="Reviewed synthetic reconciliation",
            expected_legacy=self.legacy)
        FeatureFlag.objects.filter(name="practice_rewards_v1").update(enabled=True)
        self.now = self.effective + timedelta(hours=12)
        clock = patch("django.utils.timezone.now", return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def complete(self, index, count=None):
        response = self.start({"question_count": 1}, key=f"versioned-{index}")
        self.fill(response, correct=False, count=count)
        return response, self.submit(response).data["result"]

    def test_six_full_awards_zero_score_and_no_diminishing_or_partial_payment(self):
        results = [self.complete(i)[1] for i in range(8)]
        self.assertEqual([r["xp"]["amount"] for r in results], [10]*6 + [0, 0])
        self.assertTrue(all(r["correct_count"] == 0 for r in results))
        self.assertEqual(get_balance(self.student), 60)
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.student).count(), 8)
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.student).first().metadata["policy_hash"], self.policy.config_hash)
        self.rule.refresh_from_db()
        self.assertEqual(legacy_snapshot(self.rule), self.legacy)

    def test_capped_replays_next_day_and_alternate_source_key_never_pay_twice(self):
        responses = [self.complete(i)[0] for i in range(7)]
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            self.assertEqual(self.submit(responses[-1], key="retry-tomorrow").data["result"]["xp"]["amount"], 0)
            original = self.submit(responses[0], key="again-tomorrow").data["result"]["xp"]
            replay = award_xp(self.student, action_code="past_questions_practice", source_feature="past_questions",
                source_record_id=responses[0].data["id"], idempotency_key="alternate-source-key")
            self.assertEqual(replay.entry.pk, original["entry_id"])
            self.assertFalse(replay.created)
            self.assertEqual(self.complete("next-day")[1]["xp"]["amount"], 10)
        self.assertEqual(get_balance(self.student), 70)

    def test_partial_sessions_do_not_consume_count(self):
        self.assertEqual(self.complete("incomplete", count=0)[1]["xp"]["status"], "ineligible")
        self.assertEqual([self.complete(i)[1]["xp"]["amount"] for i in range(6)], [10]*6)

    def test_missing_policy_and_disabled_rule_do_not_fall_back(self):
        with patch("django.utils.timezone.now", return_value=self.effective - timedelta(seconds=1)):
            self.assertEqual(self.complete("early")[1]["xp"]["status"], "rule_unavailable")
        self.rule.is_active = False
        self.rule.save()
        self.assertEqual(self.complete("off")[1]["xp"]["status"], "rule_unavailable")
        self.assertFalse(XPLedgerEntry.objects.filter(user=self.student).exists())

    def test_flag_rollback_stops_rewards_instead_of_reopening_legacy_allowance(self):
        self.complete("first")
        FeatureFlag.objects.filter(name="practice_rewards_v1").update(enabled=False)
        self.assertEqual(self.complete("off")[1]["xp"]["status"], "rule_unavailable")
        self.assertEqual(get_balance(self.student), 10)

    def test_legacy_awards_remain_unchanged_and_count_toward_cap_on_rollout_day(self):
        FeatureFlag.objects.filter(name="practice_rewards_v1").update(enabled=False)
        old = self.complete("legacy")[1]["xp"]
        FeatureFlag.objects.filter(name="practice_rewards_v1").update(enabled=True)
        self.assertEqual([self.complete(i)[1]["xp"]["amount"] for i in range(6)], [10]*5+[0])
        self.assertEqual(XPLedgerEntry.objects.get(pk=old["entry_id"]).amount, old["amount"])
        self.assertEqual(get_balance(self.student), old["amount"] + 50)

    def test_permission_preview_and_immutability(self):
        args = dict(university_id=self.university.pk, version=2, day_timezone="UTC",
            effective_from=self.effective+timedelta(days=2), reason="Reviewed", expected_legacy=self.legacy)
        with self.assertRaises(PermissionDenied):
            schedule_policy(actor=self.student, **args)
        with self.assertRaises(ValidationError):
            schedule_policy(actor=self.admin, **{**args, "expected_legacy": {}})
        with self.assertRaises(ValidationError):
            schedule_policy(actor=self.admin, **{**args, "effective_from": args["effective_from"]+timedelta(seconds=1)})
        for mutate in (lambda: PracticeRewardPolicy.objects.filter(pk=self.policy.pk).update(amount=99), self.policy.delete, self.policy.save):
            with self.assertRaises(ImmutableRecordError):
                mutate()
        self.assertEqual(AuditLog.objects.filter(action="xp.practice_policy.schedule").count(), 1)

    def test_day_bounds_follow_dst_not_fixed_24_hour_windows(self):
        start, end = day_bounds(datetime(2026, 3, 8, 15, tzinfo=dt_timezone.utc), "America/New_York")
        self.assertEqual(end-start, timedelta(hours=23))
        start, end = day_bounds(datetime(2026, 11, 1, 15, tzinfo=dt_timezone.utc), "America/New_York")
        self.assertEqual(end-start, timedelta(hours=25))


    def test_v1_failure_rolls_back_ledger_mirror_and_frozen_result(self):
        from .past_questions_practice import submit_practice
        response = self.start({"question_count": 1}, key="rollback")
        self.fill(response)
        with patch("cbt.past_questions_practice.log_audit", side_effect=RuntimeError("Synthetic failure")):
            with self.assertRaises(RuntimeError):
                submit_practice(student=self.student, session_id=response.data["id"], data={})
        self.assertEqual(get_balance(self.student), 0)
        self.student.userprofile.refresh_from_db()
        self.assertEqual(self.student.userprofile.points, 0)


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from accounts.models import UserProfile
from core.models import University, Faculty
from xp.tests.helpers import make_student, make_admin


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL row locks")
class PracticeCapConcurrencyTests(TransactionTestCase):
    def test_last_reward_slot_is_serialized(self):
        student, admin = make_student("practice-race"), make_admin("practice-race-admin")
        university = University.objects.create(name="Synthetic race university", code="practice-race")
        faculty = Faculty.objects.create(name="Synthetic faculty", university=university)
        UserProfile.objects.filter(user=student).update(faculty=faculty)
        future = datetime.combine(timezone.now().date()+timedelta(days=1), datetime.min.time(), tzinfo=dt_timezone.utc)
        schedule_policy(university_id=university.pk, version=1, day_timezone="UTC", effective_from=future,
            actor=admin, reason="Synthetic race", expected_legacy=legacy_snapshot(XPRule.objects.get(action_code="past_questions_practice")))
        FeatureFlag.objects.update_or_create(name="practice_rewards_v1", defaults={"enabled": True})
        barrier = Barrier(2)
        def award(index):
            close_old_connections()
            try:
                barrier.wait(timeout=15)
                return award_xp(student, action_code="past_questions_practice", source_feature="test",
                    source_record_id=f"race-{index}").entry.amount
            finally:
                close_old_connections()
        with patch("django.utils.timezone.now", return_value=future+timedelta(hours=12)):
            for index in range(5):
                award_xp(student, action_code="past_questions_practice", source_feature="test", source_record_id=f"seed-{index}")
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(award, [1, 2])), [0, 10])
        self.assertEqual(get_balance(student), 60)
