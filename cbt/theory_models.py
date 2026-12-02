"""Append-only D-7 evidence; the existing MarkingTask remains the queue anchor."""
from django.conf import settings
from django.db import models
from leaderboards.models import ArchiveRecord


class TheoryRubric(ArchiveRecord):
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    question = models.ForeignKey("cbt.Question", on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    criteria = models.JSONField()
    max_marks = models.DecimalField(max_digits=10, decimal_places=2)
    question_snapshot = models.JSONField()
    ai_feedback_allowed = models.BooleanField(default=False)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["question", "university", "version"], name="uniq_theory_rubric_version")]
        permissions = [("approve_theory_rubric", "Approve versioned theory rubrics"),
                       ("mark_theory", "Assign and mark theory responses"),
                       ("verify_theory", "Verify human theory marks and appeals")]


class TheorySubmission(ArchiveRecord):
    task = models.OneToOneField("cbt.MarkingTask", on_delete=models.PROTECT, related_name="theory_submission")
    answer = models.OneToOneField("cbt.Answer", on_delete=models.PROTECT, related_name="theory_submission")
    rubric = models.ForeignKey(TheoryRubric, on_delete=models.PROTECT)
    response = models.TextField()
    response_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)


class TheoryGrade(ArchiveRecord):
    submission = models.ForeignKey(TheorySubmission, on_delete=models.PROTECT, related_name="grades")
    marker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    scores = models.JSONField()
    total = models.DecimalField(max_digits=10, decimal_places=2)
    feedback = models.TextField()
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)


class TheoryVerification(ArchiveRecord):
    submission = models.ForeignKey(TheorySubmission, on_delete=models.PROTECT, related_name="verifications")
    grade = models.OneToOneField(TheoryGrade, on_delete=models.PROTECT)
    version = models.PositiveIntegerField()
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["submission", "version"], name="uniq_theory_verified_version")]


class TheoryAppeal(ArchiveRecord):
    verification = models.OneToOneField(TheoryVerification, on_delete=models.PROTECT, related_name="appeal")
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class TheoryAppealResolution(ArchiveRecord):
    appeal = models.OneToOneField(TheoryAppeal, on_delete=models.PROTECT, related_name="resolution")
    outcome = models.CharField(max_length=16, choices=[("upheld", "Upheld"), ("rejected", "Rejected")])
    replacement = models.ForeignKey(TheoryVerification, null=True, blank=True, on_delete=models.PROTECT)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
