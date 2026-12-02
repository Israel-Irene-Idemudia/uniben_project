from unittest.mock import patch
from django.test import TestCase
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient
from common.models import FeatureFlag, ImmutableRecordError
from leaderboards.tests.board_helpers import make_world, student, rule
from notifications.models import InAppNotification
from xp.models import Badge, StudentBadge
from xp.services import award_xp
from xp.badges import evaluate, catalogue


class BadgeTests(TestCase):
    def setUp(self):
        self.world = make_world()
        self.user = student("badge-student", self.world["physics"])
        self.foreign = student("badge-foreign", self.world["civil"])
        FeatureFlag.objects.filter(name="badges").update(enabled=True)
        rule("badge_test")
        self.badge = Badge.objects.create(code="authored", name="Synthetic badge", is_active=True,
                                        criteria={"action": "badge_test", "metric": "count", "target": 2})

    def earn(self, key):
        return award_xp(self.user, action_code="badge_test", source_feature="test", source_record_id=key)

    def test_once_only_with_trigger_and_notification_and_profile(self):
        first = self.earn("one")
        self.assertFalse(StudentBadge.objects.exists())
        result = self.earn("two")
        evaluate(self.user)
        self.earn("two")
        row = StudentBadge.objects.get()
        self.assertEqual(row.trigger_id, result.entry.pk)
        self.assertEqual(InAppNotification.objects.filter(notification_type="badge").count(), 1)
        client = APIClient()
        client.force_authenticate(self.user)
        self.assertTrue(client.get("/api/v1/me/badges").data["results"][0]["earned"])
        from accounts.v1_profile import public_profile, profile_for
        self.assertEqual(public_profile(profile_for(self.user))["badges"][0]["code"], "authored")
        with self.assertRaises(ImmutableRecordError):
            StudentBadge.objects.all().delete()

    def test_secret_and_tenant_scope_and_flag(self):
        self.badge.secret = True
        self.badge.university = self.world["u1"]
        self.badge.save()
        self.assertEqual(catalogue(self.user), [])
        self.earn("one")
        self.earn("two")
        self.assertTrue(catalogue(self.user)[0]["earned"])
        self.assertEqual(catalogue(self.foreign), [])
        FeatureFlag.objects.filter(name="badges").update(enabled=False)
        self.assertEqual(catalogue(self.user), [])

    def test_bad_config_and_awarded_criteria_are_rejected(self):
        with self.assertRaises(ValidationError):
            Badge.objects.create(code="invalid", name="Invalid", criteria={"target": True})
        self.earn("one")
        self.earn("two")
        self.badge.criteria["target"] = 9
        with self.assertRaises(ValidationError):
            self.badge.save()

    def test_notification_failure_rolls_back_award_and_source(self):
        self.earn("one")
        with patch("notifications.inbox.create_notification", side_effect=RuntimeError("test")):
            with self.assertRaises(RuntimeError):
                self.earn("two")
        self.assertFalse(StudentBadge.objects.exists())
        self.assertEqual(catalogue(self.user)[0]["progress"]["current"], 1)

    def test_feed_revalidates_owned_badge_and_disabled_flag(self):
        from common.services import set_setting
        from news.feed import assemble_feed, current_feed
        set_setting("feed.item_cap", 10, actor=None, reason="Synthetic")
        set_setting("feed.presentation", {"badge": {"order": 1, "duration_seconds": 5}}, actor=None, reason="Synthetic")
        self.earn("one")
        self.earn("two")
        assemble_feed(self.user)
        self.assertEqual(current_feed(self.user)["results"][0]["kind"], "badge")
        self.assertEqual(current_feed(self.foreign)["results"], [])
        FeatureFlag.objects.filter(name="badges").update(enabled=False)
        self.assertEqual(current_feed(self.user)["results"], [])
