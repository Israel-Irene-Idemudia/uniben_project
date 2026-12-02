"""The ONLY place XP is written (BE-04, decision D7: the server is authoritative).

Rules every function here follows:
- One transaction. The student's auth row is locked (SELECT ... FOR UPDATE)
  before anything is read, so two requests for the same student queue up and
  cannot double-spend or beat a cap together. (A no-op on SQLite, effective on
  PostgreSQL: the concurrency tests only prove it on PostgreSQL.)
- Idempotent by (user, idempotency_key). The same key again returns the
  existing row and writes nothing. The same key with a DIFFERENT request is a
  conflict, never a silent second award.
- Nothing trusts a client number. Amounts come from XPRule rows or from
  server-validated records (a quest's own reward), never from request bodies.

DECISION D-2 (two numbers from one ledger):
- lifetime XP = award + adjustment + opening_balance rows. Drives level and
  (later) leaderboards. Spending never lowers it, so a level never drops
  because a student bought airtime.
- spendable balance = ALL rows, spends included. This is what the old
  `points` meant, and what the Flutter app still shows.

DECISION (profile mirror): UserProfile.points is no longer a source of truth.
But the live Flutter app still reads it (login payload, profile serializer),
so after every ledger write we copy the spendable balance into it. It is a
write-only cache: written HERE and nowhere else, never read to make a
decision. Remove it, and this mirror, after the Release 1 gate.
"""
import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from common.services import log_audit

from .models import LevelConfig, XPLedgerEntry, XPRule

logger = logging.getLogger(__name__)

# Daily boundaries use Lagos local time; timestamps are stored in UTC.
# Lagos has no daylight saving, so a day is always exactly 24 hours.
LAGOS = ZoneInfo("Africa/Lagos")

LIFETIME_KINDS = (
    XPLedgerEntry.KIND_AWARD,
    XPLedgerEntry.KIND_ADJUSTMENT,
    XPLedgerEntry.KIND_OPENING_BALANCE,
)


class XPError(Exception):
    """Base class for expected, catchable ledger problems."""


class UnknownXPAction(XPError):
    """No active XPRule exists for this action code."""


class InsufficientPoints(XPError):
    def __init__(self, balance, cost):
        super().__init__(f"Insufficient points: have {balance}, need {cost}.")
        self.balance = balance
        self.cost = cost


class IdempotencyConflict(XPError):
    """The key was already used for a different request."""


class AdjustmentRefused(XPError):
    """An admin adjustment would push a student below zero."""


@dataclass(frozen=True)
class AwardResult:
    entry: XPLedgerEntry
    created: bool  # False = this was a replay of an earlier event
    capped: bool  # True = nothing was paid (daily cap reached)


@dataclass(frozen=True)
class LevelInfo:
    level: int
    title: str
    lifetime_xp: int
    xp_to_next_level: Optional[int]  # None at the top level


def lagos_day_bounds(now=None):
    """(start, end) of the Lagos calendar day containing `now`, as aware datetimes."""
    local = (now or timezone.now()).astimezone(LAGOS)
    start = datetime.combine(local.date(), time.min, tzinfo=LAGOS)
    return start, start + timedelta(days=1)


def _lock_user(user):
    # Lock the auth user row (every student has one), not UserProfile, which
    # some accounts may lack.
    return get_user_model().objects.select_for_update().get(pk=user.pk)


def _total(user, kinds=None):
    qs = XPLedgerEntry.objects.filter(user=user)
    if kinds is not None:
        qs = qs.filter(kind__in=kinds)
    return qs.aggregate(total=Sum("amount"))["total"] or 0


def get_balance(user):
    """Spendable balance: every ledger row, spends included."""
    return _total(user)


def get_lifetime_xp(user):
    """Lifetime XP: awards, adjustments and opening balance. Spends excluded."""
    return _total(user, LIFETIME_KINDS)


def award_approved_contribution(*, user, contribution, actor):
    """Internal paired-approval adapter; caller owns transaction and student lock.

    Never call from legacy Material.is_verified. The contribution service checks
    rights, permissions, source identity and approval-time two-per-week quota.
    """
    if not transaction.get_connection().in_atomic_block or contribution.user_id != user.pk:
        raise ValueError("A locked contribution approval transaction is required.")
    key = f"approved_contribution:{contribution.pk}"
    previous = _existing(user, key)
    if previous:
        return previous
    row = XPLedgerEntry.objects.create(user=user, amount=25, kind=XPLedgerEntry.KIND_AWARD,
        reason_code="approved_academic_contribution", source_feature="material_contributions",
        source_record_id=str(contribution.pk), idempotency_key=key, created_by=actor,
        metadata={"policy_version": "economy-v1", "contribution_id": contribution.pk})
    _sync_profile_mirror(user, get_balance(user))
    return row


def _sync_profile_mirror(user, balance):
    # See the module docstring: a write-only cache for the live Flutter app.
    from accounts.models import UserProfile

    UserProfile.objects.filter(user_id=user.pk).update(points=balance)


def _existing(user, key):
    return XPLedgerEntry.objects.filter(user=user, idempotency_key=key).first()


def _check_key(key):
    if not key or len(key) > 128:
        raise ValueError("idempotency_key must be 1 to 128 characters.")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def award_xp(
    user,
    *,
    action_code,
    source_feature,
    source_record_id="",
    idempotency_key=None,
    amount=None,
    created_by=None,
    metadata=None,
):
    """Award XP for a server-validated event. Returns an AwardResult.

    `amount` may only be passed by server code that already validated the
    source record (for example a quest's own reward). It is still subject to
    the rule's cap and diminishing returns, and the rule must exist and be
    active, so an admin can switch an action off.

    A capped award still writes a ZERO-amount row. That is deliberate: the row
    holds the idempotency key, so replaying the same event on a later day
    cannot pay out, and the cap hit is visible in the ledger.
    """
    if action_code in ("student_welcome", "daily_return", "official_tournament_completion", "official_tournament_placement"):
        raise ValueError("This reward action requires its verified domain settlement service.")
    source_record_id = str(source_record_id or "")
    key = idempotency_key or f"{action_code}:{source_feature}:{source_record_id}"
    if not idempotency_key and not source_record_id:
        raise ValueError("Give an idempotency_key or a source_record_id.")
    _check_key(key)
    if amount is not None and (not _is_int(amount) or amount <= 0):
        raise ValueError("amount must be a positive integer.")

    with transaction.atomic():
        user = _lock_user(user)

        existing = _existing(user, key)
        if existing is not None:
            if (
                existing.kind != XPLedgerEntry.KIND_AWARD
                or existing.reason_code != action_code
                or existing.source_feature != source_feature
                or existing.source_record_id != source_record_id
            ):
                raise IdempotencyConflict("This key was already used for a different award.")
            return AwardResult(existing, created=False, capped=existing.amount == 0)

        rule = XPRule.objects.filter(action_code=action_code, is_active=True).first()
        if rule is None:
            raise UnknownXPAction(f"No active XP rule for '{action_code}'.")

        if action_code == "past_questions_practice":
            from .practice_policy import effective_policy, day_bounds
            from accounts.account_state import ACTIVE, get_account_state
            if not user.is_active or get_account_state(user) != ACTIVE:
                raise UnknownXPAction("An active student is required for practice rewards.")
            now = timezone.now()
            policy = effective_policy(user, now)
            # Flag rollback is a stop, not a switch back to legacy earning for
            # students already paid by a versioned policy. Preserve replays above.
            if policy is None and XPLedgerEntry.objects.filter(
                    user=user, reason_code=action_code, metadata__practice_policy_id__isnull=False).exists():
                raise UnknownXPAction("Versioned practice rewards are disabled.")
            if policy is not None:
                if amount is not None:
                    raise ValueError("Versioned practice amounts are policy-owned.")
                if not source_record_id:
                    raise ValueError("Practice rewards require an immutable source record.")
                previous = XPLedgerEntry.objects.filter(
                    user=user, kind=XPLedgerEntry.KIND_AWARD, reason_code=action_code,
                    source_feature=source_feature, source_record_id=source_record_id).first()
                if previous:
                    return AwardResult(previous, created=False, capped=previous.amount == 0)
                start, end = day_bounds(now, policy.day_timezone)
                count = XPLedgerEntry.objects.filter(
                    user=user, kind=XPLedgerEntry.KIND_AWARD, reason_code=action_code,
                    amount__gt=0, created_at__gte=start, created_at__lt=end).count()
                final = policy.amount if count < policy.daily_count_cap else 0
                meta = dict(metadata or {})
                meta.update({"practice_policy_id": policy.pk, "policy_version": policy.version,
                             "policy_hash": policy.config_hash, "day_timezone": policy.day_timezone,
                             "base_amount": policy.amount, "daily_count_cap": policy.daily_count_cap,
                             "capped": final == 0})
                entry = XPLedgerEntry.objects.create(
                    user=user, amount=final, kind=XPLedgerEntry.KIND_AWARD,
                    reason_code=action_code, source_feature=source_feature, source_record_id=source_record_id,
                    idempotency_key=key, created_by=created_by, metadata=meta)
                if final:
                    _sync_profile_mirror(user, get_balance(user))
                return AwardResult(entry, created=True, capped=final == 0)

        base = rule.amount if amount is None else amount
        final = base
        meta = dict(metadata or {})
        meta["base_amount"] = base

        start, end = lagos_day_bounds()
        today = XPLedgerEntry.objects.filter(
            user=user,
            kind=XPLedgerEntry.KIND_AWARD,
            reason_code=action_code,
            amount__gt=0,
            created_at__gte=start,
            created_at__lt=end,
        ).aggregate(total=Sum("amount"), n=Count("id"))
        earned_today = today["total"] or 0
        awards_today = today["n"] or 0

        if rule.diminishing_after is not None and awards_today >= rule.diminishing_after:
            final = max(1, base * rule.diminishing_percent // 100)
            meta["diminished"] = True

        if rule.daily_cap is not None:
            room = rule.daily_cap - earned_today
            if room <= 0:
                final = 0
                meta["capped"] = True
            elif final > room:
                final = room
                meta["capped"] = "partial"

        # No IntegrityError handling: the row lock above queues same-student
        # requests, and the unique constraint stays as the last line of defence.
        entry = XPLedgerEntry.objects.create(
            user=user,
            amount=final,
            kind=XPLedgerEntry.KIND_AWARD,
            reason_code=action_code,
            source_feature=source_feature,
            source_record_id=source_record_id,
            idempotency_key=key,
            created_by=created_by,
            metadata=meta,
        )
        if final > 0:
            _sync_profile_mirror(user, get_balance(user))
        return AwardResult(entry, created=True, capped=final == 0)


def spend_points(
    user,
    *,
    cost,
    reason_code,
    source_feature,
    source_record_id="",
    idempotency_key,
    created_by=None,
    metadata=None,
):
    """Spend points (for example a reward). Returns the ledger row.

    Raises InsufficientPoints if the spendable balance is too low. The balance
    is read AFTER taking the row lock, so concurrent spends cannot both pass.
    """
    if not _is_int(cost) or cost <= 0:
        raise ValueError("cost must be a positive integer.")
    _check_key(idempotency_key)
    source_record_id = str(source_record_id or "")

    with transaction.atomic():
        _lock_user(user)

        existing = _existing(user, idempotency_key)
        if existing is not None:
            if (
                existing.kind != XPLedgerEntry.KIND_SPEND
                or existing.reason_code != reason_code
                or existing.source_feature != source_feature
                or existing.source_record_id != source_record_id
                or existing.amount != -cost
            ):
                raise IdempotencyConflict("This key was already used for a different spend.")
            return existing

        from common.flags import is_enabled
        if is_enabled("legacy_rewards_frozen_v1", user):
            from common.exceptions import ConflictError
            raise ConflictError("Legacy spending is frozen pending balance reconciliation.")

        balance = get_balance(user)
        if balance < cost:
            raise InsufficientPoints(balance, cost)

        entry = XPLedgerEntry.objects.create(
            user=user,
            amount=-cost,
            kind=XPLedgerEntry.KIND_SPEND,
            reason_code=reason_code,
            source_feature=source_feature,
            source_record_id=source_record_id,
            idempotency_key=idempotency_key,
            created_by=created_by,
            metadata=dict(metadata or {}),
        )
        _sync_profile_mirror(user, balance - cost)
        return entry


def check_adjustment(user, amount):
    """Raise AdjustmentRefused if `amount` would push lifetime XP or the
    balance below zero. Used by the admin form and again inside adjust_xp."""
    if not _is_int(amount) or amount == 0:
        raise AdjustmentRefused("Amount must be a non-zero whole number.")
    if get_lifetime_xp(user) + amount < 0 or get_balance(user) + amount < 0:
        raise AdjustmentRefused("This would take the student below zero.")


def adjust_xp(user, *, amount, reason, actor, idempotency_key):
    """Admin award (+) or deduction (-) with a mandatory reason (BE-04.7).

    Writes the ledger row and an AuditLog row in ONE transaction. Direct
    edits of balances are impossible: the field is a mirror and read-only.
    """
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("A reason is required.")
    if actor is None:
        raise ValueError("An acting admin is required.")
    _check_key(idempotency_key)

    with transaction.atomic():
        _lock_user(user)

        existing = _existing(user, idempotency_key)
        if existing is not None:
            if existing.kind != XPLedgerEntry.KIND_ADJUSTMENT or existing.amount != amount:
                raise IdempotencyConflict("This key was already used for a different adjustment.")
            return existing

        check_adjustment(user, amount)
        before = {"lifetime_xp": get_lifetime_xp(user), "balance": get_balance(user)}

        entry = XPLedgerEntry.objects.create(
            user=user,
            amount=amount,
            kind=XPLedgerEntry.KIND_ADJUSTMENT,
            reason_code="admin_adjustment",
            source_feature="admin",
            source_record_id="",
            idempotency_key=idempotency_key,
            created_by=actor,
            metadata={"reason": reason},
        )
        after = {"lifetime_xp": before["lifetime_xp"] + amount, "balance": before["balance"] + amount}
        _sync_profile_mirror(user, after["balance"])
        log_audit(
            actor=actor,
            action="xp.adjustment",
            target_type="XPLedgerEntry",
            target_id=entry.pk,
            before=before,
            after={**after, "user_id": user.pk, "amount": amount},
            reason=reason,
        )
        return entry


def _effective_levels(now=None):
    """The level curve in force now: for each level, its latest row that has
    already taken effect."""
    now = now or timezone.now()
    by_level = {}
    for cfg in LevelConfig.objects.filter(effective_from__lte=now).order_by("effective_from", "id"):
        by_level[cfg.level] = cfg
    return sorted(by_level.values(), key=lambda c: c.level)


def get_level(user):
    """Level from LIFETIME XP (never from the spendable balance, see D-2)."""
    xp = max(0, get_lifetime_xp(user))
    levels = _effective_levels()
    current = None
    next_threshold = None
    for cfg in levels:
        if cfg.xp_threshold <= xp:
            current = cfg
        elif next_threshold is None:
            next_threshold = cfg.xp_threshold
    if current is None:
        return LevelInfo(
            level=0,
            title="",
            lifetime_xp=xp,
            xp_to_next_level=None if next_threshold is None else next_threshold - xp,
        )
    to_next = None if next_threshold is None else next_threshold - xp
    return LevelInfo(level=current.level, title=current.title, lifetime_xp=xp, xp_to_next_level=to_next)


def get_summary(user):
    """Everything a client needs to draw a student's XP header, in one dict."""
    info = get_level(user)
    return {
        "lifetime_xp": info.lifetime_xp,
        "balance": get_balance(user),
        "level": info.level,
        "level_title": info.title,
        "xp_to_next_level": info.xp_to_next_level,
    }


@transaction.atomic
def claim_student_rewards(user, *, welcome_only=False, backfill_plan=None):
    """Canonical entry point: verified facts and immutable policy own all amounts."""
    from .student_rewards import context, existing_welcome, needs_welcome_review, WELCOME, DAILY
    user = _lock_user(user)
    policy, status = context(user)
    if not policy:
        return {"status": status, "awards": []}
    welcome = existing_welcome(user)
    if not welcome and needs_welcome_review(user):
        return {"status": "review_required", "awards": []}
    now = timezone.now()
    local_date = now.astimezone(ZoneInfo(policy.day_timezone)).date()
    if welcome is None:
        if user.date_joined < policy.created_at:
            from .student_rewards import eligibility_stamp
            approved = backfill_plan and backfill_plan.university_id == policy.university_id and any(
                row["user_id"] == user.pk and row["status"] == "eligible" and
                row["eligibility_stamp"] == eligibility_stamp(user, policy) for row in backfill_plan.candidates)
            if not approved:
                return {"status": "backfill_required", "awards": []}
        action, amount, key, source = WELCOME, policy.welcome_amount, "student:welcome", str(user.pk)
        status = "welcome_awarded"
    elif welcome_only:
        return {"status": "already_welcomed", "awards": []}
    elif local_date <= welcome.created_at.astimezone(ZoneInfo(policy.day_timezone)).date():
        return {"status": "welcome_day", "awards": []}
    else:
        action, amount, key, source = DAILY, policy.daily_amount, "student:daily:"+local_date.isoformat(), local_date.isoformat()
        status = "daily_awarded"
    existing = _existing(user, key)
    if existing:
        if existing.reason_code != action or existing.kind != "award":
            raise IdempotencyConflict("Student reward key belongs to another operation.")
        return {"status": "already_claimed", "awards": [{"entry_id": existing.pk, "amount": existing.amount}]}
    entry = XPLedgerEntry.objects.create(user=user, amount=amount, kind="award", reason_code=action,
        source_feature="student_verification", source_record_id=source, idempotency_key=key,
        metadata={"policy_id": policy.pk, "policy_version": policy.version, "policy_hash": policy.config_hash,
                  "day_timezone": policy.day_timezone, "competitive_eligible": False})
    _sync_profile_mirror(user, get_balance(user))
    log_audit(actor=user, action="xp.student_reward.award", target_type="XPLedgerEntry", target_id=entry.pk,
              reason="Verified student reward under reviewed policy", after={"reason_code": action, "policy_id": policy.pk, "amount": amount})
    return {"status": status, "awards": [{"entry_id": entry.pk, "amount": amount}]}


@transaction.atomic
def settle_tournament_reward(*, entry, result, action, actor, reason):
    """Derive exact finalized rewards and append compensating corrections only."""
    from cbt.models import Tournament, TournamentRewardMovement, TournamentRewardSettlement, TournamentRewardHold
    from cbt.tournaments import staff, integrity_status, expected_reward
    from accounts.student_verification import eligibility
    from common.flags import is_enabled
    from common.exceptions import ConflictError
    from .quarantine import quarantine_award
    from .models import XPQuarantine
    tournament = Tournament.objects.select_for_update().get(pk=entry.tournament_id)
    staff(actor, tournament.university_id, "settle_tournament_rewards")
    if not is_enabled("official_tournament_rewards_v1", entry.user) or tournament.state != "finalized" or result.phase != "finalized" or result.tournament_id != tournament.pk or tournament.results.order_by("-version").first().pk != result.pk:
        raise ConflictError("Only the latest finalized verified tournament version may settle.")
    if action not in ("completion", "placement") or not (reason or "").strip():
        raise ValueError("A known tournament reward action and audit reason are required.")
    user = _lock_user(entry.user)
    desired = expected_reward(tournament, entry.pk, result, action)
    movements = TournamentRewardMovement.objects.filter(entry=entry, action=action).select_related("ledger_entry")
    previous = movements.aggregate(total=Sum("ledger_entry__amount"))["total"] or 0
    if previous < 0:
        raise ValueError("Tournament reward movement history needs integrity review.")
    prior = TournamentRewardSettlement.objects.filter(entry=entry, result=result, action=action).order_by("-pk").first()
    status = "applied"
    if desired > previous and eligibility(user) != "eligible":
        status = "pending_eligibility"
    if desired > 0 and integrity_status(entry) != "cleared":
        status = "pending_integrity"
    if status == "pending_integrity" and previous > 0:
        from .quarantine import open_quarantine
        for movement in movements:
            if movement.ledger_entry.kind == XPLedgerEntry.KIND_AWARD and movement.ledger_entry.amount > 0:
                old_case = open_quarantine(movement.ledger_entry)
                case = quarantine_award(movement.ledger_entry, actor=actor, reason=f"Official tournament integrity review pending: {reason}")
                if old_case is None:
                    TournamentRewardHold.objects.get_or_create(quarantine=case, defaults={"movement": movement, "result": result})
    if desired < previous:
        # Old awards remain financial history but must no longer score. The
        # correction never mutates/deletes them or invents negative balances.
        for movement in movements:
            if movement.ledger_entry.kind == XPLedgerEntry.KIND_AWARD and movement.ledger_entry.amount > 0:
                from .quarantine import open_quarantine
                previous_case = open_quarantine(movement.ledger_entry)
                case = quarantine_award(movement.ledger_entry, actor=actor, reason=f"Official tournament result revision {result.version}: {reason}")
                if previous_case is None:
                    TournamentRewardHold.objects.get_or_create(quarantine=case, defaults={"movement": movement, "result": result})
                    from news.quarantine_review import review_quarantine
                    review_quarantine(case.pk, actor=actor, outcome="confirm",
                        reason=f"Authorized superseded tournament scoring value for result version {result.version}: {reason}")
        if get_balance(user)+desired-previous < 0:
            status = "pending_balance"
    if desired == previous and desired > 0 and status == "applied":
        # Restore only holds this workflow created, and only when the latest
        # finalized financial/scoring projection proves that clearing is safe.
        from news.quarantine_review import review_quarantine, rereview_quarantine, _validate_tournament_hold
        from news.models import QuarantineReview
        for hold in TournamentRewardHold.objects.filter(movement__entry=entry, movement__action=action,
                quarantine__state=XPQuarantine.STATE_QUARANTINED).select_related("quarantine"):
            try:
                _validate_tournament_hold(hold.quarantine, actor, "clear")
            except ConflictError:
                continue  # Obsolete scoring rows remain quarantined forever.
            if QuarantineReview.objects.filter(quarantine=hold.quarantine).exists():
                rereview_quarantine(hold.quarantine_id, actor=actor, outcome="clear", reason=f"Restored by authorized tournament version {result.version}: {reason}")
            else:
                review_quarantine(hold.quarantine_id, actor=actor, outcome="clear", reason=f"Restored by authorized tournament version {result.version}: {reason}")
    if prior and prior.status == status and prior.desired_amount == desired and (status != "applied" or desired == previous):
        return prior
    if status != "applied":
        settlement = TournamentRewardSettlement.objects.create(entry=entry, result=result, action=action, desired_amount=desired,
            previous_amount=previous, status=status, reviewer=actor, reason=reason)
        log_audit(actor=actor, action="tournament.reward.pending", target_type="TournamentRewardSettlement", target_id=settlement.pk,
            reason=reason, after={"status": status, "result_version": result.version, "action": action})
        return settlement
    if desired != previous:
        # Increasing corrections add only the difference. Decreases quarantine
        # old scoring rows and replace their scoring value with a fresh award,
        # paired with a negative adjustment to keep the financial net exact.
        award_amount = desired if desired < previous else desired-previous
        key = f"tournament:{entry.pk}:v{result.version}:{action}"
        if award_amount:
            existing = _existing(user, key+":award")
            if existing:
                raise IdempotencyConflict("Unexpected detached tournament award; review integrity before retry.")
            awarded = XPLedgerEntry.objects.create(user=user, amount=award_amount, kind="award",
                reason_code="official_tournament_"+action, source_feature="tournaments", source_record_id=str(entry.pk),
                idempotency_key=key+":award", created_by=actor,
                metadata={"tournament_id": tournament.pk, "result_version": result.version, "reward_action": action})
            _sync_profile_mirror(user, get_balance(user))
            TournamentRewardMovement.objects.create(entry=entry, result=result, action=action, ledger_entry=awarded)
        if desired < previous:
            adjustment = adjust_xp(user, amount=-previous, actor=actor,
                reason=f"Official tournament revision {result.version}; {action}: {reason}", idempotency_key=key+":compensate")
            TournamentRewardMovement.objects.create(entry=entry, result=result, action=action, ledger_entry=adjustment)
    settlement = TournamentRewardSettlement.objects.create(entry=entry, result=result, action=action, desired_amount=desired,
        previous_amount=previous, status="applied", reviewer=actor, reason=reason)
    log_audit(actor=actor, action="tournament.reward.settled", target_type="TournamentRewardSettlement", target_id=settlement.pk,
        reason=reason, after={"result_version": result.version, "action": action, "desired_amount": desired, "previous_amount": previous})
    return settlement
