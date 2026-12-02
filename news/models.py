from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from cloudinary_storage.storage import MediaCloudinaryStorage  # ✅ import Cloudinary storage

class News(models.Model):
    title = models.CharField(max_length=255)
    content = models.TextField()
    image = models.ImageField(
        upload_to='news_images/',
        storage=MediaCloudinaryStorage(),  # ✅ Explicitly use Cloudinary
        null=True,
        blank=True,
        help_text="Optional image for the news."
    )

    # Visibility
    for_all = models.BooleanField(
        default=False,
        help_text="Check this if everyone should see this news (overrides faculty/department/level)."
    )
    faculty = models.ForeignKey("core.Faculty", on_delete=models.CASCADE, null=True, blank=True)
    department = models.ForeignKey("core.Department", on_delete=models.CASCADE, null=True, blank=True)
    level = models.ForeignKey("core.Level", on_delete=models.CASCADE, null=True, blank=True)

    # Optional author
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    university = models.ForeignKey("core.University", on_delete=models.PROTECT, null=True, blank=True)
    source = models.CharField(max_length=500, blank=True)
    verification_state = models.CharField(max_length=20, choices=[("unverified", "Unverified"), ("verified", "Verified"), ("rejected", "Rejected")], default="unverified")
    publish_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    feed_order = models.IntegerField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(null=True, blank=True)
    deep_link = models.CharField(max_length=255, blank=True)

    class Meta:
        permissions = [("verify_news", "Verify and publish news")]

    def clean(self):
        super().clean()
        if self.publish_at and self.expires_at and self.expires_at <= self.publish_at:
            raise ValidationError("Expiry must follow publication.")
        if self.faculty_id and self.university_id != self.faculty.university_id:
            raise ValidationError("Faculty must belong to the selected university.")
        if self.department_id and (self.department.faculty.university_id != self.university_id or self.faculty_id and self.department.faculty_id != self.faculty_id):
            raise ValidationError("Department audience is inconsistent.")
        if self.level_id and (self.level.department.faculty.university_id != self.university_id or self.department_id and self.level.department_id != self.department_id):
            raise ValidationError("Level audience is inconsistent.")
        if self.verification_state == "verified" and (not self.source.strip() or not self.publish_at or not self.expires_at or self.university_id is None and not self.for_all):
            raise ValidationError("Verified news requires source, explicit publication/expiry and a university or explicit global audience.")
        if self.duration_seconds == 0:
            raise ValidationError("Duration hint must be positive when supplied.")
        if self.deep_link and (not self.deep_link.startswith("/") or self.deep_link.startswith("//") or "\\" in self.deep_link):
            raise ValidationError("Use an application-relative deep link.")

    def __str__(self):
        return self.title


class FeedSnapshot(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    items = models.JSONField(default=list)
    built_at = models.DateTimeField(auto_now=True)


class FeedExposure(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    item_key = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "item_key"], name="unique_feed_exposure")]


class FeedInteraction(models.Model):
    exposure = models.ForeignKey(FeedExposure, on_delete=models.PROTECT)
    action = models.CharField(max_length=20, choices=[(name, name.title()) for name in ("seen", "opened", "paused", "skipped", "clicked")])
    created_at = models.DateTimeField(auto_now_add=True)


class Report(models.Model):
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    university = models.ForeignKey("core.University", on_delete=models.PROTECT, null=True)
    category = models.CharField(max_length=50)
    target_type = models.CharField(max_length=30)
    target_id = models.CharField(max_length=64)
    description = models.TextField()
    state = models.CharField(max_length=20, default="open")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("moderate_content", "Moderate reports with audited actions")]


from leaderboards.models import ArchiveRecord


class ModerationAction(ArchiveRecord):
    report = models.ForeignKey(Report, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    subject = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    action = models.CharField(max_length=30)
    reason = models.TextField()
    public_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class HiddenContent(models.Model):
    kind = models.CharField(max_length=20)
    object_id = models.PositiveBigIntegerField()
    action = models.ForeignKey(ModerationAction, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["kind", "object_id"], name="unique_hidden_content")]


class Appeal(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.ForeignKey(ModerationAction, on_delete=models.PROTECT)
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class AppealOutcome(ArchiveRecord):
    appeal = models.OneToOneField(Appeal, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    outcome = models.CharField(max_length=80)
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)


class QuarantineReview(ArchiveRecord):
    quarantine = models.OneToOneField("xp.XPQuarantine", on_delete=models.PROTECT, related_name="review")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    outcome = models.CharField(max_length=20, choices=[("clear", "Clear"), ("confirm", "Confirm")])
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("review_quarantine", "Review quarantined awards")]


class QuarantineReReview(ArchiveRecord):
    quarantine = models.ForeignKey("xp.XPQuarantine", on_delete=models.PROTECT, related_name="rereviews")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    outcome = models.CharField(max_length=20, choices=[("clear", "Clear"), ("confirm", "Confirm")])
    reason = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("rereview_quarantine", "Approve an audited re-review of an existing XP quarantine verdict")]
