from unittest import mock
from common.services import set_setting
from news.test_publication import NewsFixture
from .inbox import create_notification, preference_for
from .models import PushDevice, InAppNotification
from .delivery import deliver, PushDeliveryError, scan_triggers


class DeliveryTests(NewsFixture):
    def setUp(self):
        super().setUp()
        for key, value in [("notifications.delivery_enabled", True), ("notifications.push_timeout_seconds", 5), ("notifications.max_daily", 1)]:
            set_setting(key, value, actor=self.admin, reason="Synthetic delivery fixture")
        PushDevice.objects.create(user=self.user, token="synthetic-device", platform="android")

    def notice(self, key):
        return create_notification(user=self.user, category="quest", title="Synthetic", message="Synthetic", key=key)

    def test_failed_push_keeps_inbox_and_retry_uses_same_provider_key(self):
        row = self.notice("retry")
        with mock.patch("notifications.delivery.send_onesignal_notification", side_effect=[RuntimeError("private provider error"), {"id": "synthetic-provider-id"}]) as sender:
            with self.assertRaises(PushDeliveryError):
                deliver(row.pk)
            self.assertTrue(InAppNotification.objects.filter(pk=row.pk).exists())
            self.assertEqual(deliver(row.pk)["state"], "sent")
            self.assertEqual(deliver(row.pk)["state"], "sent")
            self.assertEqual(sender.call_count, 2)
            self.assertEqual(sender.call_args_list[0].kwargs["idempotency_key"], sender.call_args_list[1].kwargs["idempotency_key"])
            self.assertEqual(sender.call_args.kwargs["external_ids"], [str(self.user.pk)])

    def test_opt_out_and_daily_cap_suppress_push_not_inbox(self):
        first, second = self.notice("first"), self.notice("second")
        with mock.patch("notifications.delivery.send_onesignal_notification", return_value={"id": "synthetic"}) as sender:
            self.assertEqual(deliver(first.pk)["state"], "sent")
            self.assertEqual(deliver(second.pk)["reason"], "daily_cap")
            self.assertEqual(sender.call_count, 1)
        prefs = preference_for(self.user)
        prefs.disabled_categories = ["quest"]
        prefs.save()
        with mock.patch("notifications.delivery.send_onesignal_notification") as sender:
            self.assertEqual(deliver(self.notice("opted-out").pk)["reason"], "opted_out")
            sender.assert_not_called()
        self.assertEqual(InAppNotification.objects.count(), 3)

    def test_unconfigured_trigger_windows_create_no_guessed_nudges(self):
        self.assertEqual(scan_triggers(), {"created": 0})


from datetime import timedelta
from django.test import TestCase
from quests.tests.helpers import QuestFixtureMixin
from quests.services import accept_quest
from events.models import Event, EventSchedule, EventRegistration


class TriggerTests(QuestFixtureMixin, TestCase):
    def test_expiring_accepted_quest_is_deduped_and_opt_out_keeps_inbox(self):
        self.publish()
        accept_quest(self.quest, self.user)
        prefs = preference_for(self.user)
        prefs.disabled_categories = ["quest"]
        prefs.save()
        set_setting("notifications.lead_seconds", {"quest": 86401}, actor=self.admin, reason="Synthetic lead fixture only")
        self.assertEqual(scan_triggers()["created"], 1)
        self.assertEqual(scan_triggers()["created"], 0)
        self.assertEqual(InAppNotification.objects.filter(user=self.user, notification_type="quest").count(), 1)

    def test_event_trigger_only_targets_verified_registered_university_audience(self):
        event = Event.objects.create(title="Synthetic", description="Fixture", location="Synthetic", event_date=self.now+timedelta(hours=1))
        scheduled = EventSchedule.objects.create(event=event, university=self.world["u1"], starts_at=self.now+timedelta(hours=1), ends_at=self.now+timedelta(hours=2), registration_starts_at=self.now-timedelta(hours=1), registration_ends_at=self.now+timedelta(minutes=30), state="published")
        set_setting("notifications.lead_seconds", {"event": 7200}, actor=self.admin, reason="Synthetic lead fixture only")
        self.assertEqual(scan_triggers()["created"], 0)
        EventRegistration.objects.create(event=scheduled, user=self.user)
        self.assertEqual(scan_triggers()["created"], 1)
        self.assertFalse(InAppNotification.objects.exclude(user=self.user).exists())
