from rest_framework.response import Response

from common.views import V1APIView

from .models import Season
from .serializers import SeasonSerializer
from .services import current_season


def _data(season):
    return SeasonSerializer(season).data if season is not None else None


class CurrentSeasonView(V1APIView):
    """GET /api/v1/seasons/current

    The open week and the open term (either may be null). Read-only and
    authenticated (V1APIView). Not IsNotSuspended: knowing the season dates
    is not a competitive action.
    """

    def get(self, request):
        from news.services import university_id_for
        university_id = university_id_for(request.user)
        return Response(
            {
                "week": _data(current_season(Season.KIND_WEEK, university_id)),
                "term": _data(current_season(Season.KIND_TERM, university_id)),
            }
        )
