"""Private descriptive performance over frozen submitted objective answers."""
from decimal import Decimal

from django.db.models import CharField, Q, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Coalesce, Concat
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import IsNotSuspended
from common.pagination import V1CursorPagination
from common.views import V1APIView
from .models import Answer
from .past_questions_scoring import is_correct
from .past_questions_serializers import StrictSerializer


class PerformanceQuery(StrictSerializer):
    mode = serializers.ChoiceField(choices=["practice", "competitive"], required=False)
    course_id = serializers.IntegerField(min_value=1, required=False)
    topic = serializers.CharField(max_length=200, allow_blank=True, trim_whitespace=False, required=False)
    cursor = serializers.CharField(required=False)
    page_size = serializers.IntegerField(min_value=1, max_value=100, required=False)


class TopicPagination(V1CursorPagination):
    ordering = ("cursor_topic",)


def submitted_answers(student, filters: dict):
    qs = Answer.objects.filter(session__student=student, session__status="submitted", snapshot__qtype__in=["mcq", "multi"]).filter(
        Q(session__mode="practice") | Q(session__mode="competitive", session__result__is_official=True)
    ).annotate(topic_text=Coalesce(KeyTextTransform("topic", "snapshot"), Value(""), output_field=CharField()))
    if "mode" in filters:
        qs = qs.filter(session__mode=filters["mode"])
    if "course_id" in filters:
        qs = qs.filter(session__config__course_id=filters["course_id"])
    if "topic" in filters:
        qs = qs.filter(topic_text=filters["topic"])
    return qs


def _empty_counts() -> dict:
    return {"correct_count": 0, "answered_count": 0, "question_count": 0, "score": Decimal("0"), "max_score": Decimal("0")}


def _add(counts: dict, answer: Answer) -> None:
    correct = is_correct(answer)
    counts["correct_count"] += int(correct)
    counts["answered_count"] += int(bool(answer.selected_option_ids))
    counts["question_count"] += 1
    counts["score"] += Decimal(answer.snapshot["marks"]) if correct else Decimal("0")
    counts["max_score"] += Decimal(answer.snapshot["marks"])


def _render(counts: dict) -> dict:
    return {**counts, "score": str(counts["score"]), "max_score": str(counts["max_score"])}


def performance_for_topics(queryset, topics: list[str]) -> list[dict]:
    totals = {topic: _empty_counts() for topic in topics}
    # Limit aggregation to the topic page, stream rows and retain only first/
    # latest observations plus one current session; do not load a whole bank.
    current_key, current, first, latest = None, None, {}, {}
    session_counts = {topic: 0 for topic in topics}

    def finish():
        if current is not None:
            topic = current_key[0]
            rendered = _render(current)
            first.setdefault(topic, rendered)
            latest[topic] = rendered
            session_counts[topic] += 1

    rows = queryset.filter(topic_text__in=topics).select_related("session").order_by("session__submitted_at", "session_id", "topic_text", "position")
    for answer in rows.iterator(chunk_size=1000):
        topic = answer.topic_text
        key = (topic, answer.session_id)
        if key != current_key:
            finish()
            current_key = key
            current = {**_empty_counts(), "session_id": str(answer.session_id), "mode": answer.session.mode, "submitted_at": answer.session.submitted_at}
        _add(totals[topic], answer)
        _add(current, answer)
    finish()
    return [{"topic": topic, **_render(totals[topic]), "session_count": session_counts[topic], "first": first.get(topic), "latest": latest.get(topic)} for topic in topics]


class PerformanceView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request):
        serializer = PerformanceQuery(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        answers = submitted_answers(request.user, serializer.validated_data)
        # Prefix avoids an empty cursor position for uncategorised topics.
        topics = answers.annotate(cursor_topic=Concat(Value("topic:"), "topic_text", output_field=CharField())).values("topic_text", "cursor_topic").order_by("cursor_topic").distinct()
        pagination = TopicPagination()
        page = pagination.paginate_queryset(topics, request, view=self)
        results = performance_for_topics(answers, [row["topic_text"] for row in page])
        return pagination.get_paginated_response(results)
