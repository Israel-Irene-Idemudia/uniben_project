"""Audited event publication, capacity and staff attendance (BE-07.5/7)."""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.account_state import ACTIVE, get_account_state
from accounts.models import UserProfile
from common.services import log_audit
from seasons.services import LAGOS
from .models import EventSchedule, EventRegistration


class EventError(Exception):
    pass


class EventFull(EventError):
    pass


def _reason(reason: str) -> str:
    if not reason or not reason.strip():
        raise EventError("A reason is required.")
    return reason.strip()


def user_university(user):
    return UserProfile.objects.filter(user=user).values_list("faculty__university_id", flat=True).first()


def available_events(user):
    from news.models import HiddenContent
    if get_account_state(user) != ACTIVE:
        return EventSchedule.objects.none()
    university_id = user_university(user)
    if university_id is None:
        return EventSchedule.objects.none()
    return EventSchedule.objects.filter(university_id=university_id, state="published", ends_at__gt=timezone.now()).exclude(pk__in=HiddenContent.objects.filter(kind="event").values("object_id")).select_related("event")


def check_publishable(event: EventSchedule) -> None:
    if event.state != "draft":
        raise EventError("Only a draft event schedule can be published.")
    if event.registration_starts_at is None or event.registration_ends_at is None:
        raise EventError("Configure an explicit registration window before publishing.")
    try:
        event.full_clean()
    except ValidationError as exc:
        raise EventError(str(exc))


def publish_event(event: EventSchedule, *, actor, reason: str) -> EventSchedule:
    reason = _reason(reason)
    if not actor or not actor.has_perm("events.change_eventschedule"):
        raise EventError("Event authoring permission is required.")
    with transaction.atomic():
        event = EventSchedule.objects.select_for_update().get(pk=event.pk)
        check_publishable(event)
        event.state = "published"
        event.save(update_fields=["state"])
        log_audit(actor=actor, action="event.publish", target_type="EventSchedule", target_id=event.pk, reason=reason)
        return event


def retire_event(event: EventSchedule, *, actor, reason: str) -> EventSchedule:
    reason = _reason(reason)
    if not actor or not actor.has_perm("events.change_eventschedule"):
        raise EventError("Event authoring permission is required.")
    with transaction.atomic():
        event = EventSchedule.objects.select_for_update().get(pk=event.pk)
        if event.state == "retired":
            return event
        event.state = "retired"
        event.save(update_fields=["state"])
        log_audit(actor=actor, action="event.retire", target_type="EventSchedule", target_id=event.pk, reason=reason)
        return event


def register_event(event: EventSchedule, user):
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        event = EventSchedule.objects.select_for_update().get(pk=event.pk)
        if get_account_state(user) != ACTIVE or event.university_id != user_university(user) or event.state != "published":
            raise EventError("This event is not available to you.")
        existing = EventRegistration.objects.filter(event=event, user=user).first()
        if existing:
            return existing, False
        now = timezone.now()
        if not event.registration_starts_at or not event.registration_ends_at or not event.registration_starts_at <= now < event.registration_ends_at or now >= event.ends_at:
            raise EventError("Registration is not open.")
        if event.capacity is not None and event.registrations.count() >= event.capacity:
            raise EventFull("This event has reached its capacity.")
        registration = EventRegistration.objects.create(event=event, user=user)
        log_audit(actor=user, action="event.register", target_type="EventSchedule", target_id=event.pk, reason="Student registered in the configured window.", after={"registration_id": registration.pk})
        return registration, True


def can_record_attendance(actor) -> bool:
    return bool(actor and actor.is_active and actor.is_staff and actor.has_perm("events.record_event_attendance"))


def record_attendance(registration: EventRegistration, *, actor, reason: str, attended_at=None) -> EventRegistration:
    reason = _reason(reason)
    if not can_record_attendance(actor):
        raise EventError("Verified attendance permission is required.")
    attended_at = attended_at or timezone.now()
    if timezone.is_naive(attended_at):
        attended_at = timezone.make_aware(attended_at, LAGOS)
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=registration.user_id)
        event = EventSchedule.objects.select_for_update().get(pk=registration.event_id)
        registration = EventRegistration.objects.select_for_update().get(pk=registration.pk)
        if event.state == "draft" or not event.starts_at <= attended_at < event.ends_at or attended_at > timezone.now():
            raise EventError("Attendance must refer to a past/current instant inside the published event window.")
        if registration.attended_at is not None:
            if registration.attended_at != attended_at:
                raise EventError("Attendance was already verified; corrections need a separate reviewed workflow.")
            return registration
        registration.attended_at, registration.verified_by = attended_at, actor
        registration.save(update_fields=["attended_at", "verified_by"])
        log_audit(actor=actor, action="event.attendance", target_type="EventRegistration", target_id=registration.pk, reason=reason, after={"event_id": event.pk, "attended_at": attended_at.isoformat()})
        return registration
