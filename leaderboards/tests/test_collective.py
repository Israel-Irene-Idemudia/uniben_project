"""All weights, amounts and caps below are SYNTHETIC, never business policy."""
from decimal import Decimal
from unittest import mock
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import AccountStatus
from common.models import ImmutableRecordError
from leaderboards.collective import SUPPORTED_PREVIEW_POLICIES, approve_rule_set, bind_season_rules, collective_board, configuration, preview_collective
from leaderboards.boards import window_for_season
from leaderboards.models import CONTRIBUTION_CATEGORIES, CollectiveSnapshot, ContributionRuleApproval, ContributionRuleSet, SeasonContributionRules
from leaderboards.services import RuleSetError, activate_rule_set, create_draft, get_active_rule_set, set_item
from leaderboards.tests.board_helpers import earn, lagos, make_world, move, season, spend, student
from seasons.services import close_season, open_season
from xp.models import XPRule
from xp.quarantine import quarantine_award
from xp.services import adjust_xp
from xp.tests.helpers import make_admin


class CollectiveTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.w = make_world()
        self.admin = make_admin("synthetic-admin")
        self.me = student("me", self.w["physics"])
        self.peer = student("peer", self.w["physics"])
        self.other = student("other", self.w["chemistry"])
        self.foreign = student("foreign", self.w["civil"])
        self.rules = {code: XPRule.objects.create(action_code="synthetic_"+code, amount=1) for code, _ in CONTRIBUTION_CATEGORIES}
        self.week = season("week", lagos(2026, 11, 2), lagos(2026, 11, 9), state="scheduled")
        self.rule_set = self.draft()
        self.client = APIClient()
        self.client.force_authenticate(self.me)

    def draft(self, weight="2.00", cap=10, university=None):
        rs = create_draft(name="SYNTHETIC test rule", summary="Test configuration only, not approved product policy.", student_cap=cap, university=university, policies=SUPPORTED_PREVIEW_POLICIES.copy(), actor=self.admin, reason="synthetic fixture")
        for category, _ in CONTRIBUTION_CATEGORIES:
            set_item(rs, xp_rule=self.rules[category], category=category, label="Synthetic "+category, weight=weight, actor=self.admin, reason="synthetic fixture")
        return rs

    def approve(self, rs=None):
        rs = rs or self.rule_set
        approve_rule_set(rs, actor=self.admin, reason="SYNTHETIC explicit test approval; not business policy", policies_approved=True)
        return activate_rule_set(rs, actor=self.admin, reason="synthetic test activation")

    def bind_open(self):
        self.rule_set = self.approve()
        self.binding = bind_season_rules(self.week, self.w["u1"], self.rule_set, actor=self.admin, reason="synthetic future-period fixture")
        self.week = open_season(self.week, actor=self.admin, reason="synthetic period")

    def award(self, user, amount, category="academic", when=None):
        return earn(user, amount, when=when or lagos(2026, 11, 3), action_code=self.rules[category].action_code)

    def board(self, scope="department"):
        return collective_board(university=self.w["u1"], scope=scope, period="week", season=self.week)

    def test_categories_do_not_seed_or_approve_values(self):
        self.assertFalse(ContributionRuleApproval.objects.exists())
        self.assertEqual(self.client.get("/api/v1/scoring-rules").json(), {"rule_set": None})
        body = self.client.get("/api/v1/contribution-categories").json()
        self.assertEqual(len(body["categories"]), 4)
        self.assertIsNone(body["weights"])
        self.assertIsNone(body["caps"])
        with self.assertRaises(RuleSetError):
            activate_rule_set(self.rule_set, actor=self.admin, reason="not approved")
        self.rule_set.refresh_from_db()
        self.assertEqual(self.rule_set.state, "draft")

    def test_policy_and_numeric_approval_are_explicit_and_permissioned(self):
        with self.assertRaises(RuleSetError):
            approve_rule_set(self.rule_set, actor=self.admin, reason="not a policy approval")
        with self.assertRaises(RuleSetError):
            approve_rule_set(self.rule_set, actor=self.me, reason="not authorized", policies_approved=True)
        self.rule_set.policies = {}
        self.rule_set.save()
        with self.assertRaises(RuleSetError):
            self.approve()
        self.assertFalse(ContributionRuleApproval.objects.exists())

    def test_missing_category_weight_or_cap_cannot_be_approved(self):
        item = self.rule_set.items.first()
        for field, value in [("category", ""), ("weight", None)]:
            original = getattr(item, field)
            setattr(item, field, value)
            item.save()
            with self.assertRaises(RuleSetError):
                self.approve()
            setattr(item, field, original)
            item.save()
        self.rule_set.student_cap = None
        self.rule_set.save()
        with self.assertRaises(RuleSetError):
            self.approve()

    def test_editing_an_approved_draft_invalidates_approval(self):
        approve_rule_set(self.rule_set, actor=self.admin, reason="synthetic", policies_approved=True)
        set_item(self.rule_set, xp_rule=self.rules["academic"], category="academic", label="Changed synthetic", weight="3", actor=self.admin, reason="test edit")
        with self.assertRaises(RuleSetError):
            activate_rule_set(self.rule_set, actor=self.admin, reason="stale approval")

    def test_public_board_stays_unavailable_and_student_cannot_preview(self):
        self.week = open_season(self.week, actor=self.admin, reason="open without rules")
        body = self.client.get("/api/v1/collective-leaderboards/department/week").json()
        self.assertEqual(body["status"], "awaiting_approval")
        self.assertFalse(body["is_final"])
        self.assertEqual(body["entries"], [])
        self.assertEqual(self.client.get("/api/v1/collective-previews/department/week", {"rule_set_id": self.rule_set.pk}).status_code, 403)

    def test_operator_preview_is_unpublished_and_does_not_activate(self):
        self.award(self.me, 8)
        self.week = open_season(self.week, actor=self.admin, reason="preview")
        self.client.force_authenticate(self.admin)
        response = self.client.get("/api/v1/collective-previews/department/week", {"university_id": self.w["u1"].pk, "rule_set_id": self.rule_set.pk})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json()["status"], "preview_unpublished")
        self.assertFalse(response.json()["is_final"])
        self.assertEqual(Decimal(response.json()["entries"][0]["contribution"]), 10)
        self.rule_set.refresh_from_db()
        self.assertEqual(self.rule_set.state, "draft")
        self.assertFalse(ContributionRuleApproval.objects.exists())

    def test_caps_and_weighted_eligible_awards_are_per_student_per_period(self):
        self.award(self.me, 8)
        self.award(self.peer, 4)
        self.award(self.other, 5, category="participation")
        self.award(self.foreign, 100)
        self.bind_open()
        rows = self.board()["entries"]
        self.assertEqual([(r["unit"]["id"], Decimal(r["contribution"])) for r in rows], [(self.w["physics"].pk, 18), (self.w["chemistry"].pk, 10)])
        self.assertEqual(Decimal(self.board("faculty")["entries"][0]["contribution"]), 28)
        self.assertFalse(self.board()["is_final"])

    def test_spending_adjustments_opening_and_other_periods_never_reduce_or_inflate_preview(self):
        self.award(self.me, 4)
        self.award(self.me, 90, when=lagos(2026, 11, 10))
        before = preview_collective(self.rule_set, university=self.w["u1"], scope="department", window=window_for_season(self.week))
        spend(self.me, 1, when=lagos(2026, 11, 4))
        adjust_xp(self.me, amount=100, reason="synthetic admin adjustment", actor=self.admin, idempotency_key="synthetic-adjust")
        after = preview_collective(self.rule_set, university=self.w["u1"], scope="department", window=window_for_season(self.week))
        self.assertEqual(before["entries"], after["entries"])
        self.assertEqual(Decimal(after["entries"][0]["contribution"]), 8)

    def test_suspended_students_and_quarantined_awards_are_excluded(self):
        held = self.award(self.me, 4)
        self.award(self.peer, 6)
        AccountStatus.objects.create(user=self.peer, state="suspended")
        quarantine_award(held, actor=self.admin, reason="synthetic hold")
        result = preview_collective(self.rule_set, university=self.w["u1"], scope="department", window=window_for_season(self.week))
        self.assertEqual(result["entries"], [])

    def test_university_override_and_foreign_scope_isolation(self):
        global_rule = self.approve()
        own = self.approve(self.draft(university=self.w["u1"]))
        self.assertEqual(get_active_rule_set(self.w["u1"]).pk, own.pk)
        self.assertEqual(get_active_rule_set(self.w["u2"]).pk, global_rule.pk)
        self.week = open_season(self.week, actor=self.admin, reason="unbound")
        self.assertEqual(self.client.get("/api/v1/collective-leaderboards/department/week", {"university_id": self.w["u2"].pk}).status_code, 404)

    def test_binding_cannot_change_after_open_or_revision(self):
        self.award(self.me, 4)
        self.bind_open()
        before = self.board()["entries"]
        revised = self.approve(self.draft(weight="5", cap=100))
        self.assertEqual(self.board()["entries"], before)
        with self.assertRaises(RuleSetError):
            bind_season_rules(self.week, self.w["u1"], revised, actor=self.admin, reason="mid-period change")
        with self.assertRaises(ImmutableRecordError):
            self.binding.save()

    def test_closed_results_remain_archived_after_late_awards_and_registry_rename(self):
        self.award(self.me, 4)
        self.bind_open()
        before = self.board()["entries"]
        close_season(self.week, actor=self.admin, reason="synthetic close")
        self.award(self.me, 50)
        result = self.board()  # deliberately passes a stale open-season object
        self.assertTrue(result["is_final"])
        self.assertEqual(result["entries"], before)
        self.assertEqual(CollectiveSnapshot.objects.count(), 2)
        with self.assertRaises(ImmutableRecordError):
            CollectiveSnapshot.objects.first().delete()

    def test_cross_department_cap_allocation_stays_pending_without_a_policy(self):
        self.award(self.me, 8)
        move(self.me, self.w["chemistry"], when=lagos(2026, 11, 4))
        self.award(self.me, 8, when=lagos(2026, 11, 5))
        self.bind_open()
        result = self.board()
        self.assertEqual(result["status"], "policy_pending")
        self.assertFalse(result["is_final"])
        self.assertEqual(result["entries"], [])
        close_season(self.week, actor=self.admin, reason="close with pending allocation")
        self.assertFalse(self.board()["is_final"])

    def test_lifetime_rule_version_aggregation_is_not_invented(self):
        body = self.client.get("/api/v1/collective-leaderboards/department/lifetime").json()
        self.assertEqual(body["status"], "policy_pending")
        self.assertEqual(body["entries"], [])


    def test_preview_permission_also_requires_staff(self):
        from django.contrib.auth.models import Permission
        self.me.user_permissions.add(Permission.objects.get(codename="preview_collective"))
        self.week = open_season(self.week, actor=self.admin, reason="synthetic preview period")
        path = "/api/v1/collective-previews/department/week"
        self.assertEqual(self.client.get(path, {"rule_set_id": self.rule_set.pk}).status_code, 403)
        self.me.is_staff = True
        self.me.save(update_fields=["is_staff"])
        self.assertEqual(self.client.get(path, {"rule_set_id": self.rule_set.pk}).status_code, 200)
