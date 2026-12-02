"""Explicit, audited Release 2 practice cutovers; no default activation."""
import hashlib
import json
from datetime import datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from common.flags import is_enabled
from common.services import log_audit
from core.models import University
from .models import PracticeRewardPolicy, XPRule

ACTION = "past_questions_practice"
FLAG = "practice_rewards_v1"


def legacy_snapshot(rule):
    return {name: getattr(rule, name) for name in (
        "amount", "daily_cap", "diminishing_after", "diminishing_percent", "is_active")}


def day_bounds(now, zone):
    local = now.astimezone(ZoneInfo(zone))
    start = datetime.combine(local.date(), time.min, tzinfo=ZoneInfo(zone))
    end = datetime.combine(local.date() + timedelta(days=1), time.min, tzinfo=ZoneInfo(zone))
    # Convert separately: UTC comparisons must account for DST, not 24 hours.
    return start.astimezone(dt_timezone.utc), end.astimezone(dt_timezone.utc)


def schedule_policy(*, university_id, version, day_timezone, effective_from, actor, reason, expected_legacy):
    if actor is None or not actor.is_active or not actor.has_perm("xp.schedule_practice_rewards"):
        raise PermissionDenied("Practice reward scheduling permission required.")
    if not (reason or "").strip():
        raise ValidationError("A reconciliation reason is required.")
    try:
        zone = ZoneInfo(day_timezone)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise ValidationError("An approved IANA timezone is required.") from None
    if timezone.is_naive(effective_from) or effective_from <= timezone.now():
        raise ValidationError("Schedule a future aware university-local midnight.")
    local = effective_from.astimezone(zone)
    if local.time() != time.min:
        raise ValidationError("Cutovers must be at university-local midnight.")
    if type(version) is not int or version < 1:
        raise ValidationError("A positive integer version is required.")
    with transaction.atomic():
        university = University.objects.select_for_update().get(pk=university_id, is_active=True)
        if university.competition_timezone and university.competition_timezone != day_timezone:
            raise ValidationError("Reward days must match the approved university competition timezone.")
        rule = XPRule.objects.select_for_update().get(action_code=ACTION)
        snapshot = legacy_snapshot(rule)
        if snapshot != expected_legacy:
            raise ValidationError("Legacy configuration changed; review a fresh reconciliation preview.")
        previous = PracticeRewardPolicy.objects.filter(university=university).order_by("-version").first()
        if previous and (version <= previous.version or effective_from <= previous.effective_from):
            raise ValidationError("Versions and effective times must increase.")
        if previous and day_timezone != previous.day_timezone:
            raise ValidationError("Timezone changes require a separately reviewed cap-window migration.")
        payload = {"university_id": university.pk, "version": version, "amount": 10, "daily_count_cap": 6,
                   "day_timezone": day_timezone, "effective_from": effective_from.isoformat(), "legacy_rule_snapshot": snapshot}
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        policy = PracticeRewardPolicy.objects.create(
            university=university, version=version, day_timezone=day_timezone,
            effective_from=effective_from, approved_by=actor, reason=reason.strip(),
            legacy_rule_snapshot=snapshot, config_hash=digest)
        log_audit(actor=actor, action="xp.practice_policy.schedule", target_type="PracticeRewardPolicy",
                  target_id=policy.pk, reason=reason.strip(), before=snapshot, after={**payload, "config_hash": digest})
        return policy


def effective_policy(user, now):
    """None means legacy compatibility; enabled but unconfigured fails closed."""
    from .services import UnknownXPAction
    from accounts.models import UserProfile
    if not is_enabled(FLAG, user):
        return None
    profile = UserProfile.objects.select_related("department__faculty__university", "faculty__university").filter(user=user).first()
    faculty = (profile.department.faculty if profile.department_id else profile.faculty) if profile else None
    university = faculty.university if faculty else None
    if university is None or not university.is_active:
        raise UnknownXPAction("Practice policy requires an active university.")
    policy = PracticeRewardPolicy.objects.filter(university=university, effective_from__lte=now).order_by("-effective_from").first()
    if policy is None:
        raise UnknownXPAction("No effective reviewed practice policy.")
    return policy
