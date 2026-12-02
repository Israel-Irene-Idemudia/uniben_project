"""Permission checked, audited economy authoring; no student award claims."""
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from accounts.verification_views import StrictInput
from common.idempotency import idempotent
from common.pagination import V1CursorPagination
from . import economy
from .economy_views import Base, item_payload
from .models import CoinRule, CosmeticItem


class RuleInput(StrictInput):
    code = serializers.ChoiceField(choices=list(economy.DEFAULT_RULES))
    amount = serializers.IntegerField(min_value=1, max_value=1000000)
    daily_cap = serializers.IntegerField(min_value=1, allow_null=True)
    weekly_cap = serializers.IntegerField(min_value=1, allow_null=True)
    effective_at = serializers.DateTimeField()
    enabled = serializers.BooleanField(default=False)
    why = serializers.CharField(max_length=500)


class StaffVersionView(Base):
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        economy.staff(request.user, self.permission_code)
        if request.method == "POST" and not request.user.is_superuser:
            raise PermissionDenied("Global economy publication requires a superuser.")


class RuleView(StaffVersionView):
    permission_code = "manage_coin_rules"

    def get(self, request):
        economy.staff(request.user, "manage_coin_rules")
        paginator = V1CursorPagination()
        rows = paginator.paginate_queryset(CoinRule.objects.all(), request, view=self)
        return paginator.get_paginated_response([{"id": row.pk, "code": row.code, "version": row.version,
            "amount": row.amount, "daily_cap": row.daily_cap, "weekly_cap": row.weekly_cap,
            "effective_at": row.effective_at, "enabled": row.enabled, "reason": row.reason} for row in rows])

    @idempotent
    def post(self, request):
        economy.staff(request.user, "manage_coin_rules")
        data = RuleInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = economy.publish_rule(actor=request.user, **data.validated_data)
        return Response({"id": row.pk, "code": row.code, "version": row.version,
                         "effective_at": row.effective_at, "enabled": row.enabled}, status=201)


class ItemInput(StrictInput):
    sku = serializers.SlugField(max_length=80)
    name = serializers.CharField(max_length=120)
    slot = serializers.ChoiceField(choices=["head", "eyes", "back", "feet", "upper_body"])
    price = serializers.IntegerField(min_value=1, max_value=1000000)
    asset = serializers.CharField(max_length=255)
    licence = serializers.CharField(max_length=500)
    avatar_version = serializers.IntegerField(min_value=1)
    effective_at = serializers.DateTimeField()
    enabled = serializers.BooleanField(default=False)
    why = serializers.CharField(max_length=500)


class ItemView(StaffVersionView):
    permission_code = "manage_cosmetics"

    def get(self, request):
        economy.staff(request.user, "manage_cosmetics")
        paginator = V1CursorPagination()
        rows = paginator.paginate_queryset(CosmeticItem.objects.all(), request, view=self)
        return paginator.get_paginated_response([{**item_payload(row), "effective_at": row.effective_at,
            "enabled": row.enabled, "licence": row.licence, "reason": row.reason} for row in rows])

    @idempotent
    def post(self, request):
        economy.staff(request.user, "manage_cosmetics")
        data = ItemInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = economy.publish_item(actor=request.user, **data.validated_data)
        return Response({**item_payload(row), "effective_at": row.effective_at,
                         "enabled": row.enabled}, status=201)
