from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from cbt.past_questions_serializers import StrictSerializer, SessionConfiguration, session_payload
from common.idempotency import idempotent
from common.pagination import V1CursorPagination
from common.views import V1APIView
from .models import Classroom, ClassroomMember, Assignment, Submission, RoomPractice
from .services import require_rooms, room_for, create_room, join, manage, submit, start_practice, audit


class RoomInput(StrictSerializer):
    name = serializers.CharField(max_length=120)
    objective = serializers.CharField(max_length=1000)
    privacy = serializers.ChoiceField(choices=["code", "invite"])


class JoinInput(StrictSerializer):
    code = serializers.CharField(max_length=100, allow_blank=True, required=False, default="")


class ManageInput(StrictSerializer):
    action = serializers.ChoiceField(choices=["rotate", "close", "invite", "remove", "ban"])
    target_id = serializers.IntegerField(min_value=1, required=False)


class AssignmentInput(StrictSerializer):
    title = serializers.CharField(max_length=160)
    instructions = serializers.CharField(max_length=12000)
    due_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_due_at(self, value):
        if value and value <= timezone.now():
            raise serializers.ValidationError("Use a future deadline.")
        return value


class SubmissionInput(StrictSerializer):
    text = serializers.CharField(max_length=20000)


class ReviewInput(StrictSerializer):
    state = serializers.ChoiceField(choices=["complete", "revision"])


class ConsentInput(StrictSerializer):
    share_progress = serializers.BooleanField()


class PracticeInput(StrictSerializer):
    title = serializers.CharField(max_length=160)
    config = SessionConfiguration()


def room_data(room):
    return {"id": room.pk, "name": room.name, "objective": room.objective, "privacy": room.privacy,
            "state": room.state, "owner_id": room.owner_id}


class RoomView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_rooms(request.user)


class RoomListView(RoomView):
    def get(self, request):
        from news.services import university_id_for
        from news.models import HiddenContent
        from accounts.models import Block
        from django.db.models import Q
        rows = Classroom.objects.filter(university_id=university_id_for(request.user),
            members__user=request.user, members__state__in=["active", "invited"], owner__is_active=True).exclude(
            owner__account_status__state__in=["suspended", "deleted"]).exclude(
            pk__in=HiddenContent.objects.filter(kind="room").values("object_id"))
        rows = rows.exclude(owner_id__in=Block.objects.filter(user=request.user).values("blocked_id")).exclude(
            owner_id__in=Block.objects.filter(blocked=request.user).values("user_id"))
        rows = rows.annotate(membership_state=F("members__state"))
        page = V1CursorPagination()
        return page.get_paginated_response([{**room_data(row), "membership_state": row.membership_state}
            for row in page.paginate_queryset(rows.order_by("-created_at", "-pk"), request, view=self)])

    @idempotent
    def post(self, request):
        data = RoomInput(data=request.data)
        data.is_valid(raise_exception=True)
        room, code = create_room(request.user, data.validated_data)
        return Response({**room_data(room), "join_code": code}, status=201)


class RoomDetailView(RoomView):
    def get(self, request, pk):
        room = room_for(request.user, pk)
        return Response({**room_data(room), "completion_rule": "owner_review",
                         "assignment_count": room.assignments.count(), "practice_count": room.practices.count()})


class RoomJoinView(RoomView):
    @idempotent
    def post(self, request, pk):
        data = JoinInput(data=request.data)
        data.is_valid(raise_exception=True)
        join(request.user, pk, data.validated_data["code"])
        return Response({"status": "joined"})


class RoomManageView(RoomView):
    @idempotent
    def post(self, request, pk):
        data = ManageInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(manage(request.user, pk, **data.validated_data))


class RoomConsentView(RoomView):
    @idempotent
    def patch(self, request, pk):
        data = ConsentInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            room = room_for(request.user, pk, write=True, lock=True)
            ClassroomMember.objects.filter(room=room, user=request.user).update(**data.validated_data)
            audit(request.user, room, "consent", data.validated_data)
        return Response(data.validated_data)


class AssignmentsView(RoomView):
    def get(self, request, pk):
        room = room_for(request.user, pk)
        page = V1CursorPagination()
        rows = page.paginate_queryset(Assignment.objects.filter(room=room).order_by("-created_at", "-pk"), request, view=self)
        return page.get_paginated_response([{"id": row.pk, "title": row.title, "instructions": row.instructions,
                                             "due_at": row.due_at, "completion_rule": "owner_review"} for row in rows])

    @idempotent
    def post(self, request, pk):
        data = AssignmentInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            room = room_for(request.user, pk, owner=True, write=True, lock=True)
            row = Assignment.objects.create(room=room, **data.validated_data)
            audit(request.user, room, "assignment.create", {"assignment": row.pk})
            from .notifications import notify_members
            notify_members(room, request.user, f"assignment:{row.pk}", "New classroom assignment")
        return Response({"id": row.pk, "completion_rule": "owner_review"}, status=201)


class SubmissionView(RoomView):
    def get(self, request, pk, assignment_id):
        room = room_for(request.user, pk)
        if not Assignment.objects.filter(pk=assignment_id, room=room).exists():
            raise NotFound("Assignment not found.")
        rows = Submission.objects.filter(assignment_id=assignment_id)
        if room.owner_id != request.user.pk:
            rows = rows.filter(user=request.user)
        page = V1CursorPagination()
        return page.get_paginated_response([{"id": row.pk, "user_id": row.user_id, "text": row.text, "state": row.state}
            for row in page.paginate_queryset(rows.order_by("-created_at", "-pk"), request, view=self)])

    @idempotent
    def post(self, request, pk, assignment_id):
        data = SubmissionInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = submit(request.user, pk, assignment_id, data.validated_data["text"])
        return Response({"id": row.pk, "state": row.state}, status=201)


class SubmissionReviewView(RoomView):
    @idempotent
    def post(self, request, pk, submission_id):
        data = ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            room = room_for(request.user, pk, owner=True, write=True, lock=True)
            row = Submission.objects.select_for_update().filter(pk=submission_id, assignment__room=room).first()
            if row is None:
                raise NotFound("Submission not found.")
            if row.state != "submitted":
                raise ValidationError("Only pending submissions can be reviewed.")
            row.state, row.reviewer, row.reviewed_at = data.validated_data["state"], request.user, timezone.now()
            row.save(update_fields=["state", "reviewer", "reviewed_at"])
            audit(request.user, room, "submission.review", {"submission": row.pk, "state": row.state})
        return Response({"id": row.pk, "state": row.state})


class PracticesView(RoomView):
    def get(self, request, pk):
        room = room_for(request.user, pk)
        page = V1CursorPagination()
        return page.get_paginated_response([{"id": row.pk, "title": row.title, "config": row.config} for row in
            page.paginate_queryset(room.practices.order_by("-created_at", "-pk"), request, view=self)])

    @idempotent
    def post(self, request, pk):
        data = PracticeInput(data=request.data)
        data.is_valid(raise_exception=True)
        from core.models import Course
        from news.services import university_id_for
        if not Course.objects.filter(pk=data.validated_data["config"].get("course_id"),
                level__department__faculty__university_id=university_id_for(request.user)).exists():
            raise NotFound("Course bank not found.")
        with transaction.atomic():
            room = room_for(request.user, pk, owner=True, write=True, lock=True)
            row = RoomPractice.objects.create(room=room, **data.validated_data)
            audit(request.user, room, "practice.create", {"practice": row.pk})
        return Response({"id": row.pk}, status=201)


class PracticeStartView(RoomView):
    @idempotent
    def post(self, request, pk, practice_id):
        empty = StrictSerializer(data=request.data)
        empty.is_valid(raise_exception=True)
        return Response(session_payload(start_practice(request.user, pk, practice_id)), status=201)
