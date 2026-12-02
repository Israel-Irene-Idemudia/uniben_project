from rest_framework import serializers
from .models import EventSchedule, EventRegistration


class RegistrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = EventRegistration
        fields = ["id", "event_id", "registered_at", "attended_at"]
        read_only_fields = fields


class EventScheduleSerializer(serializers.ModelSerializer):
    title = serializers.CharField(source="event.title", read_only=True)
    description = serializers.CharField(source="event.description", read_only=True)
    location = serializers.CharField(source="event.location", read_only=True)
    registration = serializers.SerializerMethodField()

    class Meta:
        model = EventSchedule
        fields = ["id", "title", "description", "location", "university_id", "starts_at", "ends_at", "registration_starts_at", "registration_ends_at", "capacity", "state", "registration"]
        read_only_fields = fields

    def get_registration(self, obj):
        mine = getattr(obj, "mine", [])
        return RegistrationSerializer(mine[0]).data if mine else None
