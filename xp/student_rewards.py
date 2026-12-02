"""Versioned verified-student rewards and private audited backfill plans."""
import hashlib
import json
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import StudentVerification
from accounts.student_verification import eligibility
from common.flags import is_enabled
from common.services import log_audit
from core.models import University
from news.services import university_id_for
from .models import StudentRewardPolicy, WelcomeBackfillPlan, WelcomeRecognition, XPLedgerEntry

WELCOME = "student_welcome"
DAILY = "daily_return"
NON_COMPETITIVE_ACTIONS = (WELCOME, DAILY)
FLAG = "student_return_rewards_v1"


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _manager(actor, university_id):
    from accounts.account_state import ACTIVE, get_account_state
    if not actor or not actor.is_active or get_account_state(actor) != ACTIVE or not actor.has_perm("xp.manage_student_rewards"):
        raise PermissionDenied("Student reward management permission required.")
    if not actor.is_superuser and university_id_for(actor) != university_id:
        raise PermissionDenied("Reward reviewers must belong to the same university.")


def schedule_student_policy(*, university_id, version, day_timezone, effective_from, actor, reason, welcome_amount=50, daily_amount=5):
    _manager(actor, university_id)
    if not (reason or "").strip():
        raise ValidationError("A policy approval reason is required.")
    try:
        zone = ZoneInfo(day_timezone)
    except (ValueError, TypeError, ZoneInfoNotFoundError):
        raise ValidationError("Approved IANA timezone required.") from None
    if timezone.is_naive(effective_from) or effective_from <= timezone.now() or effective_from.astimezone(zone).time() != time.min:
        raise ValidationError("Schedule a future university-local midnight.")
    if any(type(value) is not int or value < 1 for value in (version, welcome_amount, daily_amount)):
        raise ValidationError("Policy version and reward amounts must be positive integers.")
    with transaction.atomic():
        university = University.objects.select_for_update().get(pk=university_id, is_active=True)
        if university.competition_timezone and university.competition_timezone != day_timezone:
            raise ValidationError("Reward days must match the approved university competition timezone.")
        previous = StudentRewardPolicy.objects.filter(university=university).order_by("-version").first()
        if previous and (version <= previous.version or effective_from <= previous.effective_from or day_timezone != previous.day_timezone):
            raise ValidationError("Version/time must increase; timezone changes require a separate migration review.")
        payload = dict(university_id=university_id, version=version, day_timezone=day_timezone,
            effective_from=effective_from.isoformat(), welcome_amount=welcome_amount, daily_amount=daily_amount)
        policy = StudentRewardPolicy.objects.create(**payload, approved_by=actor, reason=reason.strip(), config_hash=_digest(payload))
        log_audit(actor=actor, action="xp.student_policy.schedule", target_type="StudentRewardPolicy", target_id=policy.pk,
                  reason=reason.strip(), after={**payload, "config_hash": policy.config_hash})
        return policy


def context(user, *, require_flag=True):
    if require_flag and not is_enabled(FLAG, user):
        return None, "disabled"
    state = eligibility(user)
    if state != "eligible":
        return None, state
    university_id = StudentVerification.objects.get(user=user).university_id
    policy = StudentRewardPolicy.objects.filter(university_id=university_id, effective_from__lte=timezone.now()).order_by("-effective_from").first()
    return (policy, "eligible") if policy else (None, "policy_unavailable")


def existing_welcome(user):
    canonical = XPLedgerEntry.objects.filter(user=user, kind="award", reason_code=WELCOME, amount__gt=0).order_by("created_at", "pk").first()
    recognition = WelcomeRecognition.objects.filter(user=user).select_related("equivalent_entry").first()
    return canonical or (recognition.equivalent_entry if recognition else None)


def needs_welcome_review(user):
    recognition = WelcomeRecognition.objects.filter(user=user).first()
    suspected = XPLedgerEntry.objects.filter(user=user, kind="award", amount__gt=0, reason_code__icontains="welcome").exclude(reason_code=WELCOME)
    if recognition:
        suspected = suspected.filter(created_at__gt=recognition.created_at)
    return suspected.exists()


def recognize_welcome(*, user, actor, reason, equivalent_entry_id=None):
    _manager(actor, university_id_for(user))
    if not (reason or "").strip():
        raise ValidationError("A review reason is required.")
    with transaction.atomic():
        user = get_user_model().objects.select_for_update().get(pk=user.pk)
        entry = None
        if equivalent_entry_id is not None:
            entry = XPLedgerEntry.objects.filter(pk=equivalent_entry_id, user=user, kind="award", amount__gt=0).first()
            if not entry:
                raise ValidationError("Equivalent award must be a positive owned ledger award.")
        existing = WelcomeRecognition.objects.filter(user=user).first()
        if existing:
            if existing.equivalent_entry_id != equivalent_entry_id:
                raise ValidationError("Existing recognition requires a separate audited correction.")
            return existing
        if XPLedgerEntry.objects.filter(user=user, reason_code=WELCOME, amount__gt=0).exists():
            raise ValidationError("Canonical welcome already paid; no historical substitution allowed.")
        row = WelcomeRecognition.objects.create(user=user, equivalent_entry=entry, reviewed_by=actor, reason=reason.strip())
        log_audit(actor=actor, action="xp.welcome.recognize", target_type="User", target_id=user.pk,
                  reason=reason.strip(), after={"equivalent_entry_id": equivalent_entry_id})
        return row


def eligibility_stamp(user, policy):
    verification = StudentVerification.objects.filter(user=user).values("university_id", "email_fingerprint", "identity_fingerprint", "approved_at", "email_verified_at", "reward_hold", "affiliation_active").first()
    return _digest({"verification": verification, "policy_id": policy.pk if policy else None})


def preview_backfill(*, university_id, actor, reason):
    _manager(actor, university_id)
    if not (reason or "").strip():
        raise ValidationError("A dry-run reason is required.")
    candidates = []
    from django.db.models import Q
    users = get_user_model().objects.filter(
        Q(userprofile__department__faculty__university_id=university_id) |
        Q(userprofile__department__isnull=True, userprofile__faculty__university_id=university_id)).order_by("pk")
    for user in users.iterator():
        policy, status = context(user, require_flag=False)
        if status == "eligible":
            status = "already_welcomed" if existing_welcome(user) else "review_required" if needs_welcome_review(user) else "eligible"
        candidates.append({"user_id": user.pk, "status": status, "eligibility_stamp": eligibility_stamp(user, policy)})
    with transaction.atomic():
        plan = WelcomeBackfillPlan.objects.create(university_id=university_id, created_by=actor,
            reason=reason.strip(), candidates=candidates, plan_hash=_digest(candidates))
        counts = {status: sum(row["status"] == status for row in candidates) for status in {row["status"] for row in candidates}}
        log_audit(actor=actor, action="xp.welcome.backfill.preview", target_type="WelcomeBackfillPlan", target_id=plan.pk,
                  reason=reason.strip(), after={"plan_hash": plan.plan_hash, "counts": counts, "awards_written": 0})
        return plan, counts


def execute_backfill(*, plan_id, expected_hash, actor, approval_reference):
    from .services import claim_student_rewards
    plan = WelcomeBackfillPlan.objects.get(pk=plan_id)
    _manager(actor, plan.university_id)
    if not (approval_reference or "").strip() or expected_hash != plan.plan_hash or _digest(plan.candidates) != plan.plan_hash:
        raise ValidationError("Explicit approval reference and exact reviewed plan hash required.")
    counts = {"awarded": 0, "replayed": 0, "skipped": 0}
    for row in plan.candidates:
        if row["status"] != "eligible":
            counts["skipped"] += 1
            continue
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=row["user_id"])
            policy, status = context(user)
            if status != "eligible" or eligibility_stamp(user, policy) != row["eligibility_stamp"]:
                counts["skipped"] += 1
                continue
            result = claim_student_rewards(user, welcome_only=True, backfill_plan=plan)
            counts["awarded" if result["status"] == "welcome_awarded" else "replayed" if result["status"] == "already_welcomed" else "skipped"] += 1
    log_audit(actor=actor, action="xp.welcome.backfill.execute", target_type="WelcomeBackfillPlan", target_id=plan.pk,
              reason=approval_reference.strip(), after={"plan_hash": plan.plan_hash, **counts})
    return counts
