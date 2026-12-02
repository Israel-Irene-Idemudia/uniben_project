from django.contrib.auth import get_user_model
from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from accounts.verification_views import StrictInput
from common.flags import is_enabled
from common.idempotency import idempotent
from common.pagination import V1CursorPagination
from common.views import V1APIView
from core.models import Course, University
from news.services import university_id_for
from .models import Tournament, TournamentEntry, TournamentAppeal
from .past_questions_serializers import session_payload
from . import tournaments as services


def card(row, user=None):
    return {"id": row.pk, "name": row.name, "kind": row.kind, "state": row.state, "course_id": row.course_id,
            "starts_at": row.starts_at, "ends_at": row.ends_at,
            "rules": {key: row.config[key] for key in services.V1_RULES}, "reward_rollout_enabled": is_enabled("official_tournament_rewards_v1", user)}


class TournamentBase(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not is_enabled("tournaments_v1", request.user):
            raise NotFound("Official tournaments are unavailable.")

    def execute(self, function, **kwargs):
        try:
            return function(**kwargs)
        except ObjectDoesNotExist:
            raise NotFound("Tournament evidence not found.") from None
        except (DjangoValidationError, ValueError, TypeError):
            raise ValidationError({"tournament": ["Invalid tournament evidence or input."]}) from None


class TournamentCreateInput(StrictInput):
    university_id = serializers.IntegerField(min_value=1)
    course_id = serializers.IntegerField(min_value=1)
    name = serializers.CharField(max_length=160)
    kind = serializers.ChoiceField(choices=["weekly_subject", "monthly_final"])
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()
    blueprint = serializers.DictField(child=serializers.IntegerField(min_value=1))
    question_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=5000)
    minimum_submission_seconds = serializers.IntegerField(min_value=1, max_value=1199, required=False)
    reason = serializers.CharField(max_length=500)


class TournamentListView(TournamentBase):
    def get(self, request):
        rows = Tournament.objects.filter(university_id=university_id_for(request.user)).exclude(state="draft")
        paginator = V1CursorPagination()
        return paginator.get_paginated_response([card(row, request.user) for row in paginator.paginate_queryset(rows, request, view=self)])

    @idempotent
    def post(self, request):
        if not request.user.is_staff or not request.user.has_perm("cbt.manage_official_tournament"):
            raise PermissionDenied("Tournament authoring permission required.")
        data = TournamentCreateInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        university = self.execute(University.objects.get, pk=values.pop("university_id"), is_active=True)
        course = self.execute(Course.objects.select_related("level__department__faculty").get, pk=values.pop("course_id"))
        row = self.execute(services.create_tournament, actor=request.user, university=university, course=course, **values)
        return Response(card(row, request.user), status=201)


class TournamentDetailView(TournamentBase):
    def get(self, request, pk):
        row = services.scoped_tournament(request.user, pk)
        entry = TournamentEntry.objects.filter(tournament=row, user=request.user).select_related("session").first()
        latest = row.results.order_by("-version").first()
        rewards = {}
        if entry:
            from django.db.models import Sum
            from .models import TournamentRewardSettlement
            for action in ("completion", "placement"):
                settlement = TournamentRewardSettlement.objects.filter(entry=entry, action=action, result=latest).order_by("-pk").first() if latest else None
                net = entry.reward_movements.filter(action=action).aggregate(total=Sum("ledger_entry__amount"))["total"] or 0
                rewards[action] = {"recorded_net_xp": net, "status": settlement.status if settlement else "not_settled",
                                   "latest_desired_xp": services.expected_reward(row, entry.pk, latest, action) if latest and latest.phase == "finalized" else None}
        return Response({**card(row, request.user), "entry_id": entry.pk if entry else None,
            "session_id": entry.session_id if entry else None, "result_version": latest.version if latest else None,
            "appeal_deadline": latest.appeal_deadline if latest else None, "rewards": rewards})


class TournamentEnterView(TournamentBase):
    @idempotent
    def post(self, request, pk):
        data = StrictInput(data=request.data)
        data.is_valid(raise_exception=True)
        entry = self.execute(services.enter_tournament, student=request.user, tournament_id=pk)
        return Response({"entry_id": entry.pk, "session": session_payload(entry.session)})


class TournamentSubmitView(TournamentBase):
    @idempotent
    def post(self, request, pk):
        data = StrictInput(data=request.data)
        data.is_valid(raise_exception=True)
        session = self.execute(services.submit_entry, student=request.user, tournament_id=pk, data={})
        return Response(session_payload(session))


class TournamentStandingsView(TournamentBase):
    def get(self, request, pk):
        from accounts.social import can_view
        row = services.scoped_tournament(request.user, pk)
        result = row.results.order_by("-version").first()
        if result is None:
            return Response({"status": "integrity_pending", "is_final": False, "entries": []})
        users = {user.pk: user for user in get_user_model().objects.filter(pk__in=[r["user_id"] for r in result.entries])}
        entries = []
        for standing in result.entries:
            user = users.get(standing["user_id"])
            mine = standing["user_id"] == request.user.pk
            visible = user is not None and can_view(request.user, user, "discoverability") and can_view(request.user, user, "profile")
            entries.append({"rank": standing["rank"], "position": standing["position"], "score": standing["score"],
                "is_me": mine, "participant": {"id": user.pk, "display_name": user.get_full_name().strip() or user.username} if visible else None})
        return Response({"status": result.phase, "is_final": result.phase == "finalized", "version": result.version,
            "appeal_deadline": result.appeal_deadline, "entries": entries})


class ManageInput(StrictInput):
    action = serializers.ChoiceField(choices=["publish", "provisional", "finalize", "settle_rewards", "correct_final", "accommodate"])
    reason = serializers.CharField(max_length=500)
    user_id = serializers.IntegerField(min_value=1, required=False)
    extra_seconds = serializers.IntegerField(min_value=1, max_value=2147482447, required=False)

    def validate(self, data):
        extras = {"user_id", "extra_seconds"}
        if data["action"] == "accommodate":
            if not extras <= set(data):
                raise serializers.ValidationError("Accommodation requires user_id and extra_seconds.")
        elif extras & set(data):
            raise serializers.ValidationError("Unexpected action fields.")
        return data


class TournamentManageView(TournamentBase):
    def get(self, request, pk):
        if not request.user.has_perm("cbt.review_tournament_integrity"):
            raise PermissionDenied("Tournament review permission required.")
        row = self.execute(Tournament.objects.get, pk=pk)
        services.staff(request.user, row.university_id, "review_tournament_integrity")
        entries = [{"entry_id": entry.pk, "user_id": entry.user_id, "status": entry.session.status,
            "review_status": services.integrity_status(entry), "anomalies": list(entry.anomalies.values("code", "evidence"))}
            for entry in row.entries.select_related("session")]
        return Response({"tournament": card(row, request.user), "entries": entries})

    @idempotent
    def post(self, request, pk):
        data = ManageInput(data=request.data)
        data.is_valid(raise_exception=True)
        action = data.validated_data["action"]
        permission = {"publish": "manage_official_tournament", "accommodate": "manage_official_tournament",
            "provisional": "review_tournament_integrity", "finalize": "review_tournament_integrity",
            "settle_rewards": "settle_tournament_rewards", "correct_final": "correct_tournament_results"}[action]
        if not request.user.is_staff or not request.user.has_perm("cbt."+permission):
            raise PermissionDenied("The assigned tournament operation permission is required.")
        functions = {"publish": services.publish_tournament, "provisional": services.publish_provisional,
            "finalize": services.finalize_tournament, "settle_rewards": services.settle_rewards,
            "correct_final": services.publish_final_correction}
        if action == "accommodate":
            user = self.execute(get_user_model().objects.get, pk=data.validated_data["user_id"])
            row = self.execute(services.approve_accommodation, tournament_id=pk, user=user,
                extra_seconds=data.validated_data["extra_seconds"], actor=request.user, reason=data.validated_data["reason"])
        else:
            row = self.execute(functions[action], tournament_id=pk, actor=request.user, reason=data.validated_data["reason"])
        return Response(row if isinstance(row, dict) else {"id": row.pk, "status": action})


class EntryReviewInput(StrictInput):
    action = serializers.ChoiceField(choices=["integrity", "correct_score"])
    verdict = serializers.ChoiceField(choices=["pending", "cleared", "confirmed"], required=False)
    corrected_score = serializers.IntegerField(min_value=0, max_value=20, required=False)
    reason = serializers.CharField(max_length=500)

    def validate(self, data):
        expected = "verdict" if data["action"] == "integrity" else "corrected_score"
        forbidden = "corrected_score" if expected == "verdict" else "verdict"
        if expected not in data or forbidden in data:
            raise serializers.ValidationError("Action-specific review fields required.")
        return data


class TournamentEntryReviewView(TournamentBase):
    def get(self, request, pk):
        if not request.user.has_perm("cbt.review_tournament_integrity"):
            raise PermissionDenied("Tournament review permission required.")
        entry = self.execute(TournamentEntry.objects.select_related("tournament", "session").get, pk=pk)
        services.staff(request.user, entry.tournament.university_id, "review_tournament_integrity")
        return Response({"entry_id": entry.pk, "result": entry.session.result,
            "answers": [{"question_id": answer.question_id, "snapshot": answer.snapshot,
                         "selected_option_ids": answer.selected_option_ids, "answered_at": answer.answered_at}
                        for answer in entry.session.answers.all()]})

    @idempotent
    def post(self, request, pk):
        data = EntryReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        action = values.pop("action")
        permission = "review_tournament_integrity" if action == "integrity" else "correct_tournament_results"
        if not request.user.is_staff or not request.user.has_perm("cbt."+permission):
            raise PermissionDenied("The assigned tournament review permission is required.")
        row = self.execute(services.review_integrity if action == "integrity" else services.correct_score,
            entry_id=pk, actor=request.user, **values)
        return Response({"id": row.pk if row else None, "status": action})


class TournamentAppealInput(StrictInput):
    message = serializers.CharField(max_length=2000)


class TournamentAppealView(TournamentBase):
    permission_classes = [IsAuthenticated]  # suspension must not remove appeals

    def get(self, request, pk):
        row = services.scoped_tournament(request.user, pk, allow_suspended=True)
        paginator = V1CursorPagination()
        rows = TournamentAppeal.objects.filter(entry__tournament=row, entry__user=request.user)
        values = [{"id": appeal.pk, "message": appeal.message, "state": appeal.state, "outcome": appeal.outcome,
                   "review_reason": appeal.review_reason, "reviewed_at": appeal.reviewed_at}
                  for appeal in paginator.paginate_queryset(rows, request, view=self)]
        return paginator.get_paginated_response(values)

    @idempotent
    def post(self, request, pk):
        data = TournamentAppealInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = self.execute(services.submit_appeal, student=request.user, tournament_id=pk, **data.validated_data)
        return Response({"id": row.pk, "state": row.state}, status=201)


class AppealDecisionInput(StrictInput):
    outcome = serializers.ChoiceField(choices=["upheld", "rejected"])
    reason = serializers.CharField(max_length=500)
    corrected_score = serializers.IntegerField(min_value=0, max_value=20, required=False)


class TournamentAppealDecisionView(TournamentBase):
    @idempotent
    def post(self, request, pk):
        if not request.user.is_staff or not request.user.has_perm("cbt.review_tournament_integrity"):
            raise PermissionDenied("Tournament appeal review permission required.")
        data = AppealDecisionInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = self.execute(services.resolve_appeal, appeal_id=pk, actor=request.user, **data.validated_data)
        return Response({"id": row.pk, "state": row.state, "outcome": row.outcome})
