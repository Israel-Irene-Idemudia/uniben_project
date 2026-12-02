"""Database-built feed; numeric presentation is authored, never guessed."""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from common.services import get_setting, log_audit
from .models import FeedSnapshot, FeedExposure, FeedInteraction
from .services import eligible_news


def feed_cap():
    value = get_setting("feed.item_cap")
    return value if type(value) is int and 0 <= value <= 1000 else None


def presentation(kind):
    config = get_setting("feed.presentation", {})
    value = config.get(kind) if isinstance(config, dict) else None
    if not isinstance(value, dict) or type(value.get("order")) is not int or type(value.get("duration_seconds")) is not int or value["duration_seconds"] <= 0:
        return None
    return {key: value[key] for key in ("order", "duration_seconds")}


def candidates(user):
    cap = feed_cap()
    if cap is None or cap == 0:
        return []
    items = []
    for item in eligible_news(user).filter(feed_order__isnull=False, duration_seconds__gt=0).exclude(deep_link="").order_by("feed_order", "-publish_at", "pk")[:cap]:
        items.append({"key": f"news:{item.pk}", "kind": "news", "source_id": str(item.pk), "title": item.title, "order": item.feed_order, "duration_seconds": item.duration_seconds, "deep_link": item.deep_link, "revision": item.updated_at.isoformat()})
    from events.services import available_events
    from quests.services import available_quests
    from quests.models import QuestProgress
    for kind, rows in [("event", available_events(user).select_related("event")), ("quest", available_quests(user).exclude(pk__in=QuestProgress.objects.filter(user=user, state__in=["claimed", "completed"]).values("quest_id")))]:
        config = presentation(kind)
        if config is None:
            continue
        for row in rows.order_by("pk")[:cap]:
            items.append({"key": f"{kind}:{row.pk}", "kind": kind, "source_id": str(row.pk), "title": row.event.title if kind == "event" else row.title, **config, "deep_link": f"/{'events' if kind == 'event' else 'quests'}/{row.pk}"})
    from .recommendations import recommended_items
    from xp.badges import catalogue
    config = presentation("badge")
    if config:
        for row in catalogue(user):
            if row["earned"]:
                items.append({"key": f"badge:{row['id']}", "kind": "badge", "source_id": str(row["id"]),
                              "title": row["name"], **config, "deep_link": "/me/badges"})
    seen = {(row["kind"], row["source_id"]) for row in items}
    items += [row for row in recommended_items(user, presentation("recommendation"), cap) if (row["source_type"], row["source_id"]) not in seen]
    return sorted(items, key=lambda row: (row["order"], row["key"]))[:cap]


def assemble_feed(user):
    """Worker/management service, never called by a feed HTTP read."""
    from cbt.past_questions_services import require_active
    require_active(user)
    with transaction.atomic():
        snapshot, _ = FeedSnapshot.objects.update_or_create(user=user, defaults={"items": candidates(user)})
        return snapshot


def current_feed(user):
    cap = feed_cap()
    if cap is None:
        return {"status": "configuration_required", "results": []}
    snapshot = FeedSnapshot.objects.filter(user=user).first()
    if snapshot is None:
        return {"status": "pending_assembly", "results": []}
    # Revalidate cached sources against current publication/audience. No
    # revoked/expired/cross-university content survives a cached build.
    from events.services import available_events
    from quests.services import available_quests
    visible = {"news": eligible_news(user), "event": available_events(user), "quest": available_quests(user)}
    results = []
    from xp.badges import catalogue
    badges = {str(row["id"]): row for row in catalogue(user) if row["earned"]}
    for row in snapshot.items:
        from .recommendations import recommendation_visible
        source = visible.get(row["kind"])
        if row["kind"] == "news" and row.get("revision"):
            source = source.filter(updated_at=row["revision"])
        current = source.filter(pk=row["source_id"]).first() if source is not None else None
        if row["kind"] == "badge" and row["source_id"] in badges or row["kind"] == "recommendation" and recommendation_visible(user, row) or current is not None:
            public = {key: value for key, value in row.items() if key != "revision"}
            if row["kind"] == "event":
                public["title"] = current.event.title
            results.append(public)
        if len(results) >= cap:
            break
    return {"status": "ready", "results": results[:cap], "built_at": snapshot.built_at}


def expose_feed(user):
    from common.jobs import enqueue
    prior = FeedSnapshot.objects.filter(user=user).first()
    revision = prior.built_at.isoformat() if prior else "initial"
    enqueue("feed", f"feed:{user.pk}:{revision}", {"user_id": user.pk})
    result = current_feed(user)
    FeedExposure.objects.bulk_create([FeedExposure(user=user, item_key=row["key"]) for row in result["results"]], ignore_conflicts=True)
    return result


def interact(user, key, action):
    if action not in {"seen", "opened", "paused", "skipped", "clicked"}:
        raise ValidationError({"action": ["Unknown interaction."]})
    exposure = FeedExposure.objects.filter(user=user, item_key=key).first()
    if exposure is None or key not in {row["key"] for row in current_feed(user)["results"]}:
        raise NotFound("Exposed feed item not found.")
    row = FeedInteraction.objects.create(exposure=exposure, action=action)
    log_audit(actor=user, action="feed.interaction", target_type="FeedExposure", target_id=exposure.pk, reason="Student explicitly interacted", after={"interaction": action})
    return row
