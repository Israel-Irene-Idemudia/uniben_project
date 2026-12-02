from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from accounts.verification_views import StrictInput
from common.flags import is_enabled
from common.idempotency import idempotent
from common.views import V1APIView
from .activity_collective import record_activity, review_activity, correct_archive
from .services import RuleSetError


class CollectiveReviewBase(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not is_enabled("collective_v1", request.user):
            raise NotFound("Collective activity review is unavailable.")
        if not request.user.has_perm("leaderboards.verify_collective_activity"):
            raise PermissionDenied("Collective evidence review permission required.")

    def execute(self, callback, **kwargs):
        try:
            return callback(**kwargs)
        except ObjectDoesNotExist:
            raise NotFound("Evidence not found.") from None
        except (RuleSetError, DjangoValidationError, ValueError):
            raise ValidationError({"evidence": ["Evidence, university scope, review or workflow state is invalid."]}) from None


class EvidenceInput(StrictInput):
    kind = serializers.ChoiceField(choices=["assessment", "contribution"])
    source_id = serializers.CharField(max_length=64)
    reason = serializers.CharField(max_length=500)


class ActivityVerifyView(CollectiveReviewBase):
    @idempotent
    def post(self, request):
        data = EvidenceInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = self.execute(record_activity, actor=request.user, require_review=True, **data.validated_data)
        return Response({"activity_id": row.pk, "status": "verified"})


class ReviewInput(StrictInput):
    verdict = serializers.ChoiceField(choices=["quarantined", "cleared", "confirmed"])
    reason = serializers.CharField(max_length=500)


class ActivityReviewView(CollectiveReviewBase):
    @idempotent
    def post(self, request, pk):
        data = ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = self.execute(review_activity, activity_id=pk, actor=request.user, **data.validated_data)
        return Response({"review_id": row.pk, "verdict": row.verdict})


class ReasonInput(StrictInput):
    reason = serializers.CharField(max_length=500)


class CollectiveArchiveCorrectionView(CollectiveReviewBase):
    @idempotent
    def post(self, request, pk):
        data = ReasonInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = self.execute(correct_archive, snapshot_id=pk, actor=request.user, **data.validated_data)
        return Response({"correction_id": row.pk if row else None, "version": row.version if row else 0})


class MembershipCorrectionInput(StrictInput):
    user_id = serializers.IntegerField(min_value=1)
    department_id = serializers.IntegerField(min_value=1)
    excluded = serializers.BooleanField()
    reason = serializers.CharField(max_length=500)


class CollectiveMembershipCorrectionView(CollectiveReviewBase):
    @idempotent
    def post(self, request, pk):
        from .activity_collective import correct_membership
        data = MembershipCorrectionInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = self.execute(correct_membership, binding_id=pk, actor=request.user, **data.validated_data)
        return Response({"correction_id": row.pk if row else None, "version": row.version if row else 0})
