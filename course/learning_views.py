import io
import re
from django.http import FileResponse, HttpResponse
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import NotFound, ValidationError
from accounts.permissions import IsNotSuspended
from cbt.past_questions_serializers import StrictSerializer
from common.flags import is_enabled
from common.idempotency import idempotent
from common.pagination import V1CursorPagination
from common.views import V1APIView
from .models import LearningCourse, Explanation, CourseProgress
from .learning import available_courses, latest_sections, section_for, save_progress, review_rights, publish_course, require_reviewer, current_sources
from .audio import audio_for


class LearningView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not is_enabled("courses_audio", request.user):
            raise NotFound()


class CoursesView(LearningView):
    def get(self, request):
        page = V1CursorPagination()
        rows = page.paginate_queryset(available_courses(request.user).order_by("-created_at", "-pk"), request, view=self)
        return page.get_paginated_response([{"id": row.pk, "title": row.title, "code": row.code, "description": row.description} for row in rows])


def section_data(user, section):
    row = CourseProgress.objects.filter(user=user, section=section).first()
    explanation = Explanation.objects.filter(section=section, state="approved").order_by("-reviewed_at", "-pk").first()
    modes = {}
    for mode in ("original", "explained"):
        try:
            asset = audio_for(user, section.pk, mode)
            modes[mode] = {"url": f"/api/v1/learning/sections/{section.pk}/audio/{mode}", "duration_seconds": asset.duration_seconds}
        except NotFound:
            modes[mode] = None
    citations = []
    if explanation:
        from .models import RetrievalChunk
        citations = [{"id": chunk.pk, "reference": chunk.source.reference, "version": chunk.source.version}
                     for chunk in RetrievalChunk.objects.filter(pk__in=explanation.citations, source__rights="approved").select_related("source")]
        if len(citations) != len(set(explanation.citations)):
            explanation = None
    return {"id": section.pk, "title": section.title, "position": section.position, "version": section.version,
            "checkpoint": {key: section.checkpoint[key] for key in ("question", "options")},
            "explanation": {"text": explanation.reviewed_text, "citations": citations} if explanation else None,
            "audio": modes, "progress": {"progress_id": row.pk if row else None, "position_seconds": row.position_seconds if row else 0,
                                          "completed_at": row.completed_at if row else None}}


class CourseView(LearningView):
    def get(self, request, pk):
        course = available_courses(request.user).filter(pk=pk).first()
        if course is None:
            raise NotFound("Course not found.")
        sources = set(current_sources().filter(course=course).values_list("pk", flat=True))
        sections = [section_data(request.user, row) for row in latest_sections(course) if row.source_id in sources]
        return Response({"id": course.pk, "title": course.title, "description": course.description, "sections": sections})


class ProgressInput(StrictSerializer):
    position_seconds = serializers.IntegerField(min_value=0, max_value=86400, required=False)
    answer = serializers.IntegerField(min_value=0, max_value=19, required=False)


class ProgressView(LearningView):
    @idempotent
    def patch(self, request, pk):
        data = ProgressInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = save_progress(request.user, pk, **data.validated_data)
        return Response({"progress_id": row.pk, "position_seconds": row.position_seconds, "completed_at": row.completed_at,
                         "ledger_entry_id": row.ledger_entry_id})


class AudioView(LearningView):
    def get(self, request, pk, mode):
        row = audio_for(request.user, pk, mode)
        data = bytes(row.audio)
        start, end, status = 0, len(data)-1, 200
        header = request.headers.get("Range")
        if header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
            if not match or not any(match.groups()):
                return HttpResponse(status=416, headers={"Content-Range": f"bytes */{len(data)}"})
            if match[1]:
                start = int(match[1])
                end = min(int(match[2]), end) if match[2] else end
            else:
                start = max(0, len(data)-int(match[2]))
            if start > end or start >= len(data):
                return HttpResponse(status=416, headers={"Content-Range": f"bytes */{len(data)}"})
            status = 206
        response = FileResponse(io.BytesIO(data[start:end+1]), content_type=row.content_type, status=status)
        response["Accept-Ranges"] = "bytes"
        response["Cache-Control"] = "private, no-store"
        if status == 206:
            response["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
        return response


class RightsInput(StrictSerializer):
    state = serializers.ChoiceField(choices=["approved", "revoked"])
    reason = serializers.CharField(max_length=4000)


class RightsView(LearningView):
    @idempotent
    def post(self, request, pk):
        data = RightsInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = review_rights(pk, request.user, **data.validated_data)
        return Response({"id": row.pk, "rights": row.rights})


class ReviewInput(StrictSerializer):
    decision = serializers.ChoiceField(choices=["approved", "rejected"])
    reason = serializers.CharField(max_length=4000)
    text = serializers.CharField(max_length=20000, required=False)
    citations = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=5, required=False)


class ExplanationReviewView(LearningView):
    @idempotent
    def post(self, request, pk):
        data = ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        from .rag import review_explanation
        row = review_explanation(pk, request.user, **data.validated_data)
        return Response({"id": row.pk, "state": row.state})


class PipelineInput(StrictSerializer):
    task = serializers.ChoiceField(choices=["index", "explanation", "original_audio", "explained_audio"])
    reason = serializers.CharField(max_length=4000)


class PipelineView(LearningView):
    @idempotent
    def post(self, request, pk):
        data = PipelineInput(data=request.data)
        data.is_valid(raise_exception=True)
        section = section_for(request.user, pk)
        require_reviewer(request.user, section.course)
        from common.jobs import enqueue
        from common.services import log_audit
        event = log_audit(actor=request.user, action="course.pipeline.request", target_type="CourseSection",
                          target_id=pk, reason=data.validated_data["reason"], after={"task": data.validated_data["task"]})
        job = enqueue("course_pipeline", f"course-pipeline:{event.pk}", {"section_id": pk, "actor_id": request.user.pk,
            "task": data.validated_data["task"], "request_key": f"course-pipeline:{event.pk}"})
        if job is None:
            raise ValidationError("Background job policy must be configured.")
        return Response({"job_id": job.pk, "state": job.state}, status=202)


class ExplanationQueueView(LearningView):
    def get(self, request):
        from news.services import university_id_for
        from rest_framework.exceptions import PermissionDenied
        if not request.user.is_staff or not request.user.has_perm("course.review_coursecontent"):
            raise PermissionDenied()
        rows = Explanation.objects.filter(state="pending", section__course__university_id=university_id_for(request.user)).order_by("-created_at", "-pk")
        page = V1CursorPagination()
        return page.get_paginated_response([{"id": row.pk, "section_id": row.section_id, "text": row.generated_text,
            "citations": row.citations, "retrieved": row.retrieved, "unsupported": row.unsupported}
            for row in page.paginate_queryset(rows, request, view=self)])


class PublishInput(StrictSerializer):
    reason = serializers.CharField(max_length=4000)


class PublishView(LearningView):
    @idempotent
    def post(self, request, pk):
        data = PublishInput(data=request.data)
        data.is_valid(raise_exception=True)
        course = publish_course(pk, request.user, data.validated_data["reason"])
        return Response({"id": course.pk, "state": course.state})


class CourseCostsView(LearningView):
    def get(self, request, pk):
        course = LearningCourse.objects.filter(pk=pk).first()
        if course is None:
            raise NotFound()
        require_reviewer(request.user, course)
        try:
            days = int(request.query_params.get("days", "7"))
            if not 1 <= days <= 366:
                raise ValueError
        except ValueError:
            raise ValidationError("Use days from 1 to 366.")
        from .costs import report
        return Response(report(course, days))


class RagInput(StrictSerializer):
    course_id = serializers.IntegerField(min_value=1)
    question = serializers.CharField(max_length=4000)
    consent = serializers.BooleanField()


class RagView(LearningView):
    def post(self, request):
        data = RagInput(data=request.data)
        data.is_valid(raise_exception=True)
        if not data.validated_data["consent"]:
            raise ValidationError("Provider processing consent is required.")
        from .rag import answer_query
        return Response(answer_query(request.user, data.validated_data["course_id"], data.validated_data["question"],
                        request.headers.get("Idempotency-Key", "")))
