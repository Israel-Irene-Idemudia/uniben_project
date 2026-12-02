"""Server-only economic operations. No client amount or legacy balance conversion."""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from accounts.account_state import ACTIVE, get_account_state
from common.exceptions import ConflictError
from common.flags import is_enabled
from common.services import log_audit
from news.services import university_id_for
from .models import CoinRule, CoinTransaction, CosmeticItem, CosmeticPurchase, CosmeticEquipment

DEFAULT_RULES = {
    "practice": {"amount": 2, "daily_cap": 6, "weekly_cap": None},
    "quest": {"amount": 5, "daily_cap": 15, "weekly_cap": None},
    "level": {"amount": 10, "daily_cap": None, "weekly_cap": None},
    "contribution": {"amount": 10, "daily_cap": None, "weekly_cap": 20},
    "tournament_first": {"amount": 30, "daily_cap": None, "weekly_cap": None},
    "tournament_second": {"amount": 20, "daily_cap": None, "weekly_cap": None},
    "tournament_third": {"amount": 10, "daily_cap": None, "weekly_cap": None},
}


def require(user, flag="coins_v1"):
    if not user.is_active or get_account_state(user) != ACTIVE:
        raise PermissionDenied("An active account is required.")
    if not is_enabled(flag, user):
        raise NotFound("This economy feature is unavailable.")
    if university_id_for(user) is None:
        raise PermissionDenied("A university affiliation is required.")


def staff(actor, permission):
    require(actor)
    if not actor.is_staff or not actor.has_perm("rewards." + permission):
        raise PermissionDenied("Economy staff permission required.")


def key(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ValidationError("Supply a nonempty idempotency key up to 128 characters.")
    return value


def reason(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise ValidationError("Supply an audit reason up to 500 characters.")
    return value.strip()


def balance(user):
    return CoinTransaction.objects.filter(user=user).aggregate(total=Sum("amount"))["total"] or 0


def audit(actor, action, row, why):
    log_audit(actor=actor, action="coins." + action, target_type=type(row).__name__, target_id=row.pk,
              reason=why, after={"record_id": row.pk})


@transaction.atomic
def publish_rule(*, actor, code, amount, daily_cap, weekly_cap, effective_at, why, enabled=False):
    staff(actor, "manage_coin_rules")
    if not actor.is_superuser:
        raise PermissionDenied("Global Coin rule publication requires a superuser.")
    why = reason(why)
    if code not in DEFAULT_RULES or type(amount) is not int or not 1 <= amount <= 1000000:
        raise ValidationError("Unsupported rule or invalid amount.")
    if any(v is not None and (type(v) is not int or not amount <= v <= 1000000) for v in (daily_cap, weekly_cap)):
        raise ValidationError("Caps must be null or bounded integers at least the award amount.")
    if code in ("level", "tournament_first", "tournament_second", "tournament_third") and (daily_cap is not None or weekly_cap is not None):
        raise ValidationError("Milestone and finalized-placement rules use source uniqueness, not period caps.")
    if type(enabled) is not bool or timezone.is_naive(effective_at) or effective_at < timezone.now():
        raise ValidationError("Publish an aware current/future rule version.")
    from core.models import University
    list(University.objects.select_for_update().order_by("pk"))
    latest = CoinRule.objects.filter(code=code).order_by("-version").first()
    row = CoinRule.objects.create(code=code, version=latest.version+1 if latest else 1, amount=amount,
        daily_cap=daily_cap, weekly_cap=weekly_cap, effective_at=effective_at, enabled=enabled, actor=actor, reason=why)
    audit(actor, "rule", row, why)
    return row


def rule_for(code):
    row = CoinRule.objects.filter(code=code, effective_at__lte=timezone.now()).order_by("-effective_at", "-version").first()
    return row if row and row.enabled else None


def windows(user, now):
    from datetime import datetime, time, timedelta
    from zoneinfo import ZoneInfo
    from core.models import University
    zone_name = University.objects.get(pk=university_id_for(user)).competition_timezone
    if not zone_name:
        raise ValidationError("Configure the university reward timezone before enabling earnings.")
    zone = ZoneInfo(zone_name)
    local = now.astimezone(zone)
    day = datetime.combine(local.date(), time.min, tzinfo=zone)
    week = day - timedelta(days=day.weekday())
    return day, day+timedelta(days=1), week, week+timedelta(days=7), str(zone)


def _award_locked(*, user, code, source_type, source_id, metadata=None, eligible_at=None):
    """Internal: caller holds user lock and has verified immutable domain proof.

    Missing/off rules yield no historical entitlement; zero receipts permanently
    consume capped sources. Rule changes do not reset a user's consumed quota.
    """
    from accounts.student_verification import eligibility
    require(user)
    require(user, "coin_earnings_v1")
    if eligibility(user) != "eligible":
        raise PermissionDenied("Verified reward eligibility required.")
    rule = rule_for(code)
    if rule is None or (eligible_at is not None and eligible_at < rule.effective_at):
        return None
    source_id = str(source_id)
    previous = CoinTransaction.objects.filter(user=user, kind="award", source_type=source_type, source_id=source_id).first()
    if previous:
        return previous
    day, day_end, week, week_end, zone = windows(user, timezone.now())
    claims = CoinTransaction.objects.filter(user=user, kind="award", rule__code=code, amount__gt=0)
    capped = any(cap is not None and (claims.filter(created_at__gte=start, created_at__lt=end).aggregate(total=Sum("amount"))["total"] or 0)+rule.amount > cap
                 for cap, start, end in ((rule.daily_cap, day, day_end), (rule.weekly_cap, week, week_end)))
    row = CoinTransaction.objects.create(user=user, university_id=university_id_for(user), amount=0 if capped else rule.amount,
        kind="award", source_type=source_type, source_id=source_id, idempotency_key=key(f"award:{source_type}:{source_id}"),
        rule=rule, reason="Reward cap reached" if capped else "Verified server activity",
        metadata={**(metadata or {}), "code": code, "version": rule.version, "timezone": zone, "capped": capped})
    audit(user, "capped" if capped else "award", row, row.reason)
    return row


@transaction.atomic
def adjust(*, actor, user, amount, idempotency_key, why, original_id=None):
    staff(actor, "adjust_coins")
    require(user)
    why, idempotency_key = reason(why), key(idempotency_key)
    if type(amount) is not int or amount == 0 or abs(amount) > 1000000:
        raise ValidationError("Supply a bounded nonzero integer adjustment.")
    if not actor.is_superuser and university_id_for(actor) != university_id_for(user):
        raise PermissionDenied("Cross-university adjustment denied.")
    get_user_model().objects.select_for_update().get(pk=user.pk)
    previous = CoinTransaction.objects.filter(user=user, idempotency_key=idempotency_key).first()
    if previous:
        if (previous.kind, previous.amount, previous.reason, previous.original_id, previous.actor_id) != ("adjustment", amount, why, original_id, actor.pk):
            raise ConflictError("Adjustment key already used with different inputs.")
        return previous
    original = CoinTransaction.objects.filter(pk=original_id, user=user).first() if original_id else None
    if original_id and original is None:
        raise NotFound("Original owned transaction not found.")
    if balance(user) + amount < 0:
        raise ConflictError("Correction requires reconciliation; wallet cannot become negative.")
    import hashlib
    row = CoinTransaction.objects.create(user=user, university_id=university_id_for(user), amount=amount,
        kind="adjustment", source_type="staff", source_id=hashlib.sha256(idempotency_key.encode()).hexdigest(), idempotency_key=idempotency_key,
        original=original, actor=actor, reason=why)
    audit(actor, "adjust", row, why)
    return row


def catalogue():
    # Resolve the latest effective version *before* filtering enabled, so a
    # disabling version never falls back to an older price.
    latest = {}
    for item in CosmeticItem.objects.filter(effective_at__lte=timezone.now()).order_by("sku", "-effective_at", "-version"):
        latest.setdefault(item.sku, item)
    return {sku: item for sku, item in latest.items() if item.enabled}


@transaction.atomic
def publish_item(*, actor, sku, name, slot, price, asset, licence, effective_at, why, enabled=False, avatar_version=1):
    staff(actor, "manage_cosmetics")
    why = reason(why)
    from django.core.validators import validate_slug
    from django.core.exceptions import ValidationError as DjangoValidationError
    try:
        validate_slug(sku)
    except DjangoValidationError:
        raise ValidationError("Invalid cosmetic SKU.") from None
    if not sku or len(sku) > 80 or not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise ValidationError("Supply a bounded SKU and name.")
    if slot not in ("head", "eyes", "back", "feet", "upper_body") or type(price) is not int or not 1 <= price <= 1000000:
        raise ValidationError("A licensed cosmetic slot and positive integer price are required.")
    if not all(isinstance(v, str) and v.strip() for v in (asset, licence)) or len(asset) > 255 or len(licence) > 500:
        raise ValidationError("An approved asset mapping and licence are required.")
    if type(enabled) is not bool or type(avatar_version) is not int or avatar_version < 1:
        raise ValidationError("Invalid availability or avatar version.")
    if timezone.is_naive(effective_at) or effective_at < timezone.now():
        raise ValidationError("Publish an aware current/future effective date.")
    # Shared parent serializes first version creation across staff actors.
    from core.models import University
    list(University.objects.select_for_update().order_by("pk"))
    # Global catalogue requires global authoring authority.
    if not actor.is_superuser:
        raise PermissionDenied("Global catalogue publication requires a superuser.")
    latest = CosmeticItem.objects.filter(sku=sku).order_by("-version").first()
    row = CosmeticItem.objects.create(sku=sku, version=latest.version+1 if latest else 1, name=name,
        slot=slot, price=price, asset=asset, licence=licence, effective_at=effective_at,
        enabled=enabled, avatar_version=avatar_version, actor=actor, reason=why)
    audit(actor, "catalogue", row, why)
    return row


@transaction.atomic
def purchase(*, user, sku, item_version, idempotency_key):
    require(user)
    require(user, "coin_shop_v1")
    idempotency_key = key(idempotency_key)
    get_user_model().objects.select_for_update().get(pk=user.pk)
    previous = CosmeticPurchase.objects.select_related("item").filter(user=user, idempotency_key=idempotency_key).first()
    if previous:
        if (previous.sku, previous.item.version) != (sku, item_version):
            raise ConflictError("Purchase key already used with different inputs.")
        return previous
    item = catalogue().get(sku)
    if item is None:
        raise NotFound("Cosmetic is unavailable.")
    if type(item_version) is not int or item_version != item.version:
        raise ConflictError("The price version changed; confirm the current catalogue price.")
    if CosmeticPurchase.objects.filter(user=user, sku=sku).exists():
        raise ConflictError("Cosmetic is already owned.")
    if balance(user) < item.price:
        raise ConflictError("Insufficient SK Coins.")
    debit = CoinTransaction.objects.create(user=user, university_id=university_id_for(user), amount=-item.price,
        kind="spend", source_type="cosmetic", source_id=sku, idempotency_key="buy:" + str(item.pk) + ":" + str(user.pk),
        reason="Cosmetic purchase", metadata={"item_id": item.pk, "version": item.version, "price": item.price})
    row = CosmeticPurchase.objects.create(user=user, item=item, sku=sku, debit=debit, price=item.price, idempotency_key=idempotency_key)
    audit(user, "purchase", row, "Cosmetic purchase")
    return row


@transaction.atomic
def equip(*, user, purchase_id, avatar_version):
    require(user)
    require(user, "coin_shop_v1")
    get_user_model().objects.select_for_update().get(pk=user.pk)
    row = CosmeticPurchase.objects.select_related("item").filter(pk=purchase_id, user=user).first()
    if row is None:
        raise NotFound("Owned cosmetic not found.")
    if row.item.avatar_version != avatar_version:
        raise ConflictError("Cosmetic is incompatible with this avatar version.")
    obj, _ = CosmeticEquipment.objects.update_or_create(user=user, slot=row.item.slot, defaults={"purchase": row})
    audit(user, "equip", obj, "Equipped owned cosmetic")
    return obj
