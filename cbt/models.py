import secrets
import uuid
from decimal import Decimal
from django.db import models
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError

User = settings.AUTH_USER_MODEL

def gen_token():
    return secrets.token_urlsafe(48)

class Exam(models.Model):
    title = models.CharField(max_length=255)
    # MODIFIED: The course field is now required.
    course = models.ForeignKey('core.Course', on_delete=models.CASCADE)
    instructions = models.TextField(blank=True)
    start_time = models.DateTimeField(null=True, blank=True)
    end_time = models.DateTimeField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=30)
    shuffle_questions = models.BooleanField(default=True)
    negative_mark = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('0'))
    is_published = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title

class Question(models.Model):
    QTYPE_MCQ = 'mcq'
    QTYPE_MULTI = 'multi'
    QTYPE_TEXT = 'text'
    QTYPE_CHOICES = [
        (QTYPE_MCQ, 'Single choice'),
        (QTYPE_MULTI, 'Multiple choice'),
        (QTYPE_TEXT, 'Text answer'),
    ]

    text = models.TextField()
    qtype = models.CharField(max_length=10, choices=QTYPE_CHOICES, default=QTYPE_MCQ)
    marks = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal('1'))
    attachment = models.FileField(upload_to='question_files/', null=True, blank=True)
    topic = models.CharField(max_length=200, blank=True)
    difficulty = models.CharField(max_length=30, blank=True)
    source_reference = models.CharField(max_length=500, blank=True)
    rights_status = models.CharField(max_length=20, choices=[("unreviewed", "Unreviewed"), ("cleared", "Cleared by authorised reviewer"), ("restricted", "Restricted")], default="unreviewed")
    explanation = models.TextField(blank=True)
    marking_guide = models.TextField(blank=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("review_question_rights", "Review question source and rights metadata")]

    def __str__(self):
        txt = self.text[:75]
        return f"Q{self.id}: {txt}"

class Option(models.Model):
    question = models.ForeignKey(Question, related_name='options', on_delete=models.CASCADE)
    text = models.CharField(max_length=2000)
    is_correct = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.text[:80]

class ExamQuestion(models.Model):
    exam = models.ForeignKey(Exam, related_name='exam_questions', on_delete=models.CASCADE)
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order']

class ExamSession(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_IN_PROGRESS = 'in_progress'
    STATUS_SUBMITTED = 'submitted'
    STATUS_GRADED = 'graded'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_IN_PROGRESS, 'In progress'),
        (STATUS_SUBMITTED, 'Submitted'),
        (STATUS_GRADED, 'Graded'),
    ]

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE)
    student = models.ForeignKey(User, on_delete=models.CASCADE)
    token = models.CharField(max_length=128, unique=True, default=gen_token)
    started_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    score = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    answers_json = models.JSONField(default=dict, blank=True)  # {"<question_id>": {"selected_option_ids":[..], "text":".."}}
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    device_info = models.CharField(max_length=512, blank=True)

    def remaining_seconds(self):
        if not self.started_at:
            return self.exam.duration_minutes * 60
        elapsed = (timezone.now() - self.started_at).total_seconds()
        return max(0, self.exam.duration_minutes * 60 - int(elapsed))

    def __str__(self):
        return f"Session {self.token[:8]} for {self.student}"


class DebaterQuestion(models.Model):
    """Questions for The Debater game - True/False statements"""
    CATEGORY_GENERAL = 'General Knowledge'
    CATEGORY_SCIENCE = 'Science'
    CATEGORY_UNIBEN = 'Uniben History'
    CATEGORY_CHOICES = [
        (CATEGORY_GENERAL, 'General Knowledge'),
        (CATEGORY_SCIENCE, 'Science'),
        (CATEGORY_UNIBEN, 'Uniben History'),
    ]

    statement = models.TextField(help_text="The true/false statement")
    answer = models.BooleanField(help_text="True if statement is correct, False if incorrect")
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default=CATEGORY_GENERAL)
    difficulty = models.CharField(max_length=20, blank=True, help_text="Optional difficulty tag")
    is_active = models.BooleanField(default=True, help_text="Inactive questions won't appear in game")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', '-created_at']

    def __str__(self):
        return f"[{self.category}] {self.statement[:60]}..."


class PastQuestionsSession(models.Model):
    """Server-issued attempt; legacy ExamSession history remains untouched."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    student = models.ForeignKey(User, on_delete=models.PROTECT, related_name="past_questions_sessions")
    university = models.ForeignKey("core.University", null=True, blank=True, on_delete=models.PROTECT)
    config = models.JSONField()
    mode = models.CharField(max_length=20, choices=[("practice", "Practice"), ("competitive", "Competitive")])
    seed = models.CharField(max_length=64, editable=False)
    started_at = models.DateTimeField()
    deadline = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[("in_progress", "In progress"), ("submitted", "Submitted"), ("expired", "Expired")], default="in_progress")
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    result = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(deadline__isnull=True) | models.Q(deadline__gt=models.F("started_at")), name="past_questions_deadline_after_start"),
            models.CheckConstraint(condition=~models.Q(mode="competitive") | models.Q(deadline__isnull=False), name="competitive_session_requires_deadline"),
        ]


class Answer(models.Model):
    """One issued question and its saved response; snapshot is server-private."""
    session = models.ForeignKey(PastQuestionsSession, on_delete=models.PROTECT, related_name="answers")
    question = models.ForeignKey(Question, on_delete=models.PROTECT, related_name="past_questions_answers")
    position = models.PositiveIntegerField()
    snapshot = models.JSONField()
    text_response = models.TextField(blank=True)
    selected_option_ids = models.JSONField(default=list, blank=True)
    answered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(fields=["session", "question"], name="uniq_past_questions_session_question"),
            models.UniqueConstraint(fields=["session", "position"], name="uniq_past_questions_session_position"),
        ]


class MarkingTask(models.Model):
    """Reserved pending record only. No marking workflow is enabled (D-7)."""
    answer = models.ForeignKey(Answer, on_delete=models.PROTECT, related_name="marking_tasks")
    state = models.CharField(max_length=20, choices=[("pending", "Pending")], default="pending")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(state="pending"), name="theory_marking_pending_only")]

    def clean(self):
        super().clean()
        if self.answer_id:
            snapshot = Answer.objects.filter(pk=self.answer_id).values_list("snapshot", flat=True).first()
            if snapshot is not None and snapshot.get("qtype") != Question.QTYPE_TEXT:
                raise ValidationError({"answer": "Marking tasks require an issued theory answer."})

    def save(self, *args, **kwargs):
        self.full_clean()
        return super().save(*args, **kwargs)


# Models live separately to keep official tournament lifecycle independent of
# legacy/general timed sessions while using the same issued-answer records.
from .tournament_models import (Tournament, TournamentQuestion, TournamentEntry, TournamentAccommodation,
    TournamentAnomaly, TournamentIntegrityReview, TournamentResultVersion, TournamentAppeal,
    TournamentScoreCorrection, TournamentRewardMovement, TournamentRewardSettlement, TournamentRewardHold)

from .theory_models import TheoryRubric, TheorySubmission, TheoryGrade, TheoryVerification, TheoryAppeal, TheoryAppealResolution
