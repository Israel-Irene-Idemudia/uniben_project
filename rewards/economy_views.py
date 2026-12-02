from rest_framework import serializers
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from accounts.verification_views import StrictInput
from common.idempotency import idempotent
from common.pagination import V1CursorPagination
from common.views import V1APIView
from rest_framework.permissions import IsAuthenticated
from . import economy
from .models import CoinTransaction, CosmeticPurchase, CosmeticEquipment


class Base(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        economy.require(request.user)


class WalletView(Base):
    def get(self, request):
        return Response({"currency": "SK_COINS", "balance": economy.balance(request.user),
                         "transferable": False, "cash_value": False})


class LedgerView(Base):
    def get(self, request):
        paginator = V1CursorPagination()
        rows = paginator.paginate_queryset(CoinTransaction.objects.filter(user=request.user), request, view=self)
        return paginator.get_paginated_response([{"id": row.pk, "amount": row.amount, "kind": row.kind,
            "reason": row.reason, "created_at": row.created_at, "source_type": row.source_type,
            "source_id": row.source_id, "rule_version": row.rule.version if row.rule_id else None} for row in rows])


def item_payload(item):
    return {"sku": item.sku, "version": item.version, "name": item.name, "slot": item.slot,
            "price": item.price, "currency": "SK_COINS", "asset": item.asset, "avatar_version": item.avatar_version}


class CatalogueView(Base):
    def get(self, request):
        economy.require(request.user, "coin_shop_v1")
        return Response({"items": [item_payload(item) for item in economy.catalogue().values()]})


class PurchaseInput(StrictInput):
    sku = serializers.SlugField(max_length=80)
    item_version = serializers.IntegerField(min_value=1)


class PurchaseView(Base):
    @idempotent
    def post(self, request):
        data = PurchaseInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = economy.purchase(user=request.user, **data.validated_data, idempotency_key=request.headers["Idempotency-Key"])
        return Response({"id": row.pk, "item": item_payload(row.item), "price_paid": row.price,
                         "balance": economy.balance(request.user)}, status=201)


class InventoryView(Base):
    def get(self, request):
        equipment = dict(CosmeticEquipment.objects.filter(user=request.user).values_list("slot", "purchase_id"))
        paginator = V1CursorPagination()
        rows = paginator.paginate_queryset(CosmeticPurchase.objects.filter(user=request.user).select_related("item"), request, view=self)
        return paginator.get_paginated_response([{"id": row.pk, "item": item_payload(row.item),
            "equipped": equipment.get(row.item.slot) == row.pk} for row in rows])


class EquipInput(StrictInput):
    purchase_id = serializers.IntegerField(min_value=1)
    avatar_version = serializers.IntegerField(min_value=1)


class EquipView(Base):
    @idempotent
    def post(self, request):
        data = EquipInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = economy.equip(user=request.user, **data.validated_data)
        return Response({"slot": row.slot, "purchase_id": row.purchase_id})


class PolicyView(Base):
    def get(self, request):
        rules = []
        for code in economy.DEFAULT_RULES:
            row = economy.rule_for(code)
            if row:
                rules.append({"code": code, "version": row.version, "amount": row.amount,
                              "daily_cap": row.daily_cap, "weekly_cap": row.weekly_cap})
        return Response({"currency": "SK_COINS", "rules": rules, "xp_spendable": False,
            "legacy_balance": "pending_reconciliation", "week_start": "Monday 00:00 university local time"})
