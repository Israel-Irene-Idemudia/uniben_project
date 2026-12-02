from django.contrib import admin
from .models import News
from django import forms
from django.core.exceptions import ValidationError
from common.services import log_audit
from .services import verify_news
from common.forms import LagosSplitDateTimeField, LagosSplitDateTimeWidget


class NewsForm(forms.ModelForm):
    reason = forms.CharField(max_length=255)
    transition = forms.ChoiceField(required=False, choices=[("", "Save unverified draft"), ("verify", "Verify and publish in authored window")])

    class Meta:
        model = News
        fields = "__all__"
        field_classes = {name: LagosSplitDateTimeField for name in ("publish_at", "expires_at")}
        widgets = {name: LagosSplitDateTimeWidget for name in ("publish_at", "expires_at")}

    def _post_clean(self):
        self.instance.verification_state = "unverified"
        super()._post_clean()
        if not self.errors and self.cleaned_data.get("transition") == "verify":
            self.instance.verification_state = "verified"
            try:
                self.instance.clean()
            except ValidationError as exc:
                self.add_error(None, exc)
            finally:
                self.instance.verification_state = "unverified"

@admin.register(News)
class NewsAdmin(admin.ModelAdmin):
    form = NewsForm
    list_display = ("title", "for_all", "faculty", "department", "level", "created_at", "updated_at", "author")
    list_filter = ("for_all", "faculty", "department", "level")
    search_fields = ("title", "content")
    ordering = ("-created_at",)

    fieldsets = (
        (None, {
            "fields": ("title", "content", "image", "source", "reason", "transition", "verification_state", "publish_at", "expires_at", "feed_order", "duration_seconds", "deep_link")
        }),
        ("Visibility Options", {
            "fields": ("university", "for_all", "faculty", "department", "level"),
            "description": "Choose who should see this news. If 'For all' is checked, it overrides faculty, department, and level."
        }),
        ("Metadata", {
            "fields": ("created_at", "updated_at", "author"),
        }),
    )

    readonly_fields = ("created_at", "updated_at", "verification_state")

    def get_form(self, request, obj=None, **kwargs):
        base = super().get_form(request, obj, **kwargs)
        class AuthorForm(base):
            def clean(self):
                data = super().clean()
                if data.get("transition") and not request.user.has_perm("news.verify_news"):
                    raise ValidationError("News verification permission is required.")
                return data
        return AuthorForm

    # Auto-set author if empty
    def save_model(self, request, obj, form, change):
        obj.verification_state = "unverified"
        if not obj.author:
            obj.author = request.user
        try:
            super().save_model(request, obj, form, change)
            log_audit(actor=request.user, action="news.edit" if change else "news.create", target_type="News", target_id=obj.pk, reason=form.cleaned_data["reason"])
            if form.cleaned_data.get("transition") == "verify":
                verify_news(obj, actor=request.user, reason=form.cleaned_data["reason"])
        except Exception as e:
            from django.contrib import messages
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Failed to save news: {str(e)}", exc_info=True)
            messages.error(request, f"Failed to create news: {str(e)}")
            raise

    # Make visibility fields readonly if 'for_all' is checked
    def get_readonly_fields(self, request, obj=None):
        if obj and obj.for_all:
            return self.readonly_fields + ("faculty", "department", "level")
        return self.readonly_fields


from .models import Report, ModerationAction, HiddenContent, Appeal, AppealOutcome, FeedSnapshot, FeedExposure, FeedInteraction
from .models import QuarantineReview


@admin.register(Report, ModerationAction, HiddenContent, Appeal, AppealOutcome, FeedSnapshot, FeedExposure, FeedInteraction, QuarantineReview)
class Phase6RecordAdmin(admin.ModelAdmin):
    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
    def get_readonly_fields(self, request, obj=None): return [f.name for f in self.model._meta.fields]


from .models import QuarantineReReview


@admin.register(QuarantineReReview)
class QuarantineReReviewAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.user.is_superuser:
            return rows
        from django.db.models import Exists, OuterRef, Q
        from accounts.models import StudentDepartmentHistory
        from news.services import university_id_for
        university = university_id_for(request.user)
        if university is None:
            return rows.none()
        history = StudentDepartmentHistory.objects.filter(user_id=OuterRef("quarantine__entry__user_id"),
            faculty__university_id=university, effective_from__lte=OuterRef("quarantine__entry__created_at")).filter(
            Q(effective_to__isnull=True) | Q(effective_to__gt=OuterRef("quarantine__entry__created_at")))
        return rows.annotate(own_history=Exists(history)).filter(
            Q(quarantine__entry__tournamentrewardmovement__entry__tournament__university_id=university) |
            (~Q(quarantine__entry__source_feature="tournaments") & Q(own_history=True)))

    def has_add_permission(self, request): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
