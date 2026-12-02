from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import NotFound
from accounts.permissions import IsNotSuspended
from common.flags import is_enabled
from common.views import V1APIView
from .badges import catalogue


class MyBadgesView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request):
        if not is_enabled("badges", request.user):
            raise NotFound()
        return Response({"results": catalogue(request.user), "next_cursor": None})
