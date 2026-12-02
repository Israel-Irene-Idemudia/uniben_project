from collections.abc import Mapping
from rest_framework import serializers
from django.utils import timezone

from .models import Quest, QuestProgress


class StrictInputSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            return super().to_internal_value(data)
        unknown = set(data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError({name: ["This field is not accepted."] for name in sorted(unknown)})
        return super().to_internal_value(data)


class CompleteInputSerializer(StrictInputSerializer):
    source_id = serializers.IntegerField(min_value=1, required=False)
    source_token = serializers.CharField(max_length=128, required=False, trim_whitespace=False)
    past_questions_session_id = serializers.UUIDField(required=False)

    def validate(self, attrs):
        if sum(name in attrs for name in ("source_id", "source_token", "past_questions_session_id")) != 1:
            raise serializers.ValidationError("Provide exactly one source_id, source_token or past_questions_session_id.")
        return attrs


class ProgressSerializer(serializers.ModelSerializer):
    awarded_xp = serializers.IntegerField(source="ledger_entry.amount", read_only=True, allow_null=True)

    class Meta:
        model = QuestProgress
        fields = ["state", "accepted_at", "completed_at", "claimed_at", "awarded_xp"]
        read_only_fields = fields


class QuestSerializer(serializers.ModelSerializer):
    progress = serializers.SerializerMethodField()

    class Meta:
        model = Quest
        fields = ["id", "title", "description", "kind", "university_id", "target_type", "target_id", "completion_rule", "reward_xp", "starts_at", "ends_at", "faculty_id", "department_id", "min_academic_level", "max_academic_level", "state", "progress"]
        read_only_fields = fields

    def get_progress(self, obj):
        progress = obj.mine[0] if getattr(obj, "mine", []) else None
        if progress is None:
            return {"state": "available", "accepted_at": None, "completed_at": None, "claimed_at": None, "awarded_xp": None}
        data = ProgressSerializer(progress).data
        if progress.state not in {"claimed", "completed"} and obj.ends_at <= timezone.now():
            data["state"] = "expired"
        return data
