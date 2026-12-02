"""Contribution rules (Phase 4.2, BE-05.2, BE-05.6).

A rule set says which activities count towards department and faculty
collective boards, at what weight, and with what per-student cap. It is
published to both clients verbatim by GET /api/v1/scoring-rules.

DECISION (D-18, defaults pending Israel's approval):
- Nothing is seeded. The build does not choose which activities count, their
  weights or caps: an admin enters them, and nothing affects any board until
  a rule set is explicitly ACTIVATED by someone with the activate permission.
- An "activity" is an existing XPRule (its action_code is the ledger's
  reason_code), so contributions come from the ledger, never from a client.
- Caps are in contribution points (after the weight). A rule set must either
  set a per-student cap or be marked "uncapped" on purpose; an empty cap is
  never silently read as "no cap".
- Multi-university (D-16): optional university. Resolution is "the
  university's own active set, else the global one", which supports both a
  shared rule and per-university rules without choosing between them.

Lifecycle: draft -> active -> retired, one way. Active and retired sets are
frozen (archived boards must stay explainable); to change the rule, copy it
to a new draft and activate that. Lifecycle changes go through services.
"""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from common.models import ImmutableRecordError


class ArchiveQuerySet(models.QuerySet):
    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False, update_fields=None, unique_fields=None):
        if update_conflicts:
            raise ImmutableRecordError("Leaderboard archives cannot be overwritten.")
        return super().bulk_create(
            objs, batch_size=batch_size, ignore_conflicts=ignore_conflicts,
            update_conflicts=False, update_fields=update_fields, unique_fields=unique_fields,
        )

    def update(self, **kwargs):
        raise ImmutableRecordError("Leaderboard archives cannot be updated.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableRecordError("Leaderboard archives cannot be updated.")

    def delete(self):
        raise ImmutableRecordError("Leaderboard archives cannot be deleted.")


class ArchiveRecord(models.Model):
    """Application-level append-only protection, matching the XP ledger."""

    objects = ArchiveQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Leaderboard archives cannot be updated.")
        kwargs["force_insert"] = True
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Leaderboard archives cannot be deleted.")


class LeaderboardSnapshot(ArchiveRecord):
    """One frozen personal board, including empty boards, per closed season."""

    season = models.ForeignKey("seasons.Season", on_delete=models.PROTECT, related_name="leaderboard_snapshots")
    university = models.ForeignKey("core.University", on_delete=models.PROTECT, related_name="leaderboard_snapshots")
    scope = models.CharField(max_length=20, choices=[(s, s.title()) for s in ("department", "faculty", "university")])
    # Historical unit identity survives a rename or retirement of registry rows.
    unit_id = models.PositiveBigIntegerField()
    unit_name = models.CharField(max_length=200)
    unit_code = models.CharField(max_length=30, null=True, blank=True)
    total = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["season", "scope", "unit_id"], name="uniq_season_board_snapshot")]


class LeaderboardSnapshotEntry(ArchiveRecord):
    snapshot = models.ForeignKey(LeaderboardSnapshot, on_delete=models.PROTECT, related_name="entries")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="leaderboard_snapshot_entries")
    xp = models.PositiveBigIntegerField()
    rank = models.PositiveIntegerField()
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["snapshot", "user"], name="uniq_snapshot_user"),
            models.UniqueConstraint(fields=["snapshot", "position"], name="uniq_snapshot_position"),
            models.CheckConstraint(condition=Q(xp__gt=0, rank__gt=0, position__gt=0), name="snapshot_positive_standing"),
        ]


class SeasonClosedEvent(ArchiveRecord):
    """Durable notification event; Phase 6 owns delivery and consumption state.

    Written with the close and snapshots, never sent to an external service here.
    Also marks a complete archive when the registry contains no boards.
    """

    season = models.OneToOneField("seasons.Season", on_delete=models.PROTECT, related_name="leaderboard_closed_event")
    event_type = models.CharField(max_length=40, default="season.closed", editable=False)
    payload = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

CONTRIBUTION_CATEGORIES = (
    ("academic", "Academic achievements and learning activities"),
    ("participation", "Verified university activities and events"),
    ("quests", "Completed quests, missions and challenges"),
    ("community", "Verified academic community contributions"),
)


# The only fields services may write on a non-draft rule set.
LIFECYCLE_FIELDS = frozenset({"state", "activated_at", "activated_by", "retired_at", "updated_at"})



class ContributionRuleSet(models.Model):
    STATE_DRAFT = "draft"
    STATE_ACTIVE = "active"
    STATE_RETIRED = "retired"
    STATE_CHOICES = [
        (STATE_DRAFT, "Draft"),
        (STATE_ACTIVE, "Active"),
        (STATE_RETIRED, "Retired"),
    ]

    name = models.CharField(max_length=100)
    university = models.ForeignKey(
        "core.University",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="contribution_rule_sets",
        help_text="Empty = applies to every university that has no active rule set of its own.",
    )
    summary = models.TextField(
        blank=True, help_text="Student-facing explanation. Both apps show it exactly as written."
    )
    student_cap = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text="Most contribution points one student can add per board period.",
    )
    uncapped = models.BooleanField(
        default=False, help_text="Tick only to publish with no per-student cap on purpose."
    )
    # Empty until an author explicitly supplies policies for review.
    policies = models.JSONField(default=dict, blank=True)
    # Written only by leaderboards.services; read-only in admin.
    state = models.CharField(max_length=10, choices=STATE_CHOICES, default=STATE_DRAFT)
    activated_at = models.DateTimeField(null=True, blank=True)
    activated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    retired_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # One active set per university, plus one active global set. Two
            # partial constraints because NULLs never collide in a plain one.
            models.UniqueConstraint(
                fields=["university"],
                condition=Q(state="active", university__isnull=False),
                name="uniq_active_rule_set_per_university",
            ),
            models.UniqueConstraint(
                fields=["state"],
                condition=Q(state="active", university__isnull=True),
                name="uniq_active_global_rule_set",
            ),
            models.CheckConstraint(
                condition=Q(uncapped=False) | Q(student_cap__isnull=True),
                name="rule_set_cap_or_uncapped",
            ),
        ]
        permissions = [
            ("activate_contributionruleset", "Can activate or retire contribution rule sets"),
        ]

    def __str__(self):
        scope = self.university or "all universities"
        return f"{self.name} ({scope}, {self.state})"

    def save(self, *args, **kwargs):
        # Frozen once published. Services may still move the lifecycle fields.
        if not self._state.adding:
            stored = type(self).objects.filter(pk=self.pk).values_list("state", flat=True).first()
            if stored is not None and stored != self.STATE_DRAFT:
                fields = kwargs.get("update_fields")
                if fields is None or not set(fields) <= LIFECYCLE_FIELDS:
                    raise ImmutableRecordError(
                        "A published contribution rule set cannot be edited. Copy it to a new draft."
                    )
        super().save(*args, **kwargs)


class ContributionRuleItem(models.Model):
    """One contributing activity in a rule set."""

    rule_set = models.ForeignKey(ContributionRuleSet, on_delete=models.CASCADE, related_name="items")
    xp_rule = models.ForeignKey("xp.XPRule", on_delete=models.PROTECT, related_name="contribution_items")
    label = models.CharField(max_length=100, blank=True, help_text="Student-facing name of the activity.")
    category = models.CharField(max_length=30, choices=CONTRIBUTION_CATEGORIES, blank=True)
    # Nullable so an unfinished draft can be saved; activation refuses an
    # item without a weight.
    weight = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0.01"))],
        help_text="Contribution points per 1 XP earned from this activity.",
    )
    per_student_cap = models.PositiveIntegerField(
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text="Optional: most contribution points one student can add from this activity.",
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["rule_set", "xp_rule"], name="uniq_rule_item_per_action"),
            models.CheckConstraint(
                condition=Q(weight__isnull=True) | Q(weight__gt=0),
                name="rule_item_weight_positive",
            ),
        ]

    def __str__(self):
        return f"{self.label or self.xp_rule_id} x{self.weight}"

    def _rule_set_is_draft(self) -> bool:
        return ContributionRuleSet.objects.filter(
            pk=self.rule_set_id, state=ContributionRuleSet.STATE_DRAFT
        ).exists()

    def save(self, *args, **kwargs):
        if not self._rule_set_is_draft():
            raise ImmutableRecordError("Activities of a published rule set cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        if not self._rule_set_is_draft():
            raise ImmutableRecordError("Activities of a published rule set cannot be removed.")
        return super().delete(*args, **kwargs)


class ContributionRuleApproval(ArchiveRecord):
    """Human approval of exact draft data; approval does not activate it."""
    rule_set = models.ForeignKey(ContributionRuleSet, on_delete=models.PROTECT, related_name="approvals")
    configuration_hash = models.CharField(max_length=64)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("approve_contribution_rules", "Record business approval of contribution rules"), ("preview_collective", "Preview non-final collective standings")]


class SeasonContributionRules(ArchiveRecord):
    season = models.ForeignKey("seasons.Season", on_delete=models.PROTECT)
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    rule_set = models.ForeignKey(ContributionRuleSet, on_delete=models.PROTECT)
    approval = models.ForeignKey(ContributionRuleApproval, on_delete=models.PROTECT)
    configuration = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["season", "university"], name="uniq_season_collective_rules")]


class CollectiveSnapshot(ArchiveRecord):
    binding = models.ForeignKey(SeasonContributionRules, on_delete=models.PROTECT, related_name="snapshots")
    scope = models.CharField(max_length=20, choices=[("department", "Department"), ("faculty", "Faculty"), ("university", "University")])
    status = models.CharField(max_length=30)
    reason = models.TextField(blank=True)
    entries = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["binding", "scope"], name="uniq_collective_snapshot_scope")]


class CollectiveMembershipFreeze(ArchiveRecord):
    binding = models.OneToOneField(SeasonContributionRules, on_delete=models.PROTECT)
    cutoff = models.DateTimeField()
    calendar_timezone = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)


class CollectiveMember(ArchiveRecord):
    freeze = models.ForeignKey(CollectiveMembershipFreeze, on_delete=models.PROTECT, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    faculty = models.ForeignKey("core.Faculty", on_delete=models.PROTECT)
    department = models.ForeignKey("core.Department", on_delete=models.PROTECT)
    eligibility_event = models.ForeignKey("accounts.StudentEligibilityEvent", on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["freeze", "user"], name="uniq_collective_frozen_member")]


class CollectiveActivity(ArchiveRecord):
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    kind = models.CharField(max_length=20, choices=[(k, k) for k in ("practice", "assessment", "quest", "participation", "contribution")])
    source_key = models.CharField(max_length=120, unique=True)
    practice_session = models.OneToOneField("cbt.PastQuestionsSession", null=True, blank=True, on_delete=models.PROTECT)
    quest_progress = models.OneToOneField("quests.QuestProgress", null=True, blank=True, on_delete=models.PROTECT)
    attendance = models.OneToOneField("events.EventRegistration", null=True, blank=True, on_delete=models.PROTECT)
    material = models.OneToOneField("materials.Material", null=True, blank=True, on_delete=models.PROTECT)
    ledger_entry = models.ForeignKey("xp.XPLedgerEntry", null=True, blank=True, on_delete=models.PROTECT)
    occurred_at = models.DateTimeField()
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    evidence = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("verify_collective_activity", "Verify assessments, original contributions and collective integrity reviews")]
        indexes = [models.Index(fields=["university", "occurred_at"], name="collective_activity_time_idx")]
        constraints = [models.CheckConstraint(condition=(
            models.Q(practice_session__isnull=False, quest_progress__isnull=True, attendance__isnull=True, material__isnull=True) |
            models.Q(practice_session__isnull=True, quest_progress__isnull=False, attendance__isnull=True, material__isnull=True) |
            models.Q(practice_session__isnull=True, quest_progress__isnull=True, attendance__isnull=False, material__isnull=True) |
            models.Q(practice_session__isnull=True, quest_progress__isnull=True, attendance__isnull=True, material__isnull=False)), name="collective_activity_one_proof")]


class CollectiveActivityReview(ArchiveRecord):
    activity = models.ForeignKey(CollectiveActivity, on_delete=models.PROTECT, related_name="reviews")
    verdict = models.CharField(max_length=12, choices=[(v, v) for v in ("quarantined", "cleared", "confirmed")])
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class CollectiveRankingCorrection(ArchiveRecord):
    snapshot = models.ForeignKey(CollectiveSnapshot, on_delete=models.PROTECT, related_name="corrections")
    version = models.PositiveIntegerField()
    entries = models.JSONField()
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["snapshot", "version"], name="uniq_collective_correction_version")]


class CollectiveAssessmentVerification(ArchiveRecord):
    activity = models.OneToOneField(CollectiveActivity, on_delete=models.PROTECT, related_name="assessment_verification")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    score = models.DecimalField(max_digits=14, decimal_places=2)
    maximum = models.DecimalField(max_digits=14, decimal_places=2)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class CollectiveMembershipCorrection(ArchiveRecord):
    freeze = models.ForeignKey(CollectiveMembershipFreeze, on_delete=models.PROTECT, related_name="corrections")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    faculty = models.ForeignKey("core.Faculty", on_delete=models.PROTECT)
    department = models.ForeignKey("core.Department", on_delete=models.PROTECT)
    excluded = models.BooleanField(default=False)
    before = models.JSONField()
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["freeze", "user", "version"], name="uniq_collective_member_correction")]


class CollectiveScoringEvidence(ArchiveRecord):
    binding = models.OneToOneField(SeasonContributionRules, on_delete=models.PROTECT)
    inputs = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
