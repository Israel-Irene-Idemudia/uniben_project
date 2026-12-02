from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from common.models import ImmutableRecordError


class LearningCourse(models.Model):
    title = models.CharField(max_length=200)
    code = models.CharField(max_length=30, blank=True)
    description = models.TextField()
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    faculty = models.ForeignKey("core.Faculty", on_delete=models.PROTECT)
    department = models.ForeignKey("core.Department", null=True, blank=True, on_delete=models.PROTECT)
    state = models.CharField(max_length=16, default="draft", choices=[(s, s) for s in ("draft", "published", "retired")])
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        if self.faculty_id and self.faculty.university_id != self.university_id:
            raise ValidationError("Faculty belongs to another university.")
        if self.department_id and self.department.faculty_id != self.faculty_id:
            raise ValidationError("Department belongs to another faculty.")

    def save(self, *args, **kwargs):
        self.full_clean()
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if old.state != "draft" and any(getattr(old, key) != getattr(self, key) for key in ("title", "code", "description", "university_id", "faculty_id", "department_id")):
                raise ImmutableRecordError("Published course identity and scope are frozen.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Retire published course history instead of deleting it.")


class SourceMaterial(models.Model):
    course = models.ForeignKey(LearningCourse, on_delete=models.PROTECT, related_name="sources")
    material = models.ForeignKey("materials.Material", null=True, blank=True, on_delete=models.PROTECT)
    reference = models.CharField(max_length=500)
    version = models.PositiveIntegerField(default=1)
    text = models.TextField()
    rights_basis = models.TextField()
    rights = models.CharField(max_length=16, default="pending", choices=[(s, s) for s in ("pending", "approved", "revoked")])
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT)
    content_hash = models.CharField(max_length=64, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["course", "reference", "version"], name="uniq_source_version")]

    def save(self, *args, **kwargs):
        import hashlib
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if any(getattr(self, key) != getattr(old, key) for key in ("course_id", "material_id", "reference", "version", "text", "rights_basis")):
                raise ImmutableRecordError("Source versions are immutable; create a new version.")
        self.content_hash = hashlib.sha256(self.text.encode()).hexdigest()
        self.full_clean()
        return super().save(*args, **kwargs)

    def clean(self):
        if self.version < 1 or not self.text.strip() or not self.rights_basis.strip():
            raise ValidationError("Source text, written rights basis and a positive version are required.")
        if self.material_id:
            faculty = self.material.department.faculty if self.material.department_id else self.material.faculty
            if faculty is None or faculty.university_id != self.course.university_id:
                raise ValidationError("Legacy source material must belong to this university.")

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Revoke source rights instead of deleting evidence.")


class CourseSection(models.Model):
    course = models.ForeignKey(LearningCourse, on_delete=models.PROTECT, related_name="sections")
    source = models.ForeignKey(SourceMaterial, on_delete=models.PROTECT)
    title = models.CharField(max_length=200)
    position = models.PositiveIntegerField()
    version = models.PositiveIntegerField(default=1)
    checkpoint = models.JSONField(help_text='{"question": "...", "options": ["...", "..."], "answer": 0}')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["course", "position", "version"], name="uniq_section_version")]

    def clean(self):
        if self.position < 1 or self.version < 1:
            raise ValidationError("Section position and version must be positive.")
        if self.source_id and self.source.course_id != self.course_id:
            raise ValidationError("Source belongs to another course.")
        value = self.checkpoint
        if (not isinstance(value, dict) or set(value) != {"question", "options", "answer"}
                or not isinstance(value["question"], str) or not value["question"].strip()
                or not isinstance(value["options"], list) or not 2 <= len(value["options"]) <= 20
                or any(not isinstance(item, str) or not item.strip() for item in value["options"])
                or type(value["answer"]) is not int or not 0 <= value["answer"] < len(value["options"])):
            raise ValidationError("Author a valid objective checkpoint with an explicit correct answer.")

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError("Sections are immutable versions; create a newer version.")
        self.full_clean()
        result = super().save(*args, **kwargs)
        source = SourceMaterial.objects.select_related("course", "reviewed_by").get(pk=self.source_id)
        if source.course.state == "published" and source.rights == "approved" and source.reviewed_by_id:
            from common.flags import is_enabled
            from common.jobs import enqueue
            actor = source.reviewed_by
            if is_enabled("courses_audio", actor):
                enqueue("course_pipeline", f"course-index:{self.pk}", {"section_id": self.pk, "actor_id": actor.pk,
                    "task": "index", "request_key": f"course-generate:{self.pk}"})
        return result

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Section history cannot be deleted.")


class RetrievalChunk(models.Model):
    source = models.ForeignKey(SourceMaterial, on_delete=models.PROTECT, related_name="chunks")
    position = models.PositiveIntegerField()
    text = models.TextField()
    embedding = models.JSONField()
    embedding_version = models.CharField(max_length=200)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "position", "embedding_version"], name="uniq_chunk_embedding")]


class Explanation(models.Model):
    section = models.ForeignKey(CourseSection, on_delete=models.PROTECT, related_name="explanations")
    generated_text = models.TextField()
    reviewed_text = models.TextField(blank=True)
    citations = models.JSONField()
    retrieved = models.JSONField()
    unsupported = models.BooleanField(default=True)
    state = models.CharField(max_length=16, default="pending", choices=[(s, s) for s in ("pending", "approved", "rejected")])
    usage = models.ForeignKey("aiassistant.AIUsage", on_delete=models.PROTECT, null=True)
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    reviewed_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        permissions = [("review_coursecontent", "Review course rights, explanations and publication")]
        constraints = [models.UniqueConstraint(fields=["section", "usage"], condition=models.Q(usage__isnull=False), name="uniq_explanation_usage")]


class AudioAsset(models.Model):
    section = models.ForeignKey(CourseSection, on_delete=models.PROTECT, related_name="audio_assets")
    mode = models.CharField(max_length=16, choices=[("original", "Original reading"), ("explained", "Reviewed explanation")])
    fingerprint = models.CharField(max_length=64)
    audio = models.BinaryField()
    content_type = models.CharField(max_length=60, default="audio/wav")
    duration_seconds = models.PositiveIntegerField()
    cost = models.DecimalField(max_digits=14, decimal_places=8, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["section", "mode", "fingerprint"], name="uniq_audio_version_cache")]


class CourseProgress(models.Model):
    section = models.ForeignKey(CourseSection, on_delete=models.PROTECT)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    position_seconds = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True)
    ledger_entry = models.ForeignKey("xp.XPLedgerEntry", on_delete=models.PROTECT, null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["section", "user"], name="uniq_section_student_progress")]

class Course(models.Model):
    # Core course information
    code = models.CharField(max_length=20, unique=True, db_index=True)
    title = models.CharField(max_length=255, null=True, blank=True)
    
    # Academic level and semester
    level = models.IntegerField(null=True, blank=True, help_text="Academic level (100, 200, 300, 400, 500)")
    semester = models.IntegerField(null=True, blank=True, help_text="Semester number (1, 2, 3)")
    
    # Faculty information
    faculty_code = models.CharField(max_length=10, null=True, blank=True, db_index=True)
    faculty_title = models.CharField(max_length=255, null=True, blank=True)
    
    # Department information
    department_code = models.CharField(max_length=10, null=True, blank=True, db_index=True)
    department_title = models.CharField(max_length=255, null=True, blank=True)
    
    # Certificate/Program information
    certificate_code = models.CharField(max_length=20, null=True, blank=True, db_index=True)
    certificate_title = models.CharField(max_length=255, null=True, blank=True)
    
    # Metadata
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['faculty_code', 'department_code', 'level', 'semester', 'code']
        indexes = [
            models.Index(fields=['faculty_code', 'department_code']),
            models.Index(fields=['level', 'semester']),
        ]

    def __str__(self):
        if self.title:
            return f"{self.code} - {self.title}"
        return self.code
    
    def get_full_info(self):
        """Returns a dictionary with complete course information"""
        return {
            'code': self.code,
            'title': self.title,
            'level': self.level,
            'semester': self.semester,
            'faculty': {
                'code': self.faculty_code,
                'title': self.faculty_title,
            },
            'department': {
                'code': self.department_code,
                'title': self.department_title,
            },
            'certificate': {
                'code': self.certificate_code,
                'title': self.certificate_title,
            }
        }
