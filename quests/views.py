from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsNotSuspended
from common.exceptions import ConflictError
from common.idempotency import idempotent
from common.services import log_audit
from common.views import V1APIView, V1ListAPIView
from common.pagination import V1CursorPagination
from events.models import EventRegistration
from events.services import available_events
from events.v1_serializers import EventScheduleSerializer
from xp.services import UnknownXPAction

from .models import Quest, QuestProgress
from .serializers import CompleteInputSerializer, ProgressSerializer, QuestSerializer, StrictInputSerializer
from .services import QuestError, accept_quest, activities_for, available_quests, complete_quest


def _own_available(request, quest_id):
    return get_object_or_404(available_quests(request.user), pk=quest_id)


class EventActivityPagination(V1CursorPagination):
    cursor_query_param = "events_cursor"
    page_size_query_param = "events_page_size"


class ForMeView(V1ListAPIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]
    serializer_class = QuestSerializer

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        events = available_events(request.user).prefetch_related(Prefetch(
            "registrations", queryset=EventRegistration.objects.filter(user=request.user), to_attr="mine",
        ))
        pagination = EventActivityPagination()
        page = pagination.paginate_queryset(events, request, view=self)
        response.data["events"] = pagination.get_paginated_response(EventScheduleSerializer(page, many=True).data).data
        return response

    def get_queryset(self):
        user = self.request.user
        return activities_for(user).prefetch_related(Prefetch(
            "progress", queryset=QuestProgress.objects.filter(user=user).select_related("ledger_entry"), to_attr="mine",
        ))


class AcceptQuestView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request, quest_id):
        quest = _own_available(request, quest_id)
        StrictInputSerializer(data=request.data).is_valid(raise_exception=True)
        try:
            progress = accept_quest(quest, request.user)
        except QuestError as exc:
            raise ValidationError({"quest": [str(exc)]})
        return Response(ProgressSerializer(progress).data)


class CompleteQuestView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def rejection(self, request, quest, error):
        log_audit(
            actor=request.user, action="quest.reject", target_type="Quest", target_id=quest.pk,
            reason="Completion rejected before any reward was issued.",
            after={"code": error.default_code},
        )
        # Return the v1 error response inside the idempotency transaction so
        # the rejected-attempt audit survives while the key is released.
        return self.get_exception_handler()(error, self.get_exception_handler_context())

    @idempotent
    def post(self, request, quest_id):
        quest = _own_available(request, quest_id)
        serializer = CompleteInputSerializer(data=request.data)
        if not serializer.is_valid():
            return self.rejection(request, quest, ValidationError(serializer.errors))
        try:
            progress = complete_quest(quest, request.user, **serializer.validated_data)
        except QuestError as exc:
            return self.rejection(request, quest, ValidationError({"source_id": [str(exc)]}))
        except UnknownXPAction:
            return self.rejection(request, quest, ConflictError("Quest XP awards are currently disabled."))
        return Response(ProgressSerializer(progress).data)
