from zoneinfo import ZoneInfo
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from common.services import get_setting, log_audit
from .models import InAppNotification, NotificationPreference, PushDevice, NotificationDelivery


def create_notification(*, user, category, title, message, key, deep_link="", security=False):
    if not key or not title or not message or len(key) > 160:
        raise ValidationError("Notification requires a bounded event key, title and message.")
    if deep_link and (not deep_link.startswith("/") or deep_link.startswith("//") or "\\" in deep_link):
        raise ValidationError("Use an application-relative deep link.")
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        row, created = InAppNotification.objects.get_or_create(user=user, dedupe_key=key, defaults={"notification_type": category, "title": title, "message": message, "source": "phase6", "is_security": security, "push_state": "pending", "deep_link": deep_link})
        if created:
            log_audit(actor=None, action="notification.created", target_type="Notification", target_id=row.pk, reason="Trusted server trigger persisted inbox", after={"user_id": user.pk, "category": category})
        row._created = created
        return row


def preference_for(user):
    row, _ = NotificationPreference.objects.get_or_create(user=user)
    return row


def mark_read(user, pk):
    with transaction.atomic():
        row = InAppNotification.objects.select_for_update().filter(user=user, pk=pk, archived_at=None).first()
        if row is None:
            raise NotFound("Notification not found.")
        if not row.is_read:
            row.is_read, row.read_at = True, timezone.now()
            row.save(update_fields=["is_read", "read_at"])
            log_audit(actor=user, action="notification.opened", target_type="Notification", target_id=row.pk, reason="Owner opened inbox item")
        return row


def push_eligibility(row, now=None):
    now = now or timezone.now()
    if not PushDevice.objects.filter(user=row.user).exists():
        return "no_device"
    if row.is_security:
        return None
    prefs = preference_for(row.user)
    if row.notification_type in prefs.disabled_categories:
        return "opted_out"
    local = now.astimezone(ZoneInfo("Africa/Lagos"))
    if prefs.quiet_start is not None and prefs.quiet_end is not None:
        clock = local.time().replace(tzinfo=None)
        quiet = prefs.quiet_start <= clock < prefs.quiet_end if prefs.quiet_start < prefs.quiet_end else clock >= prefs.quiet_start or clock < prefs.quiet_end
        if quiet:
            return "quiet_hours"
    maximum = get_setting("notifications.max_daily")
    if type(maximum) is not int or maximum < 0:
        return "configuration_required"
    cap = min(maximum, prefs.daily_cap) if prefs.daily_cap is not None else maximum
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    used = NotificationDelivery.objects.filter(notification__user=row.user, notification__is_security=False, created_at__gte=start, state__in=["reserved", "sent", "failed"]).exclude(notification=row).values("notification_id").distinct().count()
    return "daily_cap" if used >= cap else None
