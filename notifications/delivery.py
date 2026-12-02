"""Trusted worker delivery. Never invoked from inbox HTTP endpoints."""
from datetime import timedelta
import uuid
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from accounts.account_state import ACTIVE, get_account_state
from common.jobs import enqueue
from common.services import get_setting, log_audit
from .models import InAppNotification, NotificationDelivery
from .inbox import create_notification, push_eligibility
from .utils import send_onesignal_notification


class PushDeliveryError(Exception):
    pass


def deliver(pk):
    user_id = InAppNotification.objects.filter(pk=pk).values_list("user_id", flat=True).first()
    if user_id is None:
        return {"state": "missing"}
    with transaction.atomic():
        user = get_user_model().objects.select_for_update().get(pk=user_id)
        row = InAppNotification.objects.select_for_update().get(pk=pk)
        if row.source != "phase6" or row.archived_at is not None or row.push_state == "sent":
            return {"state": row.push_state}
        reason = None
        if not user.is_active or not row.is_security and get_account_state(user) != ACTIVE:
            reason = "inactive_account"
        if get_setting("notifications.delivery_enabled") is not True:
            reason = "delivery_disabled"
        timeout = get_setting("notifications.push_timeout_seconds")
        if type(timeout) is not int or timeout <= 0:
            reason = "configuration_required"
        reason = reason or push_eligibility(row)
        first = row.deliveries.filter(state__in=["reserved", "sent", "failed"]).order_by("pk").first()
        if first and timezone.now() >= first.created_at+timedelta(days=30):
            reason = "provider_dedupe_window_elapsed"
        if reason:
            row.push_state = "suppressed"
            row.save(update_fields=["push_state"])
            NotificationDelivery.objects.create(notification=row, state="suppressed", error_code=reason)
            return {"state": "suppressed", "reason": reason}
        if row.delivery_key is None:
            row.delivery_key = uuid.uuid4()
        row.push_state = "sending"
        row.save(update_fields=["push_state", "delivery_key"])
        attempt = NotificationDelivery.objects.create(notification=row, state="reserved")
    try:
        result = send_onesignal_notification(row.title, row.message, external_ids=[str(user_id)], timeout=timeout, idempotency_key=row.delivery_key)
        if not isinstance(result, dict) or not result.get("id") or result.get("errors") or result.get("error"):
            raise PushDeliveryError()
    except Exception as exc:
        with transaction.atomic():
            NotificationDelivery.objects.filter(pk=attempt.pk).update(state="failed", error_code=type(exc).__name__)
            InAppNotification.objects.filter(pk=pk).exclude(push_state="sent").update(push_state="failed")
        raise PushDeliveryError() from None
    with transaction.atomic():
        NotificationDelivery.objects.filter(pk=attempt.pk).update(state="sent")
        InAppNotification.objects.filter(pk=pk).update(push_state="sent")
        log_audit(actor=None, action="notification.delivered", target_type="Notification", target_id=pk, reason="Provider acknowledged push delivery attempt")
    return {"state": "sent"}


def scan_triggers():
    """No lead windows are guessed; recipients come from owned participation."""
    from quests.models import QuestProgress
    from quests.services import available_quests
    from events.models import EventRegistration
    from events.services import available_events
    leads = get_setting("notifications.lead_seconds", {})
    now, count = timezone.now(), 0
    for category in ("quest", "event"):
        lead = leads.get(category) if isinstance(leads, dict) else None
        if type(lead) is not int or lead <= 0:
            continue
        rows = QuestProgress.objects.filter(state="in_progress", quest__ends_at__gt=now, quest__ends_at__lte=now+timedelta(seconds=lead)).select_related("quest", "user") if category == "quest" else EventRegistration.objects.filter(event__starts_at__gt=now, event__starts_at__lte=now+timedelta(seconds=lead)).select_related("event", "event__event", "user")
        for proof in rows.iterator(chunk_size=500):
            user = proof.user
            source = proof.quest if category == "quest" else proof.event
            eligible = available_quests(user) if category == "quest" else available_events(user)
            if not user.is_active or get_account_state(user) != ACTIVE or not eligible.filter(pk=source.pk).exists():
                continue
            boundary = source.ends_at if category == "quest" else source.starts_at
            row = create_notification(user=user, category=category, title=source.title if category == "quest" else source.event.title, message="Your quest is expiring." if category == "quest" else "Your registered event is starting.", key=f"{category}:{source.pk}:{user.pk}:{boundary.isoformat()}", deep_link=f"/{'quests' if category == 'quest' else 'events'}/{source.pk}")
            count += int(row._created)
            enqueue("push", f"push:{row.pk}", {"notification_id": row.pk})
    return {"created": count}
