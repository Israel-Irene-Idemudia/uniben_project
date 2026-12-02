from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from accounts.student_verification import request_email_verification, confirm_email_verification, review_affiliation, verification_status
from common.flags import is_enabled
from common.idempotency import idempotent
from common.throttling import V1AuthThrottle
from common.views import V1APIView


class StrictInput(serializers.Serializer):
    def to_internal_value(self, data):
        if isinstance(data, dict) and set(data)-set(self.fields):
            raise serializers.ValidationError({"non_field_errors": ["Unknown input field."]})
        return super().to_internal_value(data)


class TokenInput(StrictInput):
    token = serializers.CharField(min_length=20, max_length=128, trim_whitespace=False)


class ReviewInput(StrictInput):
    university_id = serializers.IntegerField(min_value=1)
    action = serializers.ChoiceField(choices=["approve", "revoke", "hold", "release"])
    reason = serializers.CharField(max_length=500)
    method = serializers.ChoiceField(choices=["validated_student_id", "manual"], required=False)
    identity_reference = serializers.CharField(max_length=200, required=False)


class VerificationBase(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]
    throttle_classes = [V1AuthThrottle]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not is_enabled("student_verification", request.user):
            raise NotFound("Student verification is unavailable.")


class VerificationStatusView(VerificationBase):
    def get(self, request):
        response = Response(verification_status(request.user))
        response["Cache-Control"] = "no-store"
        return response


class VerificationEmailView(VerificationBase):
    @idempotent
    def post(self, request):
        data = StrictInput(data=request.data)
        data.is_valid(raise_exception=True)
        request_email_verification(request.user)
        return Response({"status": "sent"}, status=202)


class VerificationConfirmView(VerificationBase):
    @idempotent
    def post(self, request):
        data = TokenInput(data=request.data)
        data.is_valid(raise_exception=True)
        confirm_email_verification(request.user, data.validated_data["token"])
        return Response(verification_status(request.user))


class VerificationReviewView(VerificationBase):
    @idempotent
    def post(self, request, pk):
        from accounts.student_verification import _reviewer
        data = ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        _reviewer(request.user, data.validated_data["university_id"])
        user = get_object_or_404(get_user_model(), pk=pk)
        review_affiliation(user=user, actor=request.user, **data.validated_data)
        return Response(verification_status(user))


class StudentRewardClaimView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request):
        from xp.services import claim_student_rewards
        if not is_enabled("student_return_rewards_v1", request.user):
            raise NotFound("Student rewards are unavailable.")
        data = StrictInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(claim_student_rewards(request.user))
