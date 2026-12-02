from django.db import transaction
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import APIException
from cbt.past_questions_serializers import StrictSerializer
from common.idempotency import idempotent
from common.pagination import V1CursorPagination
from accounts.social import blocked
from course.learning import section_for
from course.models import CourseProgress
from .models import RoomCourseShare
from .services import room_for, audit
from .views import RoomView


class ShareInput(StrictSerializer):
    section_id = serializers.IntegerField(min_value=1)


class RoomCoursesView(RoomView):
    def get(self, request, pk):
        room = room_for(request.user, pk)
        rows = RoomCourseShare.objects.filter(room=room).select_related("section").order_by("-created_at", "-pk")
        page = V1CursorPagination()
        results = []
        for share in page.paginate_queryset(rows, request, view=self):
            try:
                section = section_for(request.user, share.section_id)
            except APIException:
                continue
            eligible = []
            for member in room.members.filter(state="active", share_progress=True).select_related("user"):
                if blocked(request.user, member.user) or blocked(room.owner, member.user):
                    continue
                try:
                    section_for(member.user, section.pk)
                except APIException:
                    continue
                eligible.append(member.user_id)
            completed = CourseProgress.objects.filter(section=section, user_id__in=eligible, completed_at__isnull=False).count()
            own = CourseProgress.objects.filter(section=section, user=request.user).first()
            results.append({"id": share.pk, "section_id": section.pk, "title": section.title,
                "course_url": f"/api/v1/learning/courses/{section.course_id}",
                "my_progress": {"completed_at": own.completed_at if own else None, "position_seconds": own.position_seconds if own else 0},
                "aggregate": {"consenting_members": len(eligible), "completed_members": completed}})
        return page.get_paginated_response(results)

    @idempotent
    def post(self, request, pk):
        data = ShareInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            room = room_for(request.user, pk, owner=True, write=True, lock=True)
            section = section_for(request.user, data.validated_data["section_id"])
            share, _ = RoomCourseShare.objects.get_or_create(room=room, section=section)
            audit(request.user, room, "course.share", {"section_id": section.pk})
        return Response({"id": share.pk, "section_id": section.pk}, status=201)
