from datetime import timedelta
from unittest import mock, skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from accounts.models import AccountStatus
from common.models import AuditLog, ImmutableRecordError
from events.models import Event, EventSchedule, EventRegistration
from events.serializers import EventSerializer
from events.services import EventError, EventFull, publish_event, record_attendance, register_event, retire_event
from quests.services import accept_quest, complete_quest
from quests.tests.helpers import QuestCase, QuestFixtureMixin
from xp.services import get_balance


class ParticipationTests(QuestCase):
    def setUp(self):
        super().setUp()
        self.legacy = Event.objects.create(title="Workshop", description="Practice", location="Hall", event_date=self.now)
        self.event = EventSchedule.objects.create(
            event=self.legacy, university=self.world["u1"], starts_at=self.now-timedelta(hours=1), ends_at=self.now+timedelta(hours=1),
            registration_starts_at=self.now-timedelta(days=1), registration_ends_at=self.now+timedelta(hours=1), capacity=1,
        )
        self.event = publish_event(self.event, actor=self.admin, reason="publish event")

    def post_register(self, user=None, data=None, key="register"):
        self.client.force_authenticate(user or self.user)
        return self.client.post(f"/api/v1/events/{self.event.pk}/register", data or {}, format="json", HTTP_IDEMPOTENCY_KEY=key)

    def test_registration_replays_without_consuming_capacity_twice(self):
        first = self.post_register()
        self.assertEqual(first.status_code, 201, first.data)
        second = self.post_register(key="second")
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.json()["id"], second.json()["id"])
        replay = self.post_register()
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(EventRegistration.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="event.register").count(), 1)

    def test_full_event_rejects_another_student(self):
        self.post_register()
        response = self.post_register(self.other)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(EventRegistration.objects.count(), 1)

    def test_auth_suspension_university_and_forged_attendance(self):
        anonymous = APIClient()
        self.assertEqual(anonymous.post(f"/api/v1/events/{self.event.pk}/register", {}, format="json").status_code, 401)
        self.assertEqual(self.post_register(self.foreign).status_code, 404)
        self.assertEqual(self.post_register(data={"attended_at": self.now.isoformat(), "verified": True}).status_code, 400)
        self.assertFalse(EventRegistration.objects.exists())
        AccountStatus.objects.create(user=self.user, state="suspended")
        self.assertEqual(self.post_register().status_code, 403)

    def test_registration_window_uses_exclusive_end(self):
        with mock.patch("django.utils.timezone.now", return_value=self.event.registration_starts_at-timedelta(seconds=1)):
            self.assertEqual(self.post_register().status_code, 400)
        with mock.patch("django.utils.timezone.now", return_value=self.event.registration_ends_at):
            self.assertEqual(self.post_register().status_code, 400)
        with mock.patch("django.utils.timezone.now", return_value=self.event.registration_starts_at):
            self.assertEqual(self.post_register().status_code, 201)

    def test_publish_requires_authored_registration_dates_and_permissions(self):
        another = Event.objects.create(title="Later", description="Later", location="Hall", event_date=self.now)
        event = EventSchedule.objects.create(event=another, university=self.world["u1"], starts_at=self.now, ends_at=self.now+timedelta(hours=2))
        with self.assertRaises(EventError):
            publish_event(event, actor=self.admin, reason="missing registration window")
        with self.assertRaises(EventError):
            publish_event(event, actor=self.user, reason="unauthorized")

    def test_verified_attendance_needs_permission_reason_and_actual_event_time(self):
        registration, _ = register_event(self.event, self.user)
        for actor, reason, instant in [(self.user, "self claim", self.now), (self.admin, "", self.now), (self.admin, "future", self.now+timedelta(minutes=1)), (self.admin, "outside", self.event.ends_at)]:
            with self.assertRaises(EventError):
                record_attendance(registration, actor=actor, reason=reason, attended_at=instant)
        registration.refresh_from_db()
        self.assertIsNone(registration.attended_at)
        verified = record_attendance(registration, actor=self.admin, reason="checked student at entrance", attended_at=self.now)
        self.assertEqual(verified.verified_by_id, self.admin.pk)
        record_attendance(registration, actor=self.admin, reason="retry", attended_at=self.now)
        self.assertEqual(AuditLog.objects.filter(action="event.attendance").count(), 1)
        with self.assertRaises(EventError):
            record_attendance(registration, actor=self.admin, reason="change time", attended_at=self.now-timedelta(minutes=1))
        verified.attended_at = self.now-timedelta(minutes=2)
        with self.assertRaises(ImmutableRecordError):
            verified.save()

    def test_combined_activities_list_is_personal_with_independent_event_pagination(self):
        self.post_register()
        self.client.force_authenticate(self.user)
        response = self.client.get("/api/v1/quests/for-me", {"events_page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertIn("next_cursor", response.json())
        events = response.json()["events"]
        self.assertIn("next_cursor", events)
        self.assertEqual(events["results"][0]["registration"]["id"], EventRegistration.objects.get().pk)
        self.client.force_authenticate(self.other)
        other = self.client.get("/api/v1/quests/for-me").json()["events"]["results"][0]
        self.assertIsNone(other["registration"])
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get("/api/v1/quests/for-me").json()["events"]["results"], [])

    def test_verified_attendance_completes_authored_quest_end_to_end(self):
        self.quest = self.make_quest(kind="event", target_type="event", target_id=self.event.pk, completion_rule={})
        self.publish()
        accept_quest(self.quest, self.user)
        registration, _ = register_event(self.event, self.user)
        record_attendance(registration, actor=self.admin, reason="present", attended_at=self.now)
        retire_event(self.event, actor=self.admin, reason="event ended")
        completed = complete_quest(self.quest, self.user, source_id=registration.pk)
        self.assertEqual(completed.state, "claimed")
        self.assertEqual(get_balance(self.user), 20)

    def test_retirement_stops_new_registrations_and_preserves_proofs(self):
        registration, _ = register_event(self.event, self.user)
        retire_event(self.event, actor=self.admin, reason="stop registration")
        self.assertEqual(self.post_register(self.other).status_code, 404)
        self.assertTrue(EventRegistration.objects.filter(pk=registration.pk).exists())
        with self.assertRaises(ImmutableRecordError):
            self.event.capacity = 999
            self.event.save()

    def test_legacy_response_shape_is_unchanged(self):
        self.assertEqual(set(EventSerializer(self.legacy).data), {"id", "title", "description", "location", "image", "event_date", "created_at"})

    def test_attendance_can_be_recorded_through_staff_admin(self):
        registration, _ = register_event(self.event, self.user)
        self.client.force_authenticate(user=None)
        self.client.force_login(self.admin)
        response = self.client.post(f"/admin/tps/events/eventregistration/{registration.pk}/change/", {"attendance_time": self.now.isoformat(), "reason": "checked ticket"})
        self.assertEqual(response.status_code, 302, response.context and response.context["adminform"].form.errors)
        registration.refresh_from_db()
        self.assertEqual(registration.verified_by_id, self.admin.pk)
        handler = admin.site._registry[EventRegistration]
        self.assertFalse(handler.has_change_permission(mock.Mock(user=self.admin), registration))

    def test_event_schedule_can_be_authored_published_and_previewed_in_admin(self):
        another = Event.objects.create(title="New", description="New", location="Hall", event_date=self.now)
        self.client.force_authenticate(user=None)
        self.client.force_login(self.admin)
        response = self.client.post("/admin/tps/events/eventschedule/add/", {
            "event": another.pk, "university": self.world["u1"].pk, "capacity": 5,
            "starts_at_0": "2026-11-03", "starts_at_1": "10:00:00", "ends_at_0": "2026-11-03", "ends_at_1": "15:00:00",
            "registration_starts_at_0": "2026-11-02", "registration_starts_at_1": "10:00:00", "registration_ends_at_0": "2026-11-03", "registration_ends_at_1": "14:00:00",
            "reason": "schedule workshop", "transition": "publish",
        })
        self.assertEqual(response.status_code, 302, response.context and response.context["adminform"].form.errors)
        event = EventSchedule.objects.get(event=another)
        self.assertEqual(event.state, "published")
        self.assertContains(self.client.get(f"/admin/tps/events/eventschedule/{event.pk}/change/"), "Student-facing preview")


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row locks required")
class ConcurrentCapacityTests(QuestFixtureMixin, TransactionTestCase):
    def test_last_place_cannot_be_taken_twice(self):
        event = Event.objects.create(title="One place", description="Capacity", location="Hall", event_date=self.now)
        schedule = EventSchedule.objects.create(event=event, university=self.world["u1"], starts_at=self.now, ends_at=self.now+timedelta(hours=1), registration_starts_at=self.now-timedelta(hours=1), registration_ends_at=self.now+timedelta(hours=1), capacity=1)
        publish_event(schedule, actor=self.admin, reason="publish")
        gate = Barrier(2)

        def register(user):
            close_old_connections()
            try:
                gate.wait(timeout=10)
                try:
                    register_event(schedule, user)
                    return "registered"
                except EventFull:
                    return "full"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(register, self.user)
            second = executor.submit(register, self.other)
            self.assertCountEqual([first.result(timeout=30), second.result(timeout=30)], ["registered", "full"])
        self.assertEqual(EventRegistration.objects.filter(event=schedule).count(), 1)
