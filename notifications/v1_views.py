from django.db import transaction
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from cbt.past_questions_serializers import StrictSerializer, EmptyInput
from common.exceptions import ConflictError
from common.idempotency import idempotent
from common.views import V1APIView, V1ListAPIView
from common.services import log_audit
from .models import InAppNotification, NotificationPreference, PushDevice
from .inbox import mark_read, preference_for


class InboxSerializer(serializers.ModelSerializer):
    class Meta:
        model = InAppNotification
        fields = ["id", "notification_type", "title", "message", "deep_link", "is_read", "read_at", "created_at"]


class InboxView(V1ListAPIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]
    serializer_class = InboxSerializer

    def get_queryset(self):
        return InAppNotification.objects.filter(user=self.request.user, archived_at=None)


class ReadView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request, pk):
        EmptyInput(data=request.data).is_valid(raise_exception=True)
        return Response(InboxSerializer(mark_read(request.user, pk)).data)


class PreferenceInput(StrictSerializer):
    quiet_start = serializers.TimeField(required=False, allow_null=True)
    quiet_end = serializers.TimeField(required=False, allow_null=True)
    daily_cap = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    disabled_categories = serializers.ListField(child=serializers.CharField(max_length=20), required=False, max_length=100)


class PreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationPreference
        fields = ["quiet_start", "quiet_end", "daily_cap", "disabled_categories"]


class PreferencesView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request):
        return Response(PreferenceSerializer(preference_for(request.user)).data)

    def patch(self, request):
        data = PreferenceInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            row = preference_for(request.user)
            row = NotificationPreference.objects.select_for_update().get(pk=row.pk)
            for key, value in data.validated_data.items():
                setattr(row, key, value)
            if (row.quiet_start is None) != (row.quiet_end is None) or row.quiet_start is not None and row.quiet_start == row.quiet_end:
                raise ValidationError("Quiet hours require two different times or both null.")
            row.save()
            log_audit(actor=request.user, action="notification.preferences", target_type="NotificationPreference", target_id=row.pk, reason="Owner updated preferences")
            return Response(PreferenceSerializer(row).data)


class DeviceInput(StrictSerializer):
    token = serializers.CharField(max_length=512)
    platform = serializers.ChoiceField(choices=["android", "ios", "web"])


class PushTokenView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request):
        data = DeviceInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            row, _ = PushDevice.objects.get_or_create(token=data.validated_data["token"], defaults={"user": request.user, "platform": data.validated_data["platform"]})
            if row.user_id != request.user.pk:
                raise ConflictError("Device registration requires an authorised ownership transfer.")
            return Response({"id": row.pk, "platform": row.platform}, status=201)
