from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import IsNotSuspended
from common.exceptions import ConflictError
from common.idempotency import idempotent
from common.views import V1APIView
from quests.serializers import StrictInputSerializer
from .services import EventError, EventFull, register_event, user_university
from .models import EventSchedule
from .v1_serializers import RegistrationSerializer


class RegisterEventView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request, event_id):
        event = get_object_or_404(EventSchedule, pk=event_id, university_id=user_university(request.user), state="published")
        StrictInputSerializer(data=request.data).is_valid(raise_exception=True)
        try:
            registration, created = register_event(event, request.user)
        except EventFull as exc:
            raise ConflictError(str(exc))
        except EventError as exc:
            raise ValidationError({"event": [str(exc)]})
        return Response(RegistrationSerializer(registration).data, status=201 if created else 200)
