from django.db.models import Q
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.exceptions import NotFound
from cbt.past_questions_serializers import StrictSerializer
from common.idempotency import idempotent
from common.views import V1APIView
from accounts.permissions import IsNotSuspended
from .models import Friendship, VisibilitySetting
from .social import require_social, transition, can_view, target_for, peers, blocked


class SocialView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_social(request.user)


class VisibilityInput(StrictSerializer):
    discoverability = serializers.ChoiceField(choices=VisibilitySetting.AUDIENCES, required=False)
    profile = serializers.ChoiceField(choices=VisibilitySetting.AUDIENCES, required=False)
    presence = serializers.ChoiceField(choices=VisibilitySetting.AUDIENCES, required=False)


class VisibilityView(SocialView):
    def get(self, request):
        row = VisibilitySetting.objects.filter(user=request.user).first()
        return Response({field: getattr(row, field, "friends") for field in ("discoverability", "profile", "presence")})

    @idempotent
    def patch(self, request):
        data = VisibilityInput(data=request.data)
        data.is_valid(raise_exception=True)
        row, _ = VisibilitySetting.objects.get_or_create(user=request.user)
        before = {key: getattr(row, key) for key in data.validated_data}
        for key, value in data.validated_data.items():
            setattr(row, key, value)
        row.save()
        from common.services import log_audit
        log_audit(actor=request.user, action="social.visibility", target_type="User", target_id=request.user.pk,
                  before=before, after=data.validated_data, reason="Owner changed visibility")
        return self.get(request)


class RelationshipInput(StrictSerializer):
    action = serializers.ChoiceField(choices=["request", "accept", "decline", "cancel", "remove", "block", "unblock"])


class RelationshipView(SocialView):
    @idempotent
    def post(self, request, pk):
        data = RelationshipInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(transition(request.user, pk, data.validated_data["action"]))


class FriendsView(SocialView):
    def get(self, request):
        from common.pagination import V1CursorPagination
        page = V1CursorPagination()
        rows = Friendship.objects.filter(Q(first=request.user) | Q(second=request.user), state__in=["pending", "accepted"]).order_by("-created_at", "-pk")
        rows = rows.filter(first_id__in=peers(request.user).values("pk"), second_id__in=peers(request.user).values("pk"))
        from .models import Block
        excluded = Block.objects.filter(Q(user=request.user) | Q(blocked=request.user))
        rows = rows.exclude(first_id__in=excluded.exclude(user=request.user).values("user_id")).exclude(second_id__in=excluded.exclude(user=request.user).values("user_id"))
        rows = rows.exclude(first_id__in=excluded.filter(user=request.user).values("blocked_id")).exclude(second_id__in=excluded.filter(user=request.user).values("blocked_id"))
        result = []
        for row in page.paginate_queryset(rows, request, view=self):
            other = row.second if row.first_id == request.user.pk else row.first
            from accounts.account_state import ACTIVE, get_account_state
            if get_account_state(other) != ACTIVE:
                continue
            result.append({"user_id": other.pk, "username": other.username, "state": row.state,
                           "direction": "outgoing" if row.requester_id == request.user.pk else "incoming"})
        return page.get_paginated_response(result)


class StudentProfileView(SocialView):
    def get(self, request, pk):
        target = target_for(request.user, pk)
        if not can_view(request.user, target, "discoverability"):
            raise NotFound("Student not found.")
        if not can_view(request.user, target, "profile"):
            return Response({"id": target.pk, "username": target.username})
        from .v1_profile import public_profile, profile_for
        return Response(public_profile(profile_for(target)))
