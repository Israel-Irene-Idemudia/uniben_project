from datetime import time
from zoneinfo import ZoneInfo
from datetime import datetime
from common.services import set_setting
from news.test_publication import NewsFixture
from .inbox import create_notification, preference_for, push_eligibility
from .models import InAppNotification, PushDevice


class InboxTests(NewsFixture):
    def notification(self, key="synthetic", **extra):
        return create_notification(user=self.user, category="quest", title="Synthetic", message="Synthetic inbox", key=key, **extra)

    def test_inbox_is_owned_and_event_deduped_without_push(self):
        first = self.notification()
        self.assertEqual(self.notification().pk, first.pk)
        self.assertEqual(InAppNotification.objects.count(), 1)
        response = self.client.get("/api/v1/notifications")
        self.assertEqual(response.data["results"][0]["id"], first.pk)
        self.assertFalse(response.data["results"][0]["is_read"])
        self.assertNotIn("dedupe_key", response.data["results"][0])
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get("/api/v1/notifications").data["results"], [])
        self.assertEqual(self.client.post(f"/api/v1/notifications/{first.pk}/read", {}, format="json", HTTP_IDEMPOTENCY_KEY="read").status_code, 404)

    def test_read_is_explicit_and_retry_preserves_first_timestamp(self):
        row = self.notification()
        url = f"/api/v1/notifications/{row.pk}/read"
        first = self.client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="read")
        self.assertTrue(first.data["is_read"])
        self.assertEqual(self.client.post(url, {}, format="json", HTTP_IDEMPOTENCY_KEY="read").data, first.data)

    def test_preferences_are_owned_and_validate_quiet_window(self):
        endpoint = "/api/v1/me/notification-preferences"
        self.assertEqual(self.client.patch(endpoint, {"quiet_start": "22:00"}, format="json").status_code, 400)
        response = self.client.patch(endpoint, {"quiet_start": "22:00", "quiet_end": "07:00", "daily_cap": 0, "disabled_categories": ["quest"]}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["daily_cap"], 0)
        self.assertEqual(self.client.patch(endpoint, {"user_id": self.foreign.pk}, format="json").status_code, 400)

    def test_caps_quiet_opt_out_and_security_exemption_do_not_remove_inbox(self):
        row = self.notification()
        PushDevice.objects.create(user=self.user, token="synthetic-subscription", platform="android")
        prefs = preference_for(self.user)
        prefs.quiet_start, prefs.quiet_end = time(22), time(7)
        prefs.save()
        now = datetime(2026, 11, 1, 23, tzinfo=ZoneInfo("Africa/Lagos"))
        self.assertEqual(push_eligibility(row, now), "quiet_hours")
        prefs.disabled_categories = ["quest"]
        prefs.save()
        self.assertEqual(push_eligibility(row, now), "opted_out")
        security = self.notification(key="security", security=True)
        self.assertIsNone(push_eligibility(security, now))
        prefs.disabled_categories, prefs.quiet_start, prefs.quiet_end = [], None, None
        prefs.save()
        set_setting("notifications.max_daily", 0, actor=self.admin, reason="Synthetic cap fixture")
        self.assertEqual(push_eligibility(row, now), "daily_cap")
        self.assertEqual(InAppNotification.objects.count(), 2)

    def test_device_token_not_returned_or_transferable(self):
        body = {"token": "synthetic-private-token", "platform": "ios"}
        response = self.client.post("/api/v1/devices/push-token", body, format="json", HTTP_IDEMPOTENCY_KEY="device")
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("token", response.data)
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.post("/api/v1/devices/push-token", body, format="json", HTTP_IDEMPOTENCY_KEY="device").status_code, 409)
