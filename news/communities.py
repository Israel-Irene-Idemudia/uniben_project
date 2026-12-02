from django.db.models import Q, Prefetch
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from common.pagination import V1CursorPagination
from common.views import V1APIView
from quests.models import QuestProgress
from quests.serializers import QuestSerializer
from quests.services import available_quests
from .services import profile_for, eligible_news
from .v1_views import PublishedNewsSerializer


def memberships(user):
    profile = profile_for(user)
    if profile is None:
        return {}
    department = profile.department
    faculty = department.faculty if department else profile.faculty
    if faculty is None or not faculty.is_active or faculty.university_id is None or not faculty.university.is_active:
        return {}
    result = {"faculty": faculty}
    if department and department.is_active:
        result["department"] = department
    return result


class CommunityView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request):
        return Response({"results": [{"scope": scope, "id": row.pk, "name": row.name, "activity_url": f"/api/v1/communities/{scope}/{row.pk}"} for scope, row in memberships(request.user).items()], "next_cursor": None})


class NoticePagination(V1CursorPagination):
    cursor_query_param = "news_cursor"
    page_size_query_param = "news_page_size"


class QuestPagination(V1CursorPagination):
    cursor_query_param = "quests_cursor"
    page_size_query_param = "quests_page_size"


class CommunityActivityView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request, scope, pk):
        own = memberships(request.user).get(scope)
        if own is None or own.pk != pk:
            raise NotFound("Community not found.")
        notices = eligible_news(request.user)
        quests = available_quests(request.user)
        if scope == "department":
            notices = notices.filter(Q(for_all=True) | Q(department_id=pk))
            quests = quests.filter(Q(department_id=pk) | Q(department=None, faculty_id=own.faculty_id))
        else:
            notices = notices.filter(Q(for_all=True) | Q(faculty_id=pk) | Q(department__faculty_id=pk))
            quests = quests.filter(Q(faculty_id=pk) | Q(department__faculty_id=pk))
        quests = quests.prefetch_related(Prefetch("progress", queryset=QuestProgress.objects.filter(user=request.user).select_related("ledger_entry"), to_attr="mine"))
        np, qp = NoticePagination(), QuestPagination()
        news_rows = np.paginate_queryset(notices, request, view=self)
        quest_rows = qp.paginate_queryset(quests, request, view=self)
        return Response({"scope": scope, "id": pk, "name": own.name, "notices": np.get_paginated_response(PublishedNewsSerializer(news_rows, many=True).data).data, "quests": qp.get_paginated_response(QuestSerializer(quest_rows).data).data, "personal_standings_url": f"/api/v1/leaderboards/{scope}/lifetime", "collective_standings_url": f"/api/v1/collective-leaderboards/{scope}/season"})
