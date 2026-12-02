from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient
from common.models import FeatureFlag
from leaderboards.tests.board_helpers import make_world, student
from accounts.models import Friendship, Block, VisibilitySetting
from accounts.social import transition, can_view
from rest_framework.exceptions import NotFound
from notifications.models import InAppNotification


class SocialTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.world = make_world()
        self.user = student("social-a", self.world["physics"])
        self.peer = student("social-b", self.world["chemistry"])
        self.foreign = student("social-c", self.world["civil"])
        FeatureFlag.objects.filter(name="friends").update(enabled=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def open_discovery(self):
        VisibilitySetting.objects.create(user=self.peer, discoverability="university")

    def test_private_defaults_and_owner_patch_validation(self):
        self.assertEqual(self.client.get("/api/v1/me/visibility").data["profile"], "friends")
        self.assertEqual(self.client.get(f"/api/v1/students/{self.peer.pk}").status_code, 404)
        self.assertFalse(can_view(self.user, self.peer, "presence"))
        response = self.client.patch("/api/v1/me/visibility", {"profile": "university"}, format="json", HTTP_IDEMPOTENCY_KEY="visibility")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(VisibilitySetting.objects.get(user=self.user).profile, "university")
        self.assertEqual(self.client.patch("/api/v1/me/visibility", {"user_id": self.peer.pk}, format="json", HTTP_IDEMPOTENCY_KEY="inject").status_code, 400)

    def test_consent_transitions_and_replay(self):
        self.open_discovery()
        url = f"/api/v1/students/{self.peer.pk}/relationship"
        for _ in range(2):
            self.assertEqual(self.client.post(url, {"action": "request"}, format="json", HTTP_IDEMPOTENCY_KEY="request").status_code, 200)
        self.assertEqual(Friendship.objects.count(), 1)
        self.assertEqual(self.client.post(url, {"action": "accept"}, format="json", HTTP_IDEMPOTENCY_KEY="accept-own").status_code, 404)
        transition(self.peer, self.user.pk, "accept")
        self.assertTrue(can_view(self.user, self.peer))
        self.assertEqual(self.client.get(f"/api/v1/students/{self.peer.pk}").status_code, 200)
        transition(self.user, self.peer.pk, "remove")
        self.assertFalse(can_view(self.user, self.peer))

    def test_block_hides_both_directions_and_does_not_notify(self):
        self.open_discovery()
        transition(self.user, self.peer.pk, "request")
        transition(self.peer, self.user.pk, "accept")
        transition(self.user, self.peer.pk, "block")
        self.assertTrue(Block.objects.exists())
        self.assertFalse(can_view(self.peer, self.user))
        self.assertFalse(can_view(self.user, self.peer))
        self.assertEqual(self.client.get("/api/v1/me/friends").data["results"], [])
        with self.assertRaises(NotFound):
            transition(self.peer, self.user.pk, "request")
        self.assertFalse(InAppNotification.objects.exists())
        transition(self.user, self.peer.pk, "unblock")
        self.assertEqual(Friendship.objects.get().state, "removed")

    def test_cross_university_and_disabled_flag(self):
        with self.assertRaises(NotFound):
            transition(self.user, self.foreign.pk, "block")
        FeatureFlag.objects.filter(name="friends").update(enabled=False)
        self.assertEqual(self.client.get("/api/v1/me/friends").status_code, 404)

    def test_decline_and_cancel_require_correct_party(self):
        self.open_discovery()
        transition(self.user, self.peer.pk, "request")
        transition(self.peer, self.user.pk, "decline")
        transition(self.user, self.peer.pk, "request")
        with self.assertRaises(NotFound):
            transition(self.peer, self.user.pk, "cancel")
        transition(self.user, self.peer.pk, "cancel")
        self.assertEqual(Friendship.objects.get().state, "cancelled")
