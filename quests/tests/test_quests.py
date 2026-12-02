from datetime import timedelta
from unittest import mock, skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection, close_old_connections
from django.test import TransactionTestCase

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from rest_framework.test import APIClient

from accounts.models import AccountStatus, UserProfile
from common.models import AuditLog, ImmutableRecordError
from core.models import Level
from events.models import Event, EventSchedule, EventRegistration
from quests.models import QuestProgress
from quests.serializers import QuestSerializer
from quests.services import QuestError, accept_quest, activities_for, available_quests, complete_quest, publish_quest, retire_quest
from xp.models import XPLedgerEntry, XPRule
from xp.services import get_balance

from .helpers import QuestCase, QuestFixtureMixin


class QuestAuthoringTests(QuestCase):
    def test_draft_hidden_and_publish_audited_and_config_frozen(self):
        self.assertFalse(available_quests(self.user).exists())
        self.publish()
        self.assertEqual(list(available_quests(self.user)), [self.quest])
        self.assertTrue(AuditLog.objects.filter(action="quest.publish").exists())
        self.quest.reward_xp = 900
        with self.assertRaises(ImmutableRecordError):
            self.quest.save()
        for change in [lambda: type(self.quest).objects.filter(pk=self.quest.pk).update(reward_xp=900), lambda: self.quest.delete()]:
            with self.assertRaises(ImmutableRecordError):
                change()

    def test_authoring_needs_permission_and_reason(self):
        with self.assertRaises(QuestError):
            publish_quest(self.quest, actor=self.user, reason="unauthorized")
        with self.assertRaises(QuestError):
            publish_quest(self.quest, actor=self.admin, reason=" ")
        self.assertFalse(AuditLog.objects.filter(action="quest.publish").exists())

    def test_unsupported_targets_repeat_and_group_fail_closed(self):
        for field, value in [("target_type", "poi"), ("target_type", "course"), ("target_type", "classroom"), ("repeatable", True), ("kind", "group")]:
            setattr(self.quest, field, value)
            self.quest.save()
            with self.assertRaises(QuestError):
                self.publish()
            setattr(self.quest, field, {"target_type": "past_questions", "repeatable": False, "kind": "daily"}[field])
        self.quest.save()

    def test_unpublished_past_questions_target_cannot_be_published(self):
        self.exam.is_published = False
        self.exam.save(update_fields=["is_published"])
        with self.assertRaises(QuestError):
            self.publish()

    def test_completion_rule_must_be_explicit_and_valid(self):
        for rule in [{}, {"minimum_score": "NaN"}, {"minimum_score": -1}, {"minimum_score": 2, "client_completed": True}]:
            self.quest.completion_rule = rule
            self.quest.save()
            with self.assertRaises(QuestError):
                self.publish()

    def test_foreign_target_and_audience_are_rejected(self):
        self.quest.university = self.world["u2"]
        self.quest.save()
        with self.assertRaises(QuestError):
            self.publish()
        self.quest.university = self.world["u1"]
        self.quest.faculty = self.world["eng"]
        with self.assertRaises(ValidationError):
            self.quest.full_clean()

    def test_retirement_hides_available_quest_but_preserves_owned_progress(self):
        self.publish()
        accept_quest(self.quest, self.user)
        retire_quest(self.quest, actor=self.admin, reason="retire")
        self.assertFalse(available_quests(self.user).exists())
        self.assertTrue(activities_for(self.user).filter(pk=self.quest.pk).exists())
        with self.assertRaises(QuestError):
            complete_quest(self.quest, self.user, source_id=self.proof.pk)

    def test_admin_publishes_and_previews_without_a_deploy(self):
        self.client.force_authenticate(user=None)
        self.client.force_login(self.admin)
        response = self.client.post(f"/admin/tps/quests/quest/{self.quest.pk}/change/", {
            "title": self.quest.title, "description": self.quest.description, "kind": "discovery", "university": self.quest.university_id,
            "target_type": "past_questions", "target_id": self.exam.pk, "completion_rule": '{"minimum_score":"2"}', "reward_xp": 20,
            "starts_at_0": "2026-11-02", "starts_at_1": "00:00:00", "ends_at_0": "2026-11-05", "ends_at_1": "00:00:00",
            "reason": "publish author data", "transition": "publish",
        })
        self.assertEqual(response.status_code, 302, response.context and response.context["adminform"].form.errors)
        self.quest.refresh_from_db()
        self.assertEqual(self.quest.state, "published")
        page = self.client.get(f"/admin/tps/quests/quest/{self.quest.pk}/change/")
        self.assertContains(page, "Student-facing preview")


class QuestAudienceTests(QuestCase):
    def test_university_department_faculty_and_level_filters(self):
        self.quest.faculty = self.world["science"]
        self.quest.department = self.world["physics"]
        self.quest.min_academic_level, self.quest.max_academic_level = 100, 200
        self.quest.save()
        self.publish()
        self.assertTrue(available_quests(self.user).exists())
        self.assertFalse(available_quests(self.other).exists())
        self.assertFalse(available_quests(self.foreign).exists())
        UserProfile.objects.filter(user=self.user).update(level=None)
        self.assertFalse(available_quests(self.user).exists())

    def test_window_is_inclusive_start_exclusive_end_and_expired_state_is_readable(self):
        self.publish()
        with mock.patch("django.utils.timezone.now", return_value=self.quest.starts_at):
            self.assertTrue(available_quests(self.user).exists())
            accept_quest(self.quest, self.user)
        with mock.patch("django.utils.timezone.now", return_value=self.quest.ends_at):
            self.assertFalse(available_quests(self.user).exists())
            response = self.client.get("/api/v1/quests/for-me")
            self.assertEqual(response.json()["results"][0]["progress"]["state"], "expired")
            with self.assertRaises(QuestError):
                complete_quest(self.quest, self.user, source_id=self.proof.pk)

    def test_missing_profile_and_unrecognised_level_fail_closed(self):
        bare = get_user_model().objects.create_user("bare")
        self.assertFalse(available_quests(bare).exists())
        self.quest.min_academic_level = 100
        self.quest.save()
        self.publish()
        Level.objects.filter(pk=self.level.pk).update(name="Unknown")
        self.assertFalse(available_quests(self.user).exists())


class QuestCompletionTests(QuestCase):
    def setUp(self):
        super().setUp()
        self.publish()

    def test_accept_and_complete_replay_with_different_keys_awards_once(self):
        self.assertEqual(self.post("accept").status_code, 200)
        self.assertEqual(self.post("accept", key="accept-again").status_code, 200)
        first = self.post("complete", {"source_id": self.proof.pk})
        self.assertEqual(first.status_code, 200, first.data)
        replay = self.post("complete", {"source_id": self.proof.pk}, key="new-key")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(first.json()["state"], "claimed")
        self.assertEqual(first.json()["awarded_xp"], 20)
        self.assertEqual(QuestProgress.objects.count(), 1)
        self.assertEqual(XPLedgerEntry.objects.filter(source_feature="quests").count(), 1)
        self.assertEqual(get_balance(self.user), 20)
        self.assertEqual(AuditLog.objects.filter(action="quest.complete").count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="quest.claim").count(), 1)

    def test_http_replay_and_key_conflict(self):
        self.post("accept")
        self.post("complete", {"source_id": self.proof.pk})
        response = self.post("complete", {"source_id": self.proof.pk})
        self.assertEqual(response["Idempotent-Replayed"], "true")
        self.assertEqual(self.post("complete", {"source_id": self.proof.pk+1}).status_code, 409)

    def test_owned_legacy_session_token_is_supported(self):
        self.post("accept")
        response = self.post("complete", {"source_token": self.proof.token})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(QuestProgress.objects.get().session_id, self.proof.pk)

    def test_no_accept_no_reward_and_rejection_is_logged(self):
        response = self.post("complete", {"source_id": self.proof.pk})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(AuditLog.objects.filter(action="quest.reject").exists())
        self.assertEqual(get_balance(self.user), 0)

    def test_foreign_owned_source_wrong_target_and_unfinished_session_rejected(self):
        self.post("accept")
        sources = [self.make_session(student=self.other), self.make_session(status="in_progress"), self.make_session(score=1), self.make_session(submitted_at=self.quest.ends_at)]
        for source in sources:
            response = self.post("complete", {"source_id": source.pk}, key=f"invalid-{source.pk}")
            self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(XPLedgerEntry.objects.filter(source_feature="quests").count(), 0)
        progress = QuestProgress.objects.get()
        self.assertEqual(progress.state, "in_progress")
        self.assertIsNone(progress.session_id)
        self.assertEqual(AuditLog.objects.filter(action="quest.reject").count(), len(sources))

    def test_client_xp_flags_and_malformed_payload_never_award(self):
        self.post("accept")
        for n, payload in enumerate([{"source_id": self.proof.pk, "xp": 999}, {"completed": True}, [1, 2], {"source_id": 0}, {"source_id": self.proof.pk, "source_token": self.proof.token}]):
            response = self.client.post(f"/api/v1/quests/{self.quest.pk}/complete", payload, format="json", HTTP_IDEMPOTENCY_KEY=f"bad-{n}")
            self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(get_balance(self.user), 0)
        self.assertEqual(AuditLog.objects.filter(action="quest.reject").count(), 5)

    def test_failed_request_releases_idempotency_key_for_corrected_proof(self):
        self.post("accept")
        self.assertEqual(self.post("complete", {"source_id": 999999}).status_code, 400)
        self.assertEqual(self.post("complete", {"source_id": self.proof.pk}).status_code, 200)

    def test_disabled_reward_rule_rolls_back_completion(self):
        self.post("accept")
        XPRule.objects.filter(action_code="quest_complete").update(is_active=False)
        response = self.post("complete", {"source_id": self.proof.pk})
        self.assertEqual(response.status_code, 409)
        progress = QuestProgress.objects.get()
        self.assertEqual(progress.state, "in_progress")
        self.assertIsNone(progress.completed_at)
        self.assertFalse(AuditLog.objects.filter(action="quest.complete").exists())
        XPRule.objects.filter(action_code="quest_complete").update(is_active=True)
        self.assertEqual(self.post("complete", {"source_id": self.proof.pk}).status_code, 200)

    def test_reward_obeys_existing_daily_cap_and_cannot_be_reclaimed(self):
        XPRule.objects.filter(action_code="quest_complete").update(daily_cap=7)
        self.post("accept")
        response = self.post("complete", {"source_id": self.proof.pk})
        self.assertEqual(response.json()["awarded_xp"], 7)
        different = self.make_session()
        self.assertEqual(self.post("complete", {"source_id": different.pk}, key="different").status_code, 400)
        self.assertEqual(get_balance(self.user), 7)

    def test_listing_is_personal_paginated_and_has_no_mutations(self):
        before = QuestProgress.objects.count()
        response = self.client.get("/api/v1/quests/for-me", {"page_size": 1})
        self.assertEqual(response.status_code, 200)
        self.assertIn("next_cursor", response.json())
        self.assertEqual(response.json()["results"][0]["progress"]["state"], "available")
        self.assertEqual(QuestProgress.objects.count(), before)
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get("/api/v1/quests/for-me").json()["results"], [])
        self.assertEqual(self.post("accept").status_code, 404)

    def test_authentication_suspension_and_idempotency_are_required(self):
        anonymous = APIClient()
        self.assertEqual(anonymous.get("/api/v1/quests/for-me").status_code, 401)
        self.assertEqual(self.client.post(f"/api/v1/quests/{self.quest.pk}/accept", {}, format="json").status_code, 400)
        AccountStatus.objects.create(user=self.user, state="suspended")
        self.assertEqual(self.client.get("/api/v1/quests/for-me").status_code, 403)
        self.assertEqual(self.post("accept").status_code, 403)


class EventProofTests(QuestCase):
    def setUp(self):
        super().setUp()
        legacy = Event.objects.create(title="Workshop", description="Attend", location="Hall", event_date=self.now)
        self.event = EventSchedule.objects.create(event=legacy, university=self.world["u1"], starts_at=self.now-timedelta(hours=1), ends_at=self.now+timedelta(hours=1), state="published")
        self.quest = self.make_quest(kind="event", target_type="event", target_id=self.event.pk, completion_rule={})
        self.publish()
        self.registration = EventRegistration.objects.create(event=self.event, user=self.user)
        self.post("accept")

    def test_student_cannot_self_declare_attendance(self):
        response = self.post("complete", {"source_id": self.registration.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(get_balance(self.user), 0)

    def test_verified_owned_attendance_awards_once(self):
        self.registration.attended_at = self.now-timedelta(minutes=10)
        self.registration.verified_by = self.admin
        self.registration.save()
        response = self.post("complete", {"source_id": self.registration.pk})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(QuestProgress.objects.get().attendance_id, self.registration.pk)
        self.assertEqual(get_balance(self.user), 20)

    def test_another_students_attendance_is_rejected(self):
        other = EventRegistration.objects.create(event=self.event, user=self.other, attended_at=self.now, verified_by=self.admin)
        self.assertEqual(self.post("complete", {"source_id": other.pk}).status_code, 400)


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row locks required")
class ConcurrentQuestTests(QuestFixtureMixin, TransactionTestCase):
    def test_parallel_completions_write_one_reward(self):
        XPRule.objects.get_or_create(action_code="quest_complete", defaults={"amount": 10, "daily_cap": 100})
        self.publish()
        accept_quest(self.quest, self.user)
        gate = Barrier(2)

        def complete():
            close_old_connections()
            try:
                gate.wait(timeout=10)
                return complete_quest(self.quest, self.user, source_id=self.proof.pk).ledger_entry_id
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, second = executor.submit(complete), executor.submit(complete)
            self.assertEqual(first.result(timeout=30), second.result(timeout=30))
        self.assertEqual(XPLedgerEntry.objects.filter(source_feature="quests").count(), 1)
