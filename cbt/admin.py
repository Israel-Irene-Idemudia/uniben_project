import hashlib
import json
import uuid
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from common.services import log_audit
from .question_bank import BankImportError, import_questions_csv
from .models import Exam, Question, Option, ExamQuestion, ExamSession, DebaterQuestion

class OptionInline(admin.TabularInline):
    model = Option
    extra = 2

class QuestionEditForm(forms.ModelForm):
    reason = forms.CharField(max_length=255, help_text="Required audit reason.")

    class Meta:
        model = Question
        fields = "__all__"


class QuestionImportForm(forms.Form):
    csv_file = forms.FileField()
    reason = forms.CharField(max_length=255)
    import_key = forms.CharField(max_length=128, initial=lambda: uuid.uuid4().hex, widget=forms.HiddenInput)


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    form = QuestionEditForm
    change_list_template = "admin/past_questions/change_list.html"
    list_display = ("id", "text", "qtype", "topic", "difficulty", "rights_status", "marks", "created_at")
    list_filter = ("qtype", "difficulty", "rights_status")
    search_fields = ("text", "topic", "source_reference")
    readonly_fields = ("created_by", "created_at")
    inlines = [OptionInline]

    def get_readonly_fields(self, request, obj=None):
        fields = list(self.readonly_fields)
        if not request.user.has_perm("cbt.review_question_rights"):
            fields.append("rights_status")
        return fields

    def _audit_data(self, obj):
        data = {name: getattr(obj, name) for name in ["text", "qtype", "topic", "difficulty", "source_reference", "rights_status", "explanation", "marking_guide"]}
        data["marks"] = str(obj.marks)
        data["options"] = list(obj.options.order_by("order", "id").values("text", "is_correct", "order"))
        return {"sha256": hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(), "rights_status": obj.rights_status}

    def save_model(self, request, obj, form, change):
        request._question_before = self._audit_data(Question.objects.get(pk=obj.pk)) if change else None
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        obj = form.instance
        log_audit(actor=request.user, action="question_bank.update" if change else "question_bank.create", target_type="Question", target_id=obj.pk, reason=form.cleaned_data["reason"], before=getattr(request, "_question_before", None), after=self._audit_data(obj))

    def get_urls(self):
        return [path("import/", self.admin_site.admin_view(self.import_view), name="past_questions_import")] + super().get_urls()

    def import_view(self, request):
        if not self.has_add_permission(request) or not request.user.has_perm("cbt.add_option"):
            raise PermissionDenied
        form = QuestionImportForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            uploaded = form.cleaned_data["csv_file"]
            try:
                result = import_questions_csv(uploaded.read(2*1024*1024+1), actor=request.user, reason=form.cleaned_data["reason"], key=form.cleaned_data["import_key"])
            except BankImportError as exc:
                form.add_error("csv_file", str(exc))
            else:
                self.message_user(request, f"Imported {len(result.question_ids)} unlinked, unreviewed questions." + (" Replayed existing import." if result.replayed else ""), level=messages.SUCCESS)
                return HttpResponseRedirect(reverse("admin:cbt_question_changelist"))
        context = {**self.admin_site.each_context(request), "title": "Import Past Questions", "form": form, "opts": self.model._meta}
        return TemplateResponse(request, "admin/past_questions/import.html", context)


@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = ('id','title','duration_minutes','is_published','created_at')
    search_fields = ('title',)
    filter_horizontal = ()  # if you add ManyToMany members later

@admin.register(ExamQuestion)
class ExamQuestionAdmin(admin.ModelAdmin):
    list_display = ('exam','question','order')

@admin.register(ExamSession)
class ExamSessionAdmin(admin.ModelAdmin):
    list_display = ('token','exam','student','status','score','started_at','submitted_at')
    readonly_fields = ('answers_json',)


@admin.register(DebaterQuestion)
class DebaterQuestionAdmin(admin.ModelAdmin):
    list_display = ('id', 'statement_preview', 'answer', 'category', 'is_active', 'created_at')
    list_filter = ('category', 'is_active', 'answer')
    search_fields = ('statement',)
    list_editable = ('is_active',)
    
    def statement_preview(self, obj):
        return obj.statement[:60] + '...' if len(obj.statement) > 60 else obj.statement
    statement_preview.short_description = 'Statement'


from .models import PastQuestionsSession, Answer, MarkingTask


@admin.register(PastQuestionsSession, Answer, MarkingTask)
class PastQuestionsRecordAdmin(admin.ModelAdmin):
    """Inspect issued records with model view permission; never edit attempts."""
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields]


from .models import (Tournament, TournamentQuestion, TournamentEntry, TournamentAccommodation, TournamentAnomaly,
    TournamentIntegrityReview, TournamentResultVersion, TournamentAppeal, TournamentScoreCorrection,
    TournamentRewardMovement, TournamentRewardSettlement, TournamentRewardHold)


@admin.register(Tournament, TournamentQuestion, TournamentEntry, TournamentAccommodation, TournamentAnomaly,
                TournamentIntegrityReview, TournamentResultVersion, TournamentAppeal, TournamentScoreCorrection,
                TournamentRewardMovement, TournamentRewardSettlement, TournamentRewardHold)
class OfficialTournamentEvidenceAdmin(admin.ModelAdmin):
    exclude = ("snapshot",)

    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.user.is_superuser:
            return rows
        from news.services import university_id_for
        university_id = university_id_for(request.user)
        if not university_id:
            return rows.none()
        name = self.model._meta.model_name
        if name == "tournament":
            key = "university_id"
        elif name in {"tournamentquestion", "tournamententry", "tournamentaccommodation", "tournamentresultversion"}:
            key = "tournament__university_id"
        elif name == "tournamentrewardhold":
            key = "movement__entry__tournament__university_id"
        else:
            key = "entry__tournament__university_id"
        return rows.filter(**{key: university_id})

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


from .models import TheoryRubric, TheorySubmission, TheoryGrade, TheoryVerification, TheoryAppeal, TheoryAppealResolution


@admin.register(TheoryRubric, TheorySubmission, TheoryGrade, TheoryVerification, TheoryAppeal, TheoryAppealResolution)
class TheoryEvidenceAdmin(PastQuestionsRecordAdmin):
    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.user.is_superuser:
            return rows
        from news.services import university_id_for
        university_id = university_id_for(request.user)
        if not university_id:
            return rows.none()
        key = {"theoryrubric": "university_id", "theorysubmission": "rubric__university_id",
               "theorygrade": "submission__rubric__university_id", "theoryverification": "submission__rubric__university_id",
               "theoryappeal": "verification__submission__rubric__university_id",
               "theoryappealresolution": "appeal__verification__submission__rubric__university_id"}[self.model._meta.model_name]
        return rows.filter(**{key: university_id})
