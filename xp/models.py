"""XP ledger models (BE-04, DATA-04).

NAMING: everything here is "XP..." or "LevelConfig". Never call an XP level
"Level": core.Level already means the academic level (100L, 200L).

DECISION (Phase 4.1, season): the ledger still has NO season column. A row
belongs to a season when its created_at falls in the season's window (see
seasons/models.py for why). Supersedes the Phase 3 plan to add a nullable FK.
"""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from common.models import ImmutableRecordError


class Badge(models.Model):
    code = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=120)
    icon = models.CharField(max_length=255, blank=True)
    criteria = models.JSONField(help_text='{"action": "past_questions_practice", "metric": "count", "target": 6}')
    university = models.ForeignKey("core.University", null=True, blank=True, on_delete=models.PROTECT)
    secret = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        from .badges import validate_criteria
        validate_criteria(self.criteria)
        if self.pk and self.awards.exists():
            old = type(self).objects.get(pk=self.pk)
            if any(getattr(old, field) != getattr(self, field) for field in ("code", "criteria", "university_id")):
                from django.core.exceptions import ValidationError
                raise ValidationError("Awarded criteria and scope are frozen; retire and author a new definition.")

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


class BadgeAwardQuerySet(models.QuerySet):
    def update(self, **kwargs):
        _immutable_badge()

    def bulk_update(self, *args, **kwargs):
        _immutable_badge()

    def delete(self):
        _immutable_badge()


class StudentBadge(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    badge = models.ForeignKey(Badge, related_name="awards", on_delete=models.PROTECT)
    trigger = models.ForeignKey("xp.XPLedgerEntry", on_delete=models.PROTECT)
    definition = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    objects = BadgeAwardQuerySet.as_manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "badge"], name="uniq_student_badge")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            _immutable_badge()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        _immutable_badge()


def _immutable_badge():
    raise ImmutableRecordError("Badge awards are immutable.")


class XPLedgerEntryQuerySet(models.QuerySet):
    """No bulk path may rewrite or remove ledger rows (BE-04.1).

    bulk_create stays allowed: appending is what a ledger does. The opening
    balance migration uses historical models, which do not carry this class,
    so its reverse step can still remove its own rows.
    """

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False, update_fields=None, unique_fields=None):
        if update_conflicts:
            raise ImmutableRecordError("XP ledger rows cannot be overwritten.")
        return super().bulk_create(objs, batch_size=batch_size, ignore_conflicts=ignore_conflicts,
            update_conflicts=False, update_fields=update_fields, unique_fields=unique_fields)

    def update(self, **kwargs):
        raise ImmutableRecordError("XP ledger rows cannot be updated.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableRecordError("XP ledger rows cannot be updated.")

    def delete(self):
        raise ImmutableRecordError("XP ledger rows cannot be deleted.")


class XPLedgerEntry(models.Model):
    """One append-only row per XP movement. Balances are SUMS of these rows.

    Write rows only through xp.services. There is no update or delete path.
    user and created_by are PROTECT (never CASCADE): history must survive, and
    account deletion anonymises instead of deleting (BE-01.6, DATA-17).

    amount is signed: awards are >= 0 (0 means "attempted but capped", see
    services.award_xp), spends are < 0, adjustments are non-zero either way,
    opening balances are > 0. The CHECK constraint enforces that in the DB.
    """

    KIND_AWARD = "award"
    KIND_SPEND = "spend"
    KIND_ADJUSTMENT = "adjustment"
    KIND_OPENING_BALANCE = "opening_balance"
    KIND_CHOICES = [
        (KIND_AWARD, "Award"),
        (KIND_SPEND, "Spend"),
        (KIND_ADJUSTMENT, "Adjustment"),
        (KIND_OPENING_BALANCE, "Opening balance"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="xp_entries"
    )
    amount = models.IntegerField()
    kind = models.CharField(max_length=20, choices=KIND_CHOICES)
    reason_code = models.CharField(max_length=100)
    source_feature = models.CharField(max_length=50)
    source_record_id = models.CharField(max_length=100, blank=True)
    idempotency_key = models.CharField(max_length=128)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    objects = XPLedgerEntryQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # The real double-award guard (BE-04.3): same user + same key = one row.
            models.UniqueConstraint(
                fields=["user", "idempotency_key"],
                name="uniq_xp_ledger_user_idempotency_key",
            ),
            models.CheckConstraint(
                condition=(
                    Q(kind="award", amount__gte=0)
                    | Q(kind="spend", amount__lt=0)
                    | (Q(kind="adjustment") & ~Q(amount=0))
                    | Q(kind="opening_balance", amount__gt=0)
                ),
                name="xp_ledger_amount_matches_kind",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "created_at"], name="xp_ledger_user_created_idx"),
            models.Index(
                fields=["user", "reason_code", "created_at"], name="xp_ledger_user_reason_idx"
            ),
        ]

    def __str__(self):
        return f"user {self.user_id}: {self.kind} {self.amount} ({self.reason_code})"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("XP ledger rows cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("XP ledger rows cannot be deleted.")


class XPQuarantineQuerySet(models.QuerySet):
    """Quarantine rows are evidence too: no bulk rewrite or removal."""

    def update(self, **kwargs):
        raise ImmutableRecordError("Quarantine records cannot be updated.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableRecordError("Quarantine records cannot be updated.")

    def delete(self):
        raise ImmutableRecordError("Quarantine records cannot be deleted.")


class XPQuarantine(models.Model):
    """One award held off the leaderboards for review (Phase 4.5, BE-05.5).

    Minimum needed for correct board scoring. DECISIONS.md D-22 sets the
    boundary:
    - Phase 4.5 (here): a row linked to ONE ledger entry, written only by
      xp.quarantine.quarantine_award (permission + reason + AuditLog).
      While state is `quarantined` the award scores on no board.
    - Phase 5.8 / 6.7: detectors, the review queue, clear/uphold decisions,
      appeals and release. They move `state` on from `quarantined`; any
      other state scores normally again, so no board change is needed then.

    The ledger row itself is never changed: quarantine is a separate record,
    so the original transaction stays exactly as written (BE-04.1).
    Quarantine does NOT change the spendable balance, lifetime XP or level
    (D-2); it is a leaderboard exclusion only, which is all BE-05.5 asks.
    """

    STATE_QUARANTINED = "quarantined"
    # Reserved for the Phase 5.8 review outcome. Nothing writes it yet.
    STATE_CLEARED = "cleared"
    STATE_CHOICES = [
        (STATE_QUARANTINED, "Quarantined (off the boards)"),
        (STATE_CLEARED, "Cleared (counts again)"),
    ]
    # Board scoring excludes an award while ANY of its rows is in one of these.
    EXCLUDING_STATES = (STATE_QUARANTINED,)

    SOURCE_MANUAL = "manual"  # Phase 5.8 detectors add their own codes.

    entry = models.ForeignKey(
        XPLedgerEntry, on_delete=models.PROTECT, related_name="quarantines"
    )
    state = models.CharField(max_length=20, choices=STATE_CHOICES, default=STATE_QUARANTINED)
    source = models.CharField(max_length=50, default=SOURCE_MANUAL)
    reason = models.TextField()
    # Nullable only so a Phase 5.8 detector can flag without a person;
    # the 4.5 service always requires an actor.
    flagged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = XPQuarantineQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "XP quarantine"
        verbose_name_plural = "XP quarantines"
        # Only "view" by default: the generic add/change/delete permissions
        # must not grant the power to quarantine.
        default_permissions = ("view",)
        permissions = [("quarantine_xp_award", "Can quarantine an XP award (off the leaderboards)")]
        constraints = [
            # One open case per award. Closed rows (5.8) stay as history.
            models.UniqueConstraint(
                fields=["entry"],
                condition=Q(state="quarantined"),
                name="uniq_open_xp_quarantine_per_entry",
            ),
        ]

    def __str__(self):
        return f"entry {self.entry_id}: {self.state}"

    def save(self, *args, **kwargs):
        # Append-only in 4.5. Phase 5.8 adds the audited state transition.
        if not self._state.adding:
            raise ImmutableRecordError("Quarantine records cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Quarantine records cannot be deleted.")


class XPAdjustment(XPLedgerEntry):
    """Admin-only view of adjustment rows, used for the 'adjust XP' form
    (BE-04.7). A proxy: no table of its own."""

    class Meta:
        proxy = True
        verbose_name = "XP adjustment"
        verbose_name_plural = "XP adjustments"


class XPRule(models.Model):
    """How much an action earns and how it is limited (BE-04.4, BE-04.5).

    Data, not code: edited in admin, every edit audited, effective for NEW
    awards immediately (season-boundary effective dates need Seasons, Phase 4).
    Caps and diminishing returns use the Africa/Lagos day.

    diminishing_after / diminishing_percent: once a student has earned
    `diminishing_after` awards for this action today, each further award is
    paid at `diminishing_percent`% (never below 1 XP).
    """

    action_code = models.SlugField(max_length=100, unique=True)
    amount = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    daily_cap = models.PositiveIntegerField(
        null=True, blank=True, help_text="Max XP per student per day. Empty = no cap."
    )
    diminishing_after = models.PositiveIntegerField(null=True, blank=True)
    diminishing_percent = models.PositiveSmallIntegerField(
        default=50, validators=[MinValueValidator(1), MaxValueValidator(99)]
    )
    is_active = models.BooleanField(default=True)
    description = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["action_code"]

    def __str__(self):
        return f"{self.action_code} (+{self.amount})"


class LevelConfig(models.Model):
    """One rung of the XP level curve (BE-04.4). Named LevelConfig on purpose.

    A student's level is the highest level whose xp_threshold is <= their
    LIFETIME XP. To change a rung, add a row with a later effective_from.
    """

    level = models.PositiveIntegerField()
    xp_threshold = models.PositiveIntegerField()
    title = models.CharField(max_length=100)
    effective_from = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["level", "effective_from"]
        constraints = [
            models.UniqueConstraint(
                fields=["level", "effective_from"], name="uniq_level_config_level_from"
            )
        ]

    def __str__(self):
        return f"Level {self.level}: {self.title} (from {self.xp_threshold} XP)"


class RewardPolicyQuerySet(models.QuerySet):
    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False, update_fields=None, unique_fields=None):
        if update_conflicts:
            from common.models import ImmutableRecordError
            raise ImmutableRecordError("Reward evidence cannot be overwritten.")
        return super().bulk_create(objs, batch_size=batch_size, ignore_conflicts=ignore_conflicts,
            update_conflicts=False, update_fields=update_fields, unique_fields=unique_fields)

    def update(self, **kwargs):
        raise ImmutableRecordError("Published reward policies are immutable.")

    def bulk_update(self, *args, **kwargs):
        raise ImmutableRecordError("Published reward policies are immutable.")

    def delete(self):
        raise ImmutableRecordError("Published reward policies are immutable.")


class PracticeRewardPolicy(models.Model):
    """Reviewed future cutover; historical XPRule and ledger rows stay intact."""
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    version = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    amount = models.PositiveIntegerField(default=10)
    daily_count_cap = models.PositiveIntegerField(default=6)
    day_timezone = models.CharField(max_length=64)
    effective_from = models.DateTimeField()
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    legacy_rule_snapshot = models.JSONField()
    config_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = RewardPolicyQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["university", "version"], name="uniq_practice_policy_version"),
            models.UniqueConstraint(fields=["university", "effective_from"], name="uniq_practice_policy_start"),
            models.CheckConstraint(condition=models.Q(amount=10, daily_count_cap=6), name="practice_v1_approved_defaults"),
        ]
        permissions = [("schedule_practice_rewards", "Schedule reviewed practice reward policies")]
        ordering = ["university_id", "version"]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Published reward policies are immutable.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Published reward policies are immutable.")


class StudentRewardPolicy(models.Model):
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    version = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    welcome_amount = models.PositiveIntegerField(default=50, validators=[MinValueValidator(1)])
    daily_amount = models.PositiveIntegerField(default=5, validators=[MinValueValidator(1)])
    day_timezone = models.CharField(max_length=64)
    effective_from = models.DateTimeField()
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    config_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = RewardPolicyQuerySet.as_manager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["university", "version"], name="uniq_student_reward_version"),
                       models.UniqueConstraint(fields=["university", "effective_from"], name="uniq_student_reward_start")]
        permissions = [("manage_student_rewards", "Review welcome/daily reward policies, equivalent awards and backfills")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Published reward policies are immutable.")
        self.full_clean()
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Published reward policies are immutable.")


class WelcomeRecognition(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    equivalent_entry = models.OneToOneField("xp.XPLedgerEntry", null=True, blank=True, on_delete=models.PROTECT)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    objects = RewardPolicyQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Welcome recognition is immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Welcome recognition is immutable.")


class WelcomeBackfillPlan(models.Model):
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    candidates = models.JSONField()
    plan_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    objects = RewardPolicyQuerySet.as_manager()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Backfill plans are immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Backfill plans are immutable.")
