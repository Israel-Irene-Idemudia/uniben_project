"""Default-off SK Coins foundation, alongside preserved legacy redemptions."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from leaderboards.models import ArchiveRecord


class CoinRule(ArchiveRecord):
    code = models.SlugField(max_length=60)
    version = models.PositiveIntegerField()
    amount = models.PositiveIntegerField()
    daily_cap = models.PositiveIntegerField(null=True)
    weekly_cap = models.PositiveIntegerField(null=True)
    effective_at = models.DateTimeField()
    enabled = models.BooleanField(default=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["code", "version"], name="unique_coin_rule_version")]
        permissions = [("manage_coin_rules", "Publish SK Coin rules"), ("adjust_coins", "Make audited SK Coin corrections")]


class CoinTransaction(ArchiveRecord):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="coin_transactions")
    university = models.ForeignKey("core.University", on_delete=models.PROTECT)
    amount = models.IntegerField()
    kind = models.CharField(max_length=20, choices=[(v, v) for v in ("award", "spend", "refund", "adjustment", "fraud_reversal")])
    source_type = models.CharField(max_length=60)
    source_id = models.CharField(max_length=100)
    idempotency_key = models.CharField(max_length=128)
    rule = models.ForeignKey(CoinRule, null=True, on_delete=models.PROTECT)
    original = models.ForeignKey("self", null=True, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=500)
    metadata = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "idempotency_key"], name="unique_coin_transaction_key"),
            models.UniqueConstraint(fields=["user", "kind", "source_type", "source_id"], name="unique_coin_source_kind"),
            models.CheckConstraint(condition=(Q(kind="award", amount__gte=0) | Q(kind="spend", amount__lt=0) |
                Q(kind="refund", amount__gt=0) | Q(kind="fraud_reversal", amount__lt=0) | Q(kind="adjustment") & ~Q(amount=0)), name="coin_amount_matches_kind"),
        ]


class CosmeticItem(ArchiveRecord):
    sku = models.SlugField(max_length=80)
    version = models.PositiveIntegerField()
    name = models.CharField(max_length=120)
    slot = models.CharField(max_length=20, choices=[(v, v) for v in ("head", "eyes", "back", "feet", "upper_body")])
    price = models.PositiveIntegerField()
    enabled = models.BooleanField(default=False)
    effective_at = models.DateTimeField()
    asset = models.CharField(max_length=255)
    licence = models.CharField(max_length=500)
    avatar_version = models.PositiveIntegerField(default=1)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["sku", "version"], name="unique_cosmetic_version")]
        permissions = [("manage_cosmetics", "Publish licensed cosmetic prices and assets")]


class CosmeticPurchase(ArchiveRecord):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    item = models.ForeignKey(CosmeticItem, on_delete=models.PROTECT)
    sku = models.SlugField(max_length=80)
    debit = models.OneToOneField(CoinTransaction, on_delete=models.PROTECT)
    price = models.PositiveIntegerField()
    idempotency_key = models.CharField(max_length=128)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "sku"], name="unique_owned_cosmetic"),
                       models.UniqueConstraint(fields=["user", "idempotency_key"], name="unique_cosmetic_purchase_key")]


class CosmeticEquipment(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    slot = models.CharField(max_length=20)
    purchase = models.ForeignKey(CosmeticPurchase, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "slot"], name="unique_equipped_cosmetic_slot")]


class LevelCoinAward(ArchiveRecord):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    level = models.PositiveIntegerField()
    definition = models.ForeignKey("xp.LevelConfig", on_delete=models.PROTECT)
    trigger = models.ForeignKey("xp.XPLedgerEntry", on_delete=models.PROTECT)
    coins = models.OneToOneField(CoinTransaction, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "level"], name="unique_coin_level_milestone")]


class TournamentCoinSettlement(ArchiveRecord):
    entry = models.ForeignKey("cbt.TournamentEntry", on_delete=models.PROTECT)
    result = models.ForeignKey("cbt.TournamentResultVersion", on_delete=models.PROTECT)
    desired = models.PositiveIntegerField()
    previous = models.PositiveIntegerField()
    status = models.CharField(max_length=30)
    movement = models.OneToOneField(CoinTransaction, null=True, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)
