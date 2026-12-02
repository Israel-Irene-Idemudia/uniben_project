"""Authored ledger/activity criteria; no product badges or thresholds are seeded."""
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum
from accounts.account_state import ACTIVE, get_account_state
from common.flags import is_enabled
from common.services import log_audit
from .models import Badge, StudentBadge, XPLedgerEntry, XPQuarantine


def validate_criteria(value):
    if (not isinstance(value, dict) or set(value) != {"action", "metric", "target"}
            or not isinstance(value.get("action"), str) or not value["action"].strip()
            or len(value["action"]) > 100 or value.get("metric") not in {"count", "xp"}
            or type(value.get("target")) is not int or not 1 <= value["target"] <= 100000000):
        raise ValidationError("Use an action, metric count/xp and positive bounded integer target.")


def eligible(user):
    from news.services import university_id_for
    return user.is_active and get_account_state(user) == ACTIVE and university_id_for(user) is not None


def evidence(user, badge):
    rows = XPLedgerEntry.objects.filter(user=user, kind="award", reason_code=badge.criteria["action"])
    rows = rows.exclude(pk__in=XPQuarantine.objects.filter(state__in=XPQuarantine.EXCLUDING_STATES).values("entry_id"))
    if badge.university_id:
        # Current eligibility cannot move another university's historic evidence.
        from accounts.models import StudentDepartmentHistory
        from django.db.models import Exists, OuterRef
        history = StudentDepartmentHistory.objects.filter(user=user, department__faculty__university_id=badge.university_id,
                                                         effective_from__lte=OuterRef("created_at"))
        from django.db.models import Q
        history = history.filter(Q(effective_to=None) | Q(effective_to__gt=OuterRef("created_at")))
        rows = rows.annotate(in_scope=Exists(history)).filter(in_scope=True)
    return rows


def value_for(rows, criteria):
    return rows.count() if criteria["metric"] == "count" else rows.aggregate(total=Sum("amount"))["total"] or 0


@transaction.atomic
def evaluate(user, trigger=None):
    if not is_enabled("badges", user) or not eligible(user):
        return []
    user = get_user_model().objects.select_for_update().get(pk=user.pk)
    from news.services import university_id_for
    from django.db.models import Q
    awarded = []
    definitions = Badge.objects.filter(is_active=True).filter(Q(university=None) | Q(university_id=university_id_for(user)))
    for badge in definitions.select_for_update().order_by("pk"):
        if StudentBadge.objects.filter(user=user, badge=badge).exists():
            continue
        rows = evidence(user, badge)
        if value_for(rows, badge.criteria) < badge.criteria["target"]:
            continue
        proof = rows.filter(pk=trigger.pk).first() if trigger else rows.order_by("-created_at", "-pk").first()
        if proof is None:
            continue
        definition = {"code": badge.code, "name": badge.name, "icon": badge.icon, "criteria": badge.criteria}
        award, created = StudentBadge.objects.get_or_create(user=user, badge=badge, defaults={"trigger": proof, "definition": definition})
        if created:
            from notifications.inbox import create_notification
            notice = create_notification(user=user, category="badge", title="Badge earned", message=badge.name,
                                         key=f"badge:{award.pk}", deep_link="/me/badges")
            from common.jobs import enqueue
            enqueue("push", f"push:{notice.pk}", {"notification_id": notice.pk})
            log_audit(actor=None, action="badge.awarded", target_type="StudentBadge", target_id=award.pk,
                      reason="Authored criterion satisfied", after={"trigger": proof.pk})
            awarded.append(award)
    return awarded


def catalogue(user):
    if not is_enabled("badges", user) or not eligible(user):
        return []
    from django.db.models import Q
    from news.services import university_id_for
    earned = {row.badge_id: row for row in StudentBadge.objects.filter(user=user)}
    definitions = Badge.objects.filter(Q(pk__in=earned) | Q(is_active=True, secret=False)).filter(
        Q(pk__in=earned) | Q(university=None) | Q(university_id=university_id_for(user)))
    results = []
    for badge in definitions.order_by("pk"):
        award = earned.get(badge.pk)
        definition = award.definition if award else {"code": badge.code, "name": badge.name, "icon": badge.icon}
        results.append({"id": badge.pk, **{k: definition[k] for k in ("code", "name", "icon")}, "earned": bool(award),
                        "earned_at": award.created_at if award else None,
                        "progress": None if award else {"current": min(value_for(evidence(user, badge), badge.criteria), badge.criteria["target"]),
                                                       "target": badge.criteria["target"]}})
    return results


def settle_season(season):
    users = get_user_model().objects.filter(pk__in=XPLedgerEntry.objects.filter(
        created_at__gte=season.starts_at, created_at__lt=season.ends_at, kind="award").values("user_id"))
    for user in users.iterator(chunk_size=200):
        evaluate(user)
