from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import NotFound, PermissionDenied
from django.http import FileResponse
from news.services import university_id_for
from accounts.verification_views import StrictInput
from common.idempotency import idempotent
from common.pagination import V1CursorPagination
from rewards.economy_views import Base
from . import contributions
from .models import MaterialContribution


def payload(row):
    decision = getattr(row, "decision", None)
    return {"id": row.pk, "course_id": row.course_id, "title": row.title,
        "status": decision.outcome if decision else "pending", "created_at": row.created_at,
        "reward_status": decision.reward_status if decision else "pending_review",
        "xp": decision.xp.amount if decision and decision.xp_id else 0,
        "coins": decision.coins.amount if decision and decision.coins_id else 0}


class SubmissionInput(StrictInput):
    course_id = serializers.IntegerField(min_value=1)
    title = serializers.CharField(max_length=200)
    source = serializers.CharField(max_length=500)
    licence = serializers.CharField(max_length=500)
    publication_consent = serializers.BooleanField()
    upload = serializers.FileField()


class ContributionView(Base):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        contributions.enabled(request.user)

    def get(self, request):
        paginator = V1CursorPagination()
        rows = paginator.paginate_queryset(MaterialContribution.objects.filter(user=request.user).select_related("decision__xp", "decision__coins"), request, view=self)
        return paginator.get_paginated_response([payload(row) for row in rows])

    # File bytes are not JSON and must never enter the generic request replay
    # cache/hash. Unique content hash provides a safe duplicate rejection.
    def post(self, request):
        data = SubmissionInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(payload(contributions.submit(user=request.user, **data.validated_data)), status=201)


class ReviewInput(StrictInput):
    outcome = serializers.ChoiceField(choices=["approved", "rejected"])
    why = serializers.CharField(max_length=500)
    rights_reference = serializers.CharField(max_length=500, required=False, default="", allow_blank=True)


class ContributionReviewView(Base):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        contributions.enabled(request.user)
        if not request.user.is_staff or not request.user.has_perm("materials.review_contribution"):
            raise PermissionDenied("Contribution review permission required.")
        # Revalidate scope before the idempotency decorator can replay a result.
        if not MaterialContribution.objects.filter(pk=kwargs["pk"], university_id=university_id_for(request.user)).exists():
            raise NotFound("University contribution not found.")

    @idempotent
    def post(self, request, pk):
        data = ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        decision = contributions.review(actor=request.user, contribution_id=pk, **data.validated_data)
        return Response(payload(decision.contribution))


class ReviewQueueView(Base):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        contributions.enabled(request.user)
        if not request.user.is_staff or not request.user.has_perm("materials.review_contribution"):
            raise PermissionDenied("Contribution review permission required.")

    def get(self, request, pk=None):
        rows = MaterialContribution.objects.filter(university_id=university_id_for(request.user))
        if pk is not None:
            row = rows.filter(pk=pk).first()
            if row is None:
                raise NotFound("University contribution not found.")
            response = FileResponse(row.file.open("rb"), as_attachment=True, filename="contribution.pdf",
                                    content_type="application/pdf")
            response["Cache-Control"] = "private, no-store"
            response["X-Content-Type-Options"] = "nosniff"
            return response
        paginator = V1CursorPagination()
        page = paginator.paginate_queryset(rows.filter(decision__isnull=True), request, view=self)
        return paginator.get_paginated_response([{**payload(row), "source": row.source,
            "licence": row.licence, "publication_consent": row.publication_consent,
            "scan_reference": row.scan_reference} for row in page])
