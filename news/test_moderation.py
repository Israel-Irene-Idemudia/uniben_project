from common.models import AuditLog, ImmutableRecordError
from accounts.account_state import get_account_state, SUSPENDED
from notifications.models import InAppNotification
from .models import Report, ModerationAction, AppealOutcome
from .moderation import create_report, moderate, decide_appeal
from .test_publication import NewsFixture


class ModerationTests(NewsFixture):
    def report(self, kind, pk):
        return create_report(self.user, {"category": "Synthetic concern", "target_type": kind, "target_id": str(pk), "description": "Private synthetic report body"})

    def test_report_is_scoped_and_hidden_content_disappears_without_deletion(self):
        item = self.publish()
        report = self.report("news", item.pk)
        self.assertEqual(self.client.get("/api/v1/moderation/reports").status_code, 403)
        action = moderate(report.pk, actor=self.admin, action="hide", reason="Synthetic reviewed hide")
        self.assertEqual(self.client.get(f"/api/v1/news/{item.pk}").status_code, 404)
        self.assertTrue(type(item).objects.filter(pk=item.pk).exists())
        with self.assertRaises(ImmutableRecordError):
            action.reason = "Overwrite"
            action.save()
        self.assertTrue(AuditLog.objects.filter(action="moderation.hide", actor=self.admin, reason="Synthetic reviewed hide").exists())

    def test_cross_university_report_target_and_unreasoned_actions_are_rejected(self):
        from rest_framework.exceptions import NotFound, ValidationError, PermissionDenied
        item = self.publish(university=self.world["u2"])
        with self.assertRaises(NotFound): self.report("news", item.pk)
        own = self.report("user", self.user.pk)
        with self.assertRaises(PermissionDenied): moderate(own.pk, actor=self.user, action="dismiss", reason="Unauthorized")
        with self.assertRaises(ValidationError): moderate(own.pk, actor=self.admin, action="dismiss", reason=" ")
        with self.assertRaises(ValidationError): moderate(own.pk, actor=self.admin, action="suspend_feature", reason="Not defined")

    def test_warning_uses_public_message_not_private_reason(self):
        row = self.report("user", self.user.pk)
        moderate(row.pk, actor=self.admin, action="warn", reason="Private case evidence", public_message="Public warning")
        notice = InAppNotification.objects.get(user=self.user)
        self.assertEqual(notice.message, "Public warning")
        self.assertTrue(notice.is_security)

    def test_suspended_owner_can_appeal_but_not_use_social_apis(self):
        report = self.report("user", self.user.pk)
        action = moderate(report.pk, actor=self.admin, action="suspend_account", reason="Synthetic verified case")
        self.assertEqual(get_account_state(self.user), SUSPENDED)
        self.assertEqual(self.client.get("/api/v1/feed").status_code, 403)
        response = self.client.post("/api/v1/appeals", {"action_id": action.pk, "message": "Synthetic appeal"}, format="json", HTTP_IDEMPOTENCY_KEY="appeal")
        self.assertEqual(response.status_code, 201)
        outcome = decide_appeal(response.data["id"], self.admin, "reviewed", "Human review recorded")
        self.assertTrue(AppealOutcome.objects.filter(pk=outcome.pk).exists())
        self.assertEqual(self.client.get("/api/v1/appeals").data["results"][0]["outcome"], "reviewed")
        self.assertEqual(get_account_state(self.user), SUSPENDED)
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.post("/api/v1/appeals", {"action_id": action.pk, "message": "Foreign"}, format="json", HTTP_IDEMPOTENCY_KEY="appeal").status_code, 404)

    def test_moderation_http_is_idempotent_and_staff_only(self):
        report = self.report("news", self.publish().pk)
        url = f"/api/v1/moderation/reports/{report.pk}/action"
        self.client.force_authenticate(self.admin)
        body = {"action": "dismiss", "reason": "Synthetic reviewed dismissal"}
        one = self.client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="moderation")
        two = self.client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="moderation")
        self.assertEqual(one.status_code, 201)
        self.assertEqual(one.data, two.data)
        self.assertEqual(ModerationAction.objects.count(), 1)

    def test_event_hide_applies_to_legacy_and_v1_without_erasing_participation(self):
        from datetime import timedelta
        from events.models import Event, EventSchedule
        from events.views import visible_legacy_events
        from events.services import available_events
        event = Event.objects.create(title="Synthetic event", description="Fixture", location="Synthetic", event_date=self.now+timedelta(hours=1))
        schedule = EventSchedule.objects.create(event=event, university=self.world["u1"], state="published", starts_at=self.now+timedelta(hours=1), ends_at=self.now+timedelta(hours=2))
        report = self.report("event", schedule.pk)
        moderate(report.pk, actor=self.admin, action="hide", reason="Synthetic content safety")
        self.assertFalse(available_events(self.user).filter(pk=schedule.pk).exists())
        self.assertFalse(visible_legacy_events().filter(pk=event.pk).exists())
        self.assertTrue(Event.objects.filter(pk=event.pk).exists())
