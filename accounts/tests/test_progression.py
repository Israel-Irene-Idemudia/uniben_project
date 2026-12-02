from datetime import timedelta
from accounts.models import AccountStatus, UserProfile
from accounts.v1_profile import profile_for, progress_payload
from leaderboards.tests.board_helpers import earn, move, student
from quests.services import accept_quest, complete_quest
from quests.tests.helpers import QuestCase
from xp.models import XPRule
from xp.services import award_xp
from xp.tests.helpers import give_points


class ProgressRankTests(QuestCase):
    def payload(self):
        response = self.client.get("/api/v1/me/progress")
        self.assertEqual(response.status_code, 200, response.data)
        return response.json()

    def test_independent_university_and_department_personal_ranks(self):
        peer = student("peer", self.world["physics"])
        for user, amount in [(self.user, 30), (peer, 40), (self.other, 50), (self.foreign, 900)]:
            earn(user, amount, when=self.now)
        body = self.payload()
        self.assertEqual((body["personal_rank"], body["department_rank"]), (3, 2))
        self.assertEqual(body["rank_period"], "lifetime")
        self.assertEqual((body["xp_total"], body["balance"], body["xp_to_next_level"]), (30, 30, 70))

    def test_ties_reuse_competition_ranking(self):
        peer = student("tied", self.world["physics"])
        earn(self.user, 30, when=self.now)
        earn(peer, 30, when=self.now)
        body = self.payload()
        self.assertEqual((body["personal_rank"], body["department_rank"]), (1, 1))

    def test_adjustments_do_not_create_board_positions(self):
        give_points(self.user, 300)
        body = self.payload()
        self.assertEqual(body["xp_total"], 300)
        self.assertIsNone(body["personal_rank"])
        self.assertIsNone(body["department_rank"])

    def test_department_change_does_not_move_old_earnings(self):
        earn(self.user, 30, when=self.now-timedelta(minutes=1))
        move(self.user, self.world["history"], when=self.now)
        body = self.payload()
        self.assertEqual(body["personal_rank"], 1)
        self.assertIsNone(body["department_rank"])

    def test_suspended_or_incomplete_profile_has_no_rank_suggestions(self):
        self.publish()
        AccountStatus.objects.create(user=self.user, state="suspended")
        body = progress_payload(profile_for(self.user))
        self.assertIsNone(body["personal_rank"])
        self.assertEqual(body["suggested_activities"], [])
        UserProfile.objects.filter(user=self.user).update(faculty=None, department=None)
        self.assertTrue(progress_payload(profile_for(self.user))["missing_fields"])

    def test_suggestions_are_authored_and_read_only(self):
        self.publish()
        body = self.payload()
        self.assertEqual(body["suggested_activities"], [{"quest_id": self.quest.pk, "title": self.quest.title, "target_type": "past_questions", "reward_xp": 20, "improves": ["personal_rank", "department_rank"], "subject_to_xp_rules": True}])
        self.assertFalse(self.user.quest_progress.exists())

    def test_only_callers_claimed_quests_are_excluded(self):
        self.publish()
        accept_quest(self.quest, self.other)
        complete_quest(self.quest, self.other, source_id=self.make_session(student=self.other).pk)
        self.assertEqual(len(self.payload()["suggested_activities"]), 1)
        accept_quest(self.quest, self.user)
        complete_quest(self.quest, self.user, source_id=self.proof.pk)
        self.assertEqual(self.payload()["suggested_activities"], [])

    def test_disabled_rule_or_exhausted_lagos_cap_hides_suggestions(self):
        self.publish()
        XPRule.objects.filter(action_code="quest_complete").update(is_active=False)
        self.assertEqual(self.payload()["suggested_activities"], [])
        XPRule.objects.filter(action_code="quest_complete").update(is_active=True, daily_cap=1)
        award_xp(self.user, action_code="quest_complete", amount=1, source_feature="test", source_record_id="cap")
        self.assertEqual(self.payload()["suggested_activities"], [])

    def test_missing_department_cannot_claim_activity_rank_benefits(self):
        self.publish()
        UserProfile.objects.filter(user=self.user).update(department=None)
        self.assertEqual(self.payload()["suggested_activities"], [])
