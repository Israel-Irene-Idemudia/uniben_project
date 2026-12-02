"""Data-driven personal quests. No reward values or schedules are seeded."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from common.models import ImmutableRecordError


class QuestQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableRecordError("Quest edits must use the authoring lifecycle.")

    def bulk_update(self, *args, **kwargs):
        raise ImmutableRecordError("Quest edits must use the authoring lifecycle.")

    def delete(self):
        raise ImmutableRecordError("Retire quests instead of deleting them.")


class Quest(models.Model):
    objects = QuestQuerySet.as_manager()
    TYPES = [(s, s.title()) for s in ("daily", "weekly", "seasonal", "event", "department", "faculty", "discovery", "group", "learning")]
    TARGETS = [(s, label) for s, label in [("past_questions", "Legacy Past Questions exam session"), ("past_questions_practice", "Past Questions practice by course"), ("event", "Event attendance"), ("poi", "POI check-in (later)"), ("course", "Course progress (later)"), ("course_section", "Verified course-section checkpoint"), ("classroom", "Classroom (later)")]]
    title = models.CharField(max_length=200)
    description = models.TextField()
    kind = models.CharField(max_length=20, choices=TYPES)
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    target_type = models.CharField(max_length=30, choices=TARGETS)
    target_id = models.PositiveBigIntegerField(validators=[MinValueValidator(1)])
    completion_rule = models.JSONField(default=dict, blank=True)
    reward_xp = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    faculty = models.ForeignKey("core.Faculty", on_delete=models.PROTECT, null=True, blank=True)
    department = models.ForeignKey("core.Department", on_delete=models.PROTECT, null=True, blank=True)
    min_academic_level = models.PositiveSmallIntegerField(null=True, blank=True)
    max_academic_level = models.PositiveSmallIntegerField(null=True, blank=True)
    repeatable = models.BooleanField(default=False)
    state = models.CharField(max_length=20, choices=[("draft", "Draft"), ("published", "Published"), ("retired", "Retired")], default="draft")
    season = models.ForeignKey("seasons.Season", on_delete=models.PROTECT, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    retired_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="quest_positive_window"),
            models.CheckConstraint(condition=Q(reward_xp__gt=0, target_id__gt=0), name="quest_positive_reward_target"),
            models.CheckConstraint(condition=Q(min_academic_level__isnull=True) | Q(max_academic_level__isnull=True) | Q(max_academic_level__gte=F("min_academic_level")), name="quest_valid_level_range"),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError("The quest must end after it starts.")
        if self.min_academic_level is not None and self.max_academic_level is not None and self.max_academic_level < self.min_academic_level:
            raise ValidationError("Academic level range is reversed.")
        if self.faculty_id and self.faculty.university_id != self.university_id:
            raise ValidationError("Audience faculty belongs to another university.")
        if self.department_id and (self.department.faculty.university_id != self.university_id or self.faculty_id and self.department.faculty_id != self.faculty_id):
            raise ValidationError("Audience department does not belong to this university/faculty.")
        if self.season_id and self.starts_at and self.ends_at and (self.starts_at < self.season.starts_at or self.ends_at > self.season.ends_at):
            raise ValidationError("Quest availability must be inside its configured season.")

    def save(self, *args, **kwargs):
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if old.state != "draft":
                fields = set(kwargs.get("update_fields") or [])
                if not fields or fields - {"state", "retired_at"} or self.state not in {old.state, "retired"}:
                    raise ImmutableRecordError("Published quests are frozen; retire and author a new quest.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Retire quests instead of deleting them.")


class QuestProgress(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="quest_progress")
    quest = models.ForeignKey(Quest, on_delete=models.PROTECT, related_name="progress")
    state = models.CharField(max_length=20, choices=[(s, s.replace("_", " ").title()) for s in ("available", "in_progress", "completed", "claimed", "expired")], default="in_progress")
    accepted_at = models.DateTimeField()
    completed_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    session = models.ForeignKey("cbt.ExamSession", on_delete=models.PROTECT, null=True, blank=True)
    past_questions_session = models.ForeignKey("cbt.PastQuestionsSession", on_delete=models.PROTECT, null=True, blank=True)
    attendance = models.ForeignKey("events.EventRegistration", on_delete=models.PROTECT, null=True, blank=True)
    course_progress = models.ForeignKey("course.CourseProgress", on_delete=models.PROTECT, null=True, blank=True)
    ledger_entry = models.OneToOneField("xp.XPLedgerEntry", on_delete=models.PROTECT, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "quest"], name="uniq_user_quest_progress"),
            models.CheckConstraint(condition=~Q(state__in=["completed", "claimed"]) | ((Q(session__isnull=False, attendance__isnull=True, past_questions_session__isnull=True, course_progress__isnull=True) | Q(session__isnull=True, attendance__isnull=False, past_questions_session__isnull=True, course_progress__isnull=True) | Q(session__isnull=True, attendance__isnull=True, past_questions_session__isnull=False, course_progress__isnull=True) | Q(session__isnull=True, attendance__isnull=True, past_questions_session__isnull=True, course_progress__isnull=False)) & Q(completed_at__isnull=False)), name="completed_quest_has_proof"),
            models.CheckConstraint(condition=~Q(state="claimed") | Q(ledger_entry__isnull=False, claimed_at__isnull=False), name="claimed_quest_has_ledger"),
        ]
