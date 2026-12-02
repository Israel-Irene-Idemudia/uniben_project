"""Official v1 tournaments; ordinary timed sessions retain their contract."""
from django.conf import settings
from django.db import models
from common.models import ImmutableRecordError
from leaderboards.models import ArchiveRecord, ArchiveQuerySet


class Tournament(models.Model):
    objects = ArchiveQuerySet.as_manager()
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    course = models.ForeignKey("core.Course", on_delete=models.PROTECT)
    name = models.CharField(max_length=160)
    kind = models.CharField(max_length=20, choices=[("weekly_subject", "Weekly subject"), ("monthly_final", "Monthly final")])
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    config = models.JSONField()
    state = models.CharField(max_length=16, default="draft", choices=[(s, s) for s in ("draft", "published", "provisional", "finalized")])
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)
    finalized_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="official_tournament_window")]
        permissions = [("manage_official_tournament", "Author and publish official tournaments"),
                       ("review_tournament_integrity", "Review official tournament integrity and appeals"),
                       ("correct_tournament_results", "Approve versioned official tournament corrections"),
                       ("settle_tournament_rewards", "Settle verified official tournament rewards")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            old = type(self).objects.get(pk=self.pk)
            allowed = {"draft": {"draft", "published"}, "published": {"published", "provisional"},
                       "provisional": {"provisional", "finalized"}, "finalized": {"finalized"}}
            if self.state not in allowed[old.state]:
                raise ImmutableRecordError("Tournament lifecycle cannot move backwards.")
            if old.state != "draft" and (not kwargs.get("update_fields") or set(kwargs["update_fields"])-{"state", "finalized_at"}):
                raise ImmutableRecordError("Published tournament settings are frozen.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Tournament evidence cannot be deleted.")


class TournamentQuestion(ArchiveRecord):
    tournament = models.ForeignKey(Tournament, on_delete=models.PROTECT, related_name="bank")
    question = models.ForeignKey("cbt.Question", on_delete=models.PROTECT)
    difficulty = models.CharField(max_length=30)
    snapshot = models.JSONField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tournament", "question"], name="uniq_tournament_bank_question")]


class TournamentEntry(ArchiveRecord):
    tournament = models.ForeignKey(Tournament, on_delete=models.PROTECT, related_name="entries")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    session = models.OneToOneField("cbt.PastQuestionsSession", on_delete=models.PROTECT, related_name="tournament_entry")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tournament", "user"], name="uniq_official_tournament_attempt")]


class TournamentAccommodation(ArchiveRecord):
    tournament = models.ForeignKey(Tournament, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    extra_seconds = models.PositiveIntegerField()
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tournament", "user"], name="uniq_tournament_accommodation")]


class TournamentAnomaly(ArchiveRecord):
    entry = models.ForeignKey(TournamentEntry, on_delete=models.PROTECT, related_name="anomalies")
    code = models.CharField(max_length=50)
    evidence = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["entry", "code"], name="uniq_tournament_anomaly_code")]


class TournamentIntegrityReview(ArchiveRecord):
    reviewed_anomaly_id = models.PositiveBigIntegerField(default=0)
    entry = models.ForeignKey(TournamentEntry, on_delete=models.PROTECT, related_name="integrity_reviews")
    verdict = models.CharField(max_length=12, choices=[(s, s) for s in ("pending", "cleared", "confirmed")])
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class TournamentResultVersion(ArchiveRecord):
    tournament = models.ForeignKey(Tournament, on_delete=models.PROTECT, related_name="results")
    version = models.PositiveIntegerField()
    phase = models.CharField(max_length=12, choices=[("provisional", "Provisional"), ("finalized", "Finalized")])
    entries = models.JSONField()
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    appeal_deadline = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["tournament", "version"], name="uniq_tournament_result_version")]


class TournamentAppeal(models.Model):
    objects = ArchiveQuerySet.as_manager()
    entry = models.ForeignKey(TournamentEntry, on_delete=models.PROTECT, related_name="appeals")
    result = models.ForeignKey(TournamentResultVersion, on_delete=models.PROTECT)
    message = models.TextField()
    state = models.CharField(max_length=12, default="pending", choices=[("pending", "Pending"), ("resolved", "Resolved")])
    outcome = models.CharField(max_length=12, blank=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    review_reason = models.TextField(blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self._state.adding and (not kwargs.get("update_fields") or set(kwargs["update_fields"])-{"state", "outcome", "reviewer", "review_reason", "reviewed_at"}):
            raise ImmutableRecordError("Original appeal evidence is immutable.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Appeal evidence cannot be deleted.")


class TournamentScoreCorrection(ArchiveRecord):
    entry = models.ForeignKey(TournamentEntry, on_delete=models.PROTECT, related_name="score_corrections")
    original_score = models.PositiveIntegerField()
    corrected_score = models.PositiveIntegerField()
    appeal = models.ForeignKey(TournamentAppeal, null=True, blank=True, on_delete=models.PROTECT)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class TournamentRewardMovement(ArchiveRecord):
    entry = models.ForeignKey(TournamentEntry, on_delete=models.PROTECT, related_name="reward_movements")
    result = models.ForeignKey(TournamentResultVersion, on_delete=models.PROTECT)
    action = models.CharField(max_length=12, choices=[("completion", "Completion"), ("placement", "Placement")])
    ledger_entry = models.OneToOneField("xp.XPLedgerEntry", on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class TournamentRewardSettlement(ArchiveRecord):
    entry = models.ForeignKey(TournamentEntry, on_delete=models.PROTECT)
    result = models.ForeignKey(TournamentResultVersion, on_delete=models.PROTECT)
    action = models.CharField(max_length=12)
    desired_amount = models.PositiveIntegerField()
    previous_amount = models.IntegerField()
    status = models.CharField(max_length=24, choices=[("applied", "Applied"), ("pending_balance", "Pending balance review"), ("pending_eligibility", "Pending eligibility"), ("pending_integrity", "Pending integrity review")])
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class TournamentRewardHold(ArchiveRecord):
    movement = models.ForeignKey(TournamentRewardMovement, on_delete=models.PROTECT, related_name="holds")
    result = models.ForeignKey(TournamentResultVersion, on_delete=models.PROTECT)
    quarantine = models.OneToOneField("xp.XPQuarantine", on_delete=models.PROTECT, related_name="tournament_reward_hold")
    created_at = models.DateTimeField(auto_now_add=True)
