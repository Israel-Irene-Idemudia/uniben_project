from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsNotSuspended
from common.idempotency import idempotent
from common.views import V1APIView, V1ListAPIView
from common.throttling import V1CompetitiveThrottle
from .models import PastQuestionsSession
from .past_questions_serializers import SessionSummarySerializer, session_payload
from .past_questions_services import SessionExpired, owned_session, read_session, save_answer, start_session
from .past_questions_practice import check_answer, review_practice, submit_practice
from .past_questions_competitive import submit_competitive


class SessionThrottleMixin:
    def get_throttles(self):
        user = self.request.user
        data = self.request.data if self.request.method == "POST" else {}
        competitive = isinstance(data, dict) and data.get("mode") == "competitive"
        session_id = self.kwargs.get("session_id")
        if user.is_authenticated and session_id is not None:
            competitive = PastQuestionsSession.objects.filter(pk=session_id, student=user, mode="competitive").exists()
        return [V1CompetitiveThrottle()] if competitive else super().get_throttles()


class SessionListView(SessionThrottleMixin, V1ListAPIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]
    serializer_class = SessionSummarySerializer

    def get_queryset(self):
        return PastQuestionsSession.objects.filter(student=self.request.user)

    @idempotent
    def post(self, request):
        session = start_session(student=request.user, config=request.data)
        return Response(session_payload(session), status=201)


class SessionDetailView(SessionThrottleMixin, V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request, session_id):
        session = read_session(student=request.user, session_id=session_id)
        return Response(session_payload(session))


class SessionAnswerView(SessionThrottleMixin, V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def put(self, request, session_id, question_id):
        try:
            answer = save_answer(student=request.user, session_id=session_id, question_id=question_id, data=request.data)
        except SessionExpired as exc:
            return self.handle_exception(exc)
        return Response({"question_id": answer.question_id, "selected_option_ids": answer.selected_option_ids, "answered_at": answer.answered_at})


class PracticeCheckView(SessionThrottleMixin, V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request, session_id, question_id):
        return Response(check_answer(student=request.user, session_id=session_id, question_id=question_id, data=request.data))


class SessionSubmitView(SessionThrottleMixin, V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request, session_id):
        session = owned_session(student=request.user, session_id=session_id)
        if session.mode == "competitive":
            session = submit_competitive(student=request.user, session_id=session_id, data=request.data)
            if session.status == "expired":
                return self.handle_exception(SessionExpired())
        else:
            session = submit_practice(student=request.user, session_id=session_id, data=request.data)
        return Response(SessionSummarySerializer(session).data)


class PracticeReviewView(SessionThrottleMixin, V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request, session_id):
        return Response(review_practice(student=request.user, session_id=session_id))


class TopicView(V1APIView):
    """Published objective topic labels; session creation validates availability."""
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request):
        from rest_framework import serializers
        from django.db.models.functions import Trim
        from common.pagination import V1CursorPagination
        from .past_questions_services import published_question_pool

        class TopicPagination(V1CursorPagination):
            ordering = "topic"

        course_id = request.query_params.get("course_id")
        if course_id is not None:
            try:
                course_id = serializers.IntegerField(min_value=1).run_validation(course_id)
            except serializers.ValidationError as exc:
                raise serializers.ValidationError({"course_id": exc.detail})
        topics = (published_question_pool(student=request.user, course_id=course_id)
                  .annotate(nonblank_topic=Trim("topic")).exclude(nonblank_topic="")
                  .order_by("topic").values("topic").distinct())
        paginator = TopicPagination()
        page = paginator.paginate_queryset(topics, request, view=self)
        return paginator.get_paginated_response(page)
