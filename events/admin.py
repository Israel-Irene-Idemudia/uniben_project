from common.forms import LagosSplitDateTimeField, LagosSplitDateTimeWidget, LagosDateTimeField
from django.contrib import admin
from django.utils.html import format_html
from .models import Event

@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ('title', 'event_date', 'location', 'image_preview')

    def image_preview(self, obj):
        if obj.image:
            return format_html('<img src="{}" style="width: 80px; height: auto;" />', obj.image.url)
        return "No Image"
    image_preview.short_description = "Preview"
    
    def save_model(self, request, obj, form, change):
        try:
            super().save_model(request, obj, form, change)
        except Exception as e:
            from django.contrib import messages
            import logging
            logger = logging.getLogger(__name__)
            logger.error(f"Failed to save event: {str(e)}", exc_info=True)
            messages.error(request, f"Failed to create event: {str(e)}")
            raise



# Participation authoring is separate from the legacy Event contract.
import json
from django import forms
from django.db import transaction
from django.utils import timezone
from common.services import log_audit
from .models import EventSchedule, EventRegistration
from .services import (
    EventError, check_publishable, publish_event, retire_event,
    can_record_attendance, record_attendance,
)
from .v1_serializers import EventScheduleSerializer


class EventScheduleForm(forms.ModelForm):
    reason = forms.CharField(max_length=255)
    transition = forms.ChoiceField(required=False, choices=[("", "Save draft / no transition"), ("publish", "Publish"), ("retire", "Retire")])

    class Meta:
        model = EventSchedule
        exclude = ["state"]
        field_classes = {name: LagosSplitDateTimeField for name in ('starts_at', 'ends_at', 'registration_starts_at', 'registration_ends_at')}
        widgets = {name: LagosSplitDateTimeWidget for name in ('starts_at', 'ends_at', 'registration_starts_at', 'registration_ends_at')}

    def _post_clean(self):
        super()._post_clean()
        if not self.errors and self.cleaned_data.get("transition") == "publish":
            try:
                check_publishable(self.instance)
            except EventError as exc:
                self.add_error(None, str(exc))


@admin.register(EventSchedule)
class EventScheduleAdmin(admin.ModelAdmin):
    form = EventScheduleForm
    list_display = ("event", "university", "starts_at", "ends_at", "capacity", "state")
    list_filter = ("state", "university")
    readonly_fields = ("state", "created_at", "preview")

    def get_readonly_fields(self, request, obj=None):
        if obj and obj.state != "draft":
            return [field.name for field in EventSchedule._meta.fields] + ["preview"]
        return self.readonly_fields

    @admin.display(description="Student-facing preview")
    def preview(self, obj):
        if not obj or not obj.pk:
            return "Save the draft to preview."
        return format_html("<pre>{}</pre>", json.dumps(EventScheduleSerializer(obj).data, indent=2, default=str))

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        with transaction.atomic():
            if not change or obj.state == "draft":
                obj.save()
                log_audit(actor=request.user, action="event.update" if change else "event.create", target_type="EventSchedule", target_id=obj.pk, reason=form.cleaned_data["reason"], after={"event_id": obj.event_id, "capacity": obj.capacity, "starts_at": obj.starts_at.isoformat(), "ends_at": obj.ends_at.isoformat()})
            if form.cleaned_data.get("transition") == "publish":
                publish_event(obj, actor=request.user, reason=form.cleaned_data["reason"])
            elif form.cleaned_data.get("transition") == "retire":
                retire_event(obj, actor=request.user, reason=form.cleaned_data["reason"])


class AttendanceForm(forms.ModelForm):
    reason = forms.CharField(max_length=255)
    attendance_time = LagosDateTimeField(initial=timezone.now)

    class Meta:
        model = EventRegistration
        fields = []

    def clean(self):
        data = super().clean()
        instant = data.get("attendance_time")
        if instant is not None and self.instance.pk:
            event = self.instance.event
            if not event.starts_at <= instant < event.ends_at or instant > timezone.now():
                raise forms.ValidationError("Attendance must be a past/current instant inside the event window.")
        return data


@admin.register(EventRegistration)
class EventRegistrationAdmin(admin.ModelAdmin):
    form = AttendanceForm
    readonly_fields = [field.name for field in EventRegistration._meta.fields]
    list_display = ("event", "user", "registered_at", "attended_at", "verified_by")
    list_filter = ("event",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return can_record_attendance(request.user) and (obj is None or obj.attended_at is None)

    def has_view_permission(self, request, obj=None):
        return can_record_attendance(request.user) or super().has_view_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        record_attendance(obj, actor=request.user, reason=form.cleaned_data["reason"], attended_at=form.cleaned_data["attendance_time"])
