from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated, BasePermission
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from cbt.past_questions_serializers import StrictSerializer
from common.idempotency import idempotent
from common.views import V1APIView, V1ListAPIView
from common.pagination import V1CursorPagination
from .models import Report, Appeal
from .moderation import create_report, moderate, require_moderator, appeal, decide_appeal
from xp.models import XPQuarantine
from .quarantine_review import review_quarantine


class CanModerate(BasePermission):
    def has_permission(self, request, view):
        require_moderator(request.user)
        return True


class ReportInput(StrictSerializer):
    category = serializers.CharField(max_length=50)
    target_type = serializers.CharField(max_length=30)
    target_id = serializers.CharField(max_length=64)
    description = serializers.CharField(max_length=4000)


class ReportView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]
    @idempotent
    def post(self, request):
        data = ReportInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = create_report(request.user, data.validated_data)
        return Response({"id": row.pk, "state": row.state}, status=201)


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = ["id", "reporter_id", "university_id", "category", "target_type", "target_id", "description", "state", "created_at"]


class ReportQueueView(V1ListAPIView):
    permission_classes = [IsAuthenticated, CanModerate]
    serializer_class = ReportSerializer
    queryset = Report.objects.filter(state="open")


class ActionInput(StrictSerializer):
    action = serializers.ChoiceField(choices=["warn", "hide", "suspend_feature", "suspend_account", "dismiss"])
    reason = serializers.CharField(max_length=4000)
    public_message = serializers.CharField(max_length=2000, required=False, allow_blank=True)


class ModerationView(V1APIView):
    permission_classes = [IsAuthenticated, CanModerate]
    @idempotent
    def post(self, request, pk):
        data = ActionInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = moderate(pk, actor=request.user, **data.validated_data)
        return Response({"id": row.pk, "action": row.action}, status=201)


class AppealInput(StrictSerializer):
    action_id = serializers.IntegerField(min_value=1)
    message = serializers.CharField(max_length=4000)


class AppealView(V1APIView):
    # Account suspension must not remove the appeal/contact path.
    permission_classes = [IsAuthenticated]

    def get(self, request):
        pagination = V1CursorPagination()
        rows = pagination.paginate_queryset(Appeal.objects.filter(user=request.user).select_related("appealoutcome"), request, view=self)
        def result(row):
            try:
                outcome = row.appealoutcome.outcome
            except Appeal.appealoutcome.RelatedObjectDoesNotExist:
                outcome = None
            return {"id": row.pk, "action_id": row.action_id, "message": row.message, "created_at": row.created_at, "outcome": outcome}
        return pagination.get_paginated_response([result(row) for row in rows])
    @idempotent
    def post(self, request):
        data = AppealInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = appeal(request.user, **data.validated_data)
        return Response({"id": row.pk, "state": "pending"}, status=201)


class AppealDecisionInput(StrictSerializer):
    outcome = serializers.CharField(max_length=80)
    reason = serializers.CharField(max_length=4000)


class AppealDecisionView(V1APIView):
    permission_classes = [IsAuthenticated, CanModerate]
    @idempotent
    def post(self, request, pk):
        data = AppealDecisionInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = decide_appeal(pk, request.user, **data.validated_data)
        return Response({"id": row.pk, "outcome": row.outcome}, status=201)


class CanReview(BasePermission):
    def has_permission(self, request, view):
        require_moderator(request.user, "news.review_quarantine")
        return True


class QuarantineSerializer(serializers.ModelSerializer):
    class Meta:
        model = XPQuarantine
        fields = ["id", "entry_id", "source", "reason", "created_at", "state"]


class QuarantineQueueView(V1ListAPIView):
    permission_classes = [IsAuthenticated, CanReview]
    queryset = XPQuarantine.objects.filter(state="quarantined", review__isnull=True)
    serializer_class = QuarantineSerializer


class ReviewInput(StrictSerializer):
    outcome = serializers.ChoiceField(choices=["clear", "confirm"])
    reason = serializers.CharField(max_length=4000)


class QuarantineReviewView(V1APIView):
    permission_classes = [IsAuthenticated, CanReview]
    @idempotent
    def post(self, request, pk):
        data = ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = review_quarantine(pk, actor=request.user, **data.validated_data)
        return Response({"id": row.pk, "outcome": row.outcome}, status=201)


class CanReReview(BasePermission):
    def has_permission(self, request, view):
        require_moderator(request.user, "news.rereview_quarantine")
        return True


class QuarantineReReviewView(V1APIView):
    permission_classes = [IsAuthenticated, CanReReview]

    @idempotent
    def post(self, request, pk):
        from .quarantine_review import rereview_quarantine
        data = ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = rereview_quarantine(pk, actor=request.user, **data.validated_data)
        return Response({"id": row.pk, "outcome": row.outcome}, status=201)
