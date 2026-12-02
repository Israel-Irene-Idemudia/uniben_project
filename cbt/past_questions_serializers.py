"""Explicit student payloads; never serialize the private snapshot or seed."""
from rest_framework import serializers
from django.utils import timezone

from .models import PastQuestionsSession


class StrictSerializer(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({name: ["Unknown field."] for name in unknown})
        return super().to_internal_value(data)


class SessionConfiguration(StrictSerializer):
    mode = serializers.ChoiceField(choices=["practice", "competitive"])
    format = serializers.ChoiceField(choices=["objective", "theory", "mixed"])
    question_count = serializers.IntegerField(min_value=1, max_value=1000)
    topic = serializers.CharField(max_length=200, required=False)
    course_id = serializers.IntegerField(min_value=1, required=False)
    difficulty = serializers.CharField(max_length=30, required=False)
    time_limit_seconds = serializers.IntegerField(min_value=1, max_value=2147483647, required=False)

    def validate(self, data):
        if data["format"] != "objective":
            raise serializers.ValidationError({"format": ["Theory and mixed sessions are not enabled (D-7)."]})
        if data["mode"] == "competitive" and "time_limit_seconds" not in data:
            raise serializers.ValidationError({"time_limit_seconds": ["Competitive sessions require an explicit time limit."]})
        if not data.get("topic") and not data.get("course_id"):
            raise serializers.ValidationError("Choose a topic and/or course.")
        return data


class AnswerInput(StrictSerializer):
    selected_option_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=1000)


class EmptyInput(StrictSerializer):
    pass


class SessionSummarySerializer(serializers.ModelSerializer):
    status = serializers.SerializerMethodField()

    def get_status(self, obj):
        # History reads report the authoritative effective state without
        # writing every expired row in a paginated collection.
        if obj.mode == "competitive" and obj.status == "in_progress" and obj.deadline is not None and timezone.now() >= obj.deadline:
            return "expired"
        return obj.status

    class Meta:
        model = PastQuestionsSession
        fields = ["id", "config", "mode", "started_at", "deadline", "status", "submitted_at", "result"]


def session_payload(session: PastQuestionsSession) -> dict:
    data = dict(SessionSummarySerializer(session).data)
    data["questions"] = [
        {
            "id": answer.question_id,
            "position": answer.position,
            "text": answer.snapshot["text"],
            "qtype": answer.snapshot["qtype"],
            "marks": answer.snapshot["marks"],
            "topic": answer.snapshot["topic"],
            "difficulty": answer.snapshot["difficulty"],
            "options": [{"id": option["id"], "text": option["text"]} for option in answer.snapshot["options"]],
            "selected_option_ids": answer.selected_option_ids,
        }
        for answer in session.answers.all()
    ]
    return data
