from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from accounts.verification_views import StrictInput
from common.idempotency import idempotent
from common.views import V1APIView
from .past_questions_serializers import session_payload
from . import theory


class Base(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        theory.enabled(request.user)


class RubricInput(StrictInput):
    question_id = serializers.IntegerField(min_value=1)
    criteria = serializers.ListField(child=serializers.DictField(), max_length=50)
    reason = serializers.CharField(max_length=500)
    ai_feedback_allowed = serializers.BooleanField(default=False)


class RubricView(Base):
    @idempotent
    def post(self, request):
        data = RubricInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = theory.approve_rubric(actor=request.user, **data.validated_data)
        return Response({"id": row.pk, "version": row.version, "max_marks": str(row.max_marks)}, status=201)


class StartInput(StrictInput):
    rubric_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=100)


class StartView(Base):
    @idempotent
    def post(self, request):
        data = StartInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(session_payload(theory.start_practice(student=request.user, **data.validated_data)), status=201)


class ResponseInput(StrictInput):
    response = serializers.CharField(max_length=12000, trim_whitespace=False)


class ResponseView(Base):
    @idempotent
    def put(self, request, session_id, question_id):
        data = ResponseInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = theory.save_response(student=request.user, session_id=session_id, question_id=question_id, **data.validated_data)
        return Response({"question_id": row.question_id, "response": row.text_response})


class SubmitView(Base):
    @idempotent
    def post(self, request, session_id):
        data = StrictInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(session_payload(theory.submit(student=request.user, session_id=session_id)))


class ReviewView(Base):
    def get(self, request, session_id):
        return Response(theory.review(student=request.user, session_id=session_id))


class GradeInput(StrictInput):
    scores = serializers.DictField()
    feedback = serializers.CharField(max_length=12000)
    reason = serializers.CharField(max_length=500)


class GradeView(Base):
    @idempotent
    def post(self, request, pk):
        data = GradeInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = theory.grade(actor=request.user, submission_id=pk, **data.validated_data)
        return Response({"id": row.pk, "total": str(row.total), "status": "unverified"}, status=201)


class VerifyInput(StrictInput):
    grade_id = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500)


class VerifyView(Base):
    @idempotent
    def post(self, request, pk):
        data = VerifyInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = theory.verify(actor=request.user, submission_id=pk, **data.validated_data)
        return Response({"id": row.pk, "version": row.version, "score": str(row.grade.total)})


class AppealInput(StrictInput):
    verification_id = serializers.IntegerField(min_value=1)
    message = serializers.CharField(max_length=4000)


class AppealView(Base):
    @idempotent
    def post(self, request, pk):
        data = AppealInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = theory.appeal(student=request.user, submission_id=pk, **data.validated_data)
        return Response({"id": row.pk}, status=201)


class ResolutionInput(StrictInput):
    appeal_id = serializers.IntegerField(min_value=1)
    outcome = serializers.ChoiceField(choices=["upheld", "rejected"])
    reason = serializers.CharField(max_length=500)
    replacement_id = serializers.IntegerField(min_value=1, required=False)


class ResolutionView(Base):
    @idempotent
    def post(self, request, pk):
        data = ResolutionInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = theory.resolve(actor=request.user, submission_id=pk, **data.validated_data)
        return Response({"id": row.pk, "outcome": row.outcome})


class EvidenceView(Base):
    def get(self, request, pk):
        return Response(theory.staff_evidence(actor=request.user, submission_id=pk))


class FeedbackView(Base):
    @idempotent
    def post(self, request, session_id, question_id):
        data = StrictInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(theory.provisional_feedback(student=request.user, session_id=session_id, question_id=question_id))
