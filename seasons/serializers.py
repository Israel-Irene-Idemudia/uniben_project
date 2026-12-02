from rest_framework import serializers

from .models import Season


class SeasonSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        if instance.university_id is None:
            data.pop("university_id", None)
            data.pop("calendar_timezone", None)
        return data

    class Meta:
        model = Season
        fields = ["id", "name", "kind", "state", "starts_at", "ends_at", "university_id", "calendar_timezone"]
        read_only_fields = fields
