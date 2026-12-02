from common.forms import LagosSplitDateTimeField, LagosSplitDateTimeWidget, LagosDateTimeField
import json
from django.utils.html import format_html
from django import forms
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import transaction

from common.services import log_audit
from .models import Quest, QuestProgress
from .serializers import QuestSerializer
from .services import QuestError, check_publishable, publish_quest, retire_quest


class QuestForm(forms.ModelForm):
    reason = forms.CharField(max_length=255)
    transition = forms.ChoiceField(required=False, choices=[("", "Save draft / no transition"), ("publish", "Publish"), ("retire", "Retire")])

    class Meta:
        model = Quest
        exclude = ["state", "retired_at"]
        field_classes = {name: LagosSplitDateTimeField for name in ('starts_at', 'ends_at')}
        widgets = {name: LagosSplitDateTimeWidget for name in ('starts_at', 'ends_at')}

    def _post_clean(self):
        super()._post_clean()
        if not self.errors and self.cleaned_data.get("transition") == "publish":
            try:
                check_publishable(self.instance)
            except QuestError as exc:
                self.add_error(None, str(exc))


@admin.register(Quest)
class QuestAdmin(admin.ModelAdmin):
    form = QuestForm
    list_display = ("title", "university", "kind", "target_type", "state", "reward_xp", "ends_at")
    list_filter = ("state", "university", "kind", "target_type")
    readonly_fields = ("state", "retired_at", "created_at", "preview")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.state != "draft":
            return [field.name for field in Quest._meta.fields] + ["preview"]
        return self.readonly_fields

    @admin.display(description="Student-facing preview")
    def preview(self, obj):
        if not obj or not obj.pk:
            return "Save the draft to preview its student-facing data."
        return format_html("<pre>{}</pre>", json.dumps(QuestSerializer(obj).data, indent=2, default=str))

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            if not change or obj.state == "draft":
                obj.save()
                log_audit(actor=request.user, action="quest.update" if change else "quest.create", target_type="Quest", target_id=obj.pk, reason=form.cleaned_data["reason"], after={"title": obj.title, "reward_xp": obj.reward_xp, "target_type": obj.target_type, "target_id": obj.target_id})
            if form.cleaned_data.get("transition") == "publish":
                publish_quest(obj, actor=request.user, reason=form.cleaned_data["reason"])
            elif form.cleaned_data.get("transition") == "retire":
                retire_quest(obj, actor=request.user, reason=form.cleaned_data["reason"])


@admin.register(QuestProgress)
class QuestProgressAdmin(admin.ModelAdmin):
    list_display = ("user", "quest", "state", "accepted_at", "claimed_at")
    readonly_fields = [field.name for field in QuestProgress._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
