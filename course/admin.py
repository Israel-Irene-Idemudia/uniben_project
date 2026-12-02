from django.contrib import admin
from .models import Course

admin.site.register(Course)

from xp.admin_base import AuditedConfigAdmin, ReasonModelForm
from .models import LearningCourse, SourceMaterial, CourseSection
from .learning import require_reviewer
from news.services import university_id_for


class LearningCourseForm(ReasonModelForm):
    class Meta:
        model = LearningCourse
        fields = ("title", "code", "description", "university", "faculty", "department", "reason")


class SourceForm(ReasonModelForm):
    class Meta:
        model = SourceMaterial
        fields = ("course", "material", "reference", "version", "text", "rights_basis", "reason")


class SectionForm(ReasonModelForm):
    class Meta:
        model = CourseSection
        fields = ("course", "source", "title", "position", "version", "checkpoint", "reason")


class ScopedAuthorAdmin(AuditedConfigAdmin):
    def get_queryset(self, request):
        path = "university_id" if self.model is LearningCourse else "course__university_id"
        return super().get_queryset(request).filter(**{path: university_id_for(request.user)})

    def save_model(self, request, obj, form, change):
        from rest_framework.exceptions import APIException
        from django.core.exceptions import PermissionDenied
        try:
            require_reviewer(request.user, obj if isinstance(obj, LearningCourse) else obj.course)
        except APIException:
            raise PermissionDenied("Scoped course authoring permission is required.") from None
        obj.full_clean()
        super().save_model(request, obj, form, change)


@admin.register(LearningCourse)
class LearningCourseAdmin(ScopedAuthorAdmin):
    form = LearningCourseForm
    audit_prefix = "course.definition"
    audit_fields = ("title", "code", "university_id", "faculty_id", "department_id")
    readonly_fields = ("state",)
    list_display = ("title", "university", "state")


@admin.register(SourceMaterial)
class SourceAdmin(ScopedAuthorAdmin):
    form = SourceForm
    audit_prefix = "course.source"
    audit_fields = ("course_id", "reference", "version", "content_hash", "rights_basis")
    readonly_fields = ("rights", "reviewed_by", "content_hash")

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)


@admin.register(CourseSection)
class SectionAdmin(ScopedAuthorAdmin):
    form = SectionForm
    audit_prefix = "course.section"
    audit_fields = ("course_id", "source_id", "title", "position", "version", "checkpoint")

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)
