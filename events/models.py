from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from common.models import ImmutableRecordError
from cloudinary_storage.storage import MediaCloudinaryStorage

class Event(models.Model):
    event_date = models.DateTimeField(null=False, blank=False)
    title = models.CharField(max_length=200)
    description = models.TextField()
    location = models.CharField(max_length=200)
    image = models.ImageField(
        upload_to='events/',
        storage=MediaCloudinaryStorage(),  # ✅ Explicitly use Cloudinary
        blank=True,
        null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class ParticipationQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableRecordError("Use event participation services.")

    def bulk_update(self, *args, **kwargs):
        raise ImmutableRecordError("Use event participation services.")

    def delete(self):
        raise ImmutableRecordError("Retire events; participation history is protected.")


class EventSchedule(models.Model):
    """Versioned participation data; legacy Event responses stay unchanged."""
    event = models.OneToOneField(Event, on_delete=models.PROTECT, related_name="schedule")
    objects = ParticipationQuerySet.as_manager()
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    registration_starts_at = models.DateTimeField(null=True, blank=True)
    registration_ends_at = models.DateTimeField(null=True, blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    capacity = models.PositiveIntegerField(null=True, blank=True)
    state = models.CharField(max_length=20, choices=[("draft", "Draft"), ("published", "Published"), ("retired", "Retired")], default="draft")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="event_schedule_valid_window"),
            models.CheckConstraint(condition=models.Q(capacity__isnull=True) | models.Q(capacity__gt=0), name="event_capacity_positive"),
        ]
        permissions = [("record_event_attendance", "Record verified event attendance")]

    def clean(self):
        super().clean()
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValidationError("The event must end after it starts.")
        if self.registration_starts_at and self.registration_ends_at:
            if self.registration_ends_at <= self.registration_starts_at:
                raise ValidationError("The registration window is reversed.")
            if self.ends_at and self.registration_ends_at > self.ends_at:
                raise ValidationError("Registration cannot remain open after the event ends.")

    def save(self, *args, **kwargs):
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if old.state != "draft":
                fields = set(kwargs.get("update_fields") or [])
                if not fields or fields - {"state"} or self.state not in {old.state, "retired"}:
                    raise ImmutableRecordError("Published schedules are frozen; retire instead.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Retire schedules instead of deleting them.")

    def __str__(self):
        return self.event.title


class EventRegistration(models.Model):
    objects = ParticipationQuerySet.as_manager()
    event = models.ForeignKey(EventSchedule, on_delete=models.PROTECT, related_name="registrations")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="event_registrations")
    registered_at = models.DateTimeField(auto_now_add=True)
    attended_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="verified_event_attendance")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "user"], name="uniq_event_registration"),
            models.CheckConstraint(condition=models.Q(attended_at__isnull=True, verified_by__isnull=True) | models.Q(attended_at__isnull=False, verified_by__isnull=False), name="attendance_has_verifier"),
        ]


    def save(self, *args, **kwargs):
        if self.pk:
            old = type(self).objects.get(pk=self.pk)
            if old.attended_at is not None or old.event_id != self.event_id or old.user_id != self.user_id:
                raise ImmutableRecordError("Registered identity and verified attendance are permanent.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError("Participation history cannot be deleted.")
