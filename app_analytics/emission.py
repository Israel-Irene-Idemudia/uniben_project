"""Backend-only facts; client activity rows are never promoted to server facts."""
import logging
from django.contrib.auth import get_user_model
from common.models import AuditLog
from .models import UserActivity, SERVER_ACTIONS

EVENTS = set(SERVER_ACTIONS)
KEYS = {"target_type", "target_id", "scope", "period", "interaction", "category"}


def without_coordinates(value):
    if isinstance(value, dict):
        return {key: without_coordinates(item) for key, item in value.items() if key.lower() not in {"lat", "lng", "lon", "latitude", "longitude", "coordinates", "gps", "position"}}
    if isinstance(value, list):
        return [without_coordinates(item) for item in value]
    return value


def emit(user, name, key, metadata):
    if name not in EVENTS or not key or len(key) > 200 or not isinstance(metadata, dict) or set(metadata)-KEYS or any(type(value) not in {str, int, bool} or isinstance(value, str) and len(value) > 255 for value in metadata.values()):
        raise ValueError("Unapproved event name, key or private/unsupported metadata.")
    row, _ = UserActivity.objects.get_or_create(source_key=key, defaults={"user": user, "action": name, "source": "server", "metadata": metadata})
    if row.user_id != user.pk or row.action != name or row.metadata != metadata or row.source != "server":
        raise ValueError("Server event key conflict.")
    return row


def emit_safely(user, name, key, metadata):
    try:
        return emit(user, name, key, metadata)
    except Exception:
        logging.getLogger(__name__).error("Server analytics emission failed")


def sync_audit_events(after_id=0, limit=1000):
    if type(after_id) is not int or after_id < 0 or type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("Use a bounded audit batch.")
    cursor, count = after_id, 0
    rows = AuditLog.objects.filter(pk__gt=after_id, action__in=EVENTS).order_by("pk")[:limit]
    for row in rows:
        user_id = row.actor_id
        if row.action.startswith("notification."):
            from notifications.models import InAppNotification
            user_id = InAppNotification.objects.filter(pk=row.target_id).values_list("user_id", flat=True).first()
        if user_id is not None:
            emit(get_user_model().objects.get(pk=user_id), row.action, f"audit:{row.pk}", {"target_type": row.target_type, "target_id": row.target_id})
            count += 1
        cursor = row.pk
    return {"processed": count, "next_after_id": cursor}
