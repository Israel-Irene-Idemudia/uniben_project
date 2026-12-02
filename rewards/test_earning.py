from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from accounts.models import UserProfile
from accounts.student_verification import request_email_verification, confirm_email_verification, review_affiliation
from common.exceptions import ConflictError
from common.models import FeatureFlag
from cbt.test_past_questions_sessions import SessionFixture
from cbt import test_tournaments as tournament_fixtures
from quests.models import Quest
from quests.services import publish_quest, accept_quest, complete_quest
from xp.models import XPRule, LevelConfig, XPLedgerEntry
from xp.services import award_xp, get_lifetime_xp
from . import economy
from .earning import tournament_reward
from .models import LevelCoinAward, TournamentCoinSettlement, CoinTransaction


@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-economy-earning-test-key")
class EarningTests(SessionFixture):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.university.competition_timezone = "UTC"
        self.university.save()
        UserProfile.objects.update_or_create(user=self.admin, defaults={"department": self.department, "faculty": self.department.faculty})
        for name in ("coins_v1", "coin_earnings_v1"):
            FeatureFlag.objects.update_or_create(name=name, defaults={"enabled": True, "audience": "all"})
        request_email_verification(self.student)
        confirm_email_verification(self.student, mail.outbox[-1].body.rsplit(" ", 1)[-1])
        review_affiliation(user=self.student, actor=self.admin, university_id=self.university.pk, action="approve",
            method="manual", identity_reference="earning-student", reason="Synthetic student verification")
        self.xp_rule = XPRule.objects.get(action_code="quest_complete")
        self.xp_rule.daily_cap = None
        self.xp_rule.diminishing_after = None
        self.xp_rule.save()

    def rule(self, code):
        return economy.publish_rule(actor=self.admin, code=code, effective_at=self.now, enabled=True,
            why="Synthetic reviewed reward definition", **economy.DEFAULT_RULES[code])

    def xp(self, key, amount):
        return award_xp(self.student, action_code="quest_complete", source_feature="synthetic_verified",
                        source_record_id=key, idempotency_key=key, amount=amount)

    def test_quests_use_verified_claims_and_independent_fifteen_coin_cap(self):
        from cbt.models import ExamSession
        self.rule("quest")
        proof = ExamSession.objects.create(exam=self.exam, student=self.student,
            started_at=self.now-timedelta(minutes=5), submitted_at=self.now,
            status=ExamSession.STATUS_SUBMITTED, score=Decimal(5))
        progress = []
        for index in range(4):
            quest = Quest.objects.create(title=f"Synthetic quest {index}", description="Verified proof",
                kind="daily", university=self.university, target_type="past_questions", target_id=self.exam.pk,
                completion_rule={"minimum_score": "0"}, reward_xp=20,
                starts_at=self.now-timedelta(hours=1), ends_at=self.now+timedelta(hours=1))
            publish_quest(quest, actor=self.admin, reason="Reviewed synthetic quest")
            accept_quest(quest, self.student)
            progress.append(complete_quest(quest, self.student, source_id=proof.pk))
            complete_quest(quest, self.student, source_id=proof.pk)
        self.assertEqual(list(CoinTransaction.objects.filter(source_type="quest").order_by("pk").values_list("amount", flat=True)), [5, 5, 5, 0])
        self.assertEqual(get_lifetime_xp(self.student), 80)
        self.assertEqual(economy.balance(self.student), 15)

    def test_level_crossings_once_and_no_xp_from_coins(self):
        self.rule("level")
        for level, threshold in ((2, 10), (3, 15)):
            LevelConfig.objects.create(level=level, xp_threshold=threshold, title="Synthetic milestone", effective_from=self.now)
        self.xp("level-proof", 20)
        self.xp("level-proof", 20)
        self.assertEqual(LevelCoinAward.objects.filter(user=self.student).count(), 2)
        self.assertEqual(economy.balance(self.student), 20)
        self.assertEqual(get_lifetime_xp(self.student), 20)
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.student).count(), 1)

    def test_existing_progress_and_adjustments_do_not_backfill_levels(self):
        from xp.services import adjust_xp
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=False)
        self.xp("old-progress", 150)
        self.rule("level")
        FeatureFlag.objects.filter(name="coin_earnings_v1").update(enabled=True)
        self.xp("new-small-progress", 1)
        adjust_xp(self.student, amount=300, actor=self.admin, reason="Synthetic correction", idempotency_key="level-adjustment")
        self.assertFalse(LevelCoinAward.objects.exists())
        self.assertEqual(economy.balance(self.student), 0)

    def test_failed_level_coin_write_rolls_back_original_xp(self):
        self.rule("level")
        LevelConfig.objects.create(level=2, xp_threshold=10, title="Synthetic", effective_from=self.now)
        with patch("rewards.earning.level_rewards", side_effect=RuntimeError("Synthetic failure")):
            with self.assertRaises(RuntimeError):
                self.xp("rollback-level", 20)
        self.assertEqual(get_lifetime_xp(self.student), 0)
        self.assertFalse(LevelCoinAward.objects.exists())


@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-verification-hash-key-for-tests-only")
class TournamentCoinsTests(SessionFixture):
    def setUp(self):
        # Reuse the authoritative tournament fixture without discovering its
        # existing test methods a second time.
        self.f = tournament_fixtures.OfficialTournamentTests(methodName="runTest")
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        UserProfile.objects.update_or_create(user=self.f.admin, defaults={"department": self.f.department, "faculty": self.f.department.faculty})
        self.f.university.competition_timezone = "UTC"
        self.f.university.save()
        for name in ("coins_v1", "coin_earnings_v1"):
            FeatureFlag.objects.update_or_create(name=name, defaults={"enabled": True, "audience": "all"})
        for code in ("tournament_first", "tournament_second", "tournament_third"):
            economy.publish_rule(actor=self.f.admin, code=code, effective_at=self.f.now, enabled=True,
                why="Synthetic official placement rule", **economy.DEFAULT_RULES[code])

    def test_finalized_ties_and_repeat_settlement_do_not_change_xp_rules(self):
        from cbt.tournaments import settle_rewards
        entries = [self.f.attempt(self.f.student, 20), self.f.attempt(self.f.peer, 20), self.f.attempt(self.f.third, 18)]
        result = self.f.finalize(entries)
        for _ in range(2):
            settle_rewards(tournament_id=self.f.tournament.pk, actor=self.f.admin, reason="Synthetic reviewed settlement")
        self.assertEqual([economy.balance(user) for user in (self.f.student, self.f.peer, self.f.third)], [30, 30, 10])
        self.assertEqual([get_lifetime_xp(user) for user in (self.f.student, self.f.peer, self.f.third)], [40, 40, 20])
        self.assertEqual(TournamentCoinSettlement.objects.filter(result=result).count(), 3)

    def test_provisional_results_and_foreign_staff_cannot_issue(self):
        entry = self.f.attempt()
        result = self.f.provisional([entry])
        with self.assertRaises(ConflictError):
            tournament_reward(entry=entry, result=result, actor=self.f.admin, why="Premature settlement")
        self.assertFalse(CoinTransaction.objects.exists())

    def test_post_final_deduction_after_spending_is_pending_and_retryable(self):
        from cbt.tournaments import settle_rewards, correct_score, publish_final_correction
        entries = [self.f.attempt(self.f.student, 20), self.f.attempt(self.f.peer, 19), self.f.attempt(self.f.third, 18)]
        self.f.finalize(entries)
        settle_rewards(tournament_id=self.f.tournament.pk, actor=self.f.admin, reason="Initial settlement")
        original = CoinTransaction.objects.get(user=self.f.student, kind="award")
        economy.adjust(actor=self.f.admin, user=self.f.student, amount=-25, idempotency_key="consumed-coins", why="Synthetic consumed balance", original_id=original.pk)
        correct_score(entry_id=entries[0].pk, corrected_score=0, actor=self.f.admin, reason="Reviewed exceptional correction")
        result = publish_final_correction(tournament_id=self.f.tournament.pk, actor=self.f.admin, reason="Publish reviewed correction")
        pending = tournament_reward(entry=entries[0], result=result, actor=self.f.admin, why="Correct placement")
        self.assertEqual(pending.status, "pending_balance")
        self.assertEqual(economy.balance(self.f.student), 5)
        economy.adjust(actor=self.f.admin, user=self.f.student, amount=20, idempotency_key="reconcile-coins", why="Synthetic approved reconciliation")
        applied = tournament_reward(entry=entries[0], result=result, actor=self.f.admin, why="Correct placement")
        self.assertEqual(applied.status, "applied")
        self.assertEqual(economy.balance(self.f.student), 5)
        original.refresh_from_db()
        self.assertEqual(original.amount, 30)
