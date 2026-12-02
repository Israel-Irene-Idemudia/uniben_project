from datetime import timedelta
from unittest.mock import patch
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from common.exceptions import ConflictError
from common.models import FeatureFlag, ImmutableRecordError
from accounts.models import UserProfile
from cbt.test_past_questions_sessions import SessionFixture
from xp.services import get_balance, get_lifetime_xp
from . import economy
from .models import CoinTransaction, CosmeticPurchase, CosmeticEquipment


class CoinFoundationTests(SessionFixture):
    def setUp(self):
        super().setUp()
        UserProfile.objects.update_or_create(user=self.admin, defaults={"department": self.department, "faculty": self.department.faculty})
        for flag in ("coins_v1", "coin_shop_v1"):
            FeatureFlag.objects.update_or_create(name=flag, defaults={"enabled": True, "audience": "all"})
        self.now = timezone.now()
        clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.item = economy.publish_item(actor=self.admin, sku="campus-cap", name="Campus cap", slot="head", price=30,
            asset="synthetic/cap", licence="Synthetic test asset", effective_at=self.now, enabled=True, why="Synthetic publication")

    def fund(self, amount=50):
        return economy.adjust(actor=self.admin, user=self.student, amount=amount, idempotency_key="test-grant", why="Synthetic grant")

    def buy(self, **changes):
        return economy.purchase(**{"user": self.student, "sku": self.item.sku, "item_version": 1, "idempotency_key": "purchase-1", **changes})

    def test_purchase_and_replay_preserve_xp_and_legacy_balance(self):
        before = get_lifetime_xp(self.student), get_balance(self.student)
        self.fund()
        row = self.buy()
        self.assertEqual(self.buy().pk, row.pk)
        self.assertEqual(economy.balance(self.student), 20)
        self.assertEqual(CosmeticPurchase.objects.count(), 1)
        self.assertEqual(before, (get_lifetime_xp(self.student), get_balance(self.student)))
        with self.assertRaises(ConflictError):
            self.buy(idempotency_key="other-purchase")
        with self.assertRaises(ConflictError):
            self.buy(item_version=2)

    def test_insufficient_balance_and_atomic_rollback(self):
        with self.assertRaises(ConflictError):
            self.buy()
        self.fund()
        with patch("rewards.economy.CosmeticPurchase.objects.create", side_effect=RuntimeError("Synthetic write failure")):
            with self.assertRaises(RuntimeError):
                self.buy()
        self.assertEqual(economy.balance(self.student), 50)
        self.assertFalse(CoinTransaction.objects.filter(kind="spend").exists())

    def test_owned_equipment_and_compatibility(self):
        self.fund()
        row = self.buy()
        equipment = economy.equip(user=self.student, purchase_id=row.pk, avatar_version=1)
        self.assertEqual(equipment.purchase_id, row.pk)
        with self.assertRaises(NotFound):
            economy.equip(user=self.peer, purchase_id=row.pk, avatar_version=1)
        with self.assertRaises(ConflictError):
            economy.equip(user=self.student, purchase_id=row.pk, avatar_version=2)
        self.assertEqual(CosmeticEquipment.objects.count(), 1)

    def test_adjustment_idempotency_negative_guard_and_immutability(self):
        row = self.fund()
        self.assertEqual(self.fund().pk, row.pk)
        with self.assertRaises(ConflictError):
            self.fund(51)
        with self.assertRaises(ConflictError):
            economy.adjust(actor=self.admin, user=self.student, amount=-51, idempotency_key="deduct", why="Synthetic correction", original_id=row.pk)
        for operation in (lambda: row.save(), lambda: row.delete(), lambda: CoinTransaction.objects.all().update(amount=999)):
            with self.assertRaises(ImmutableRecordError):
                operation()

    def test_disable_version_does_not_restore_old_price_and_stale_quote_fails(self):
        self.fund()
        replacement = economy.publish_item(actor=self.admin, sku="campus-cap", name="Campus cap", slot="head", price=31,
            asset="synthetic/cap", licence="Synthetic test asset", effective_at=self.now+timedelta(seconds=1), enabled=True, why="Synthetic price revision")
        self.now += timedelta(seconds=1)
        with self.assertRaises(ConflictError):
            self.buy()
        self.buy(item_version=replacement.version)
        economy.publish_item(actor=self.admin, sku="campus-cap", name="Campus cap", slot="head", price=31,
            asset="synthetic/cap", licence="Synthetic test asset", effective_at=self.now, enabled=False, why="Synthetic retirement")
        self.assertNotIn("campus-cap", economy.catalogue())

    def test_flags_permissions_and_cross_university_fail_closed(self):
        with self.assertRaises(PermissionDenied):
            economy.adjust(actor=self.peer, user=self.student, amount=100, idempotency_key="invalid", why="Invalid")
        FeatureFlag.objects.filter(name="coin_shop_v1").update(enabled=False)
        self.fund()
        with self.assertRaises(NotFound):
            self.buy()
        self.assertEqual(economy.balance(self.student), 50)
        FeatureFlag.objects.filter(name="coins_v1").update(enabled=False)
        with self.assertRaises(NotFound):
            self.fund()

    def test_wallet_and_inventory_http_are_owned_and_price_is_server_owned(self):
        self.fund()
        self.assertEqual(self.client.get("/api/v1/coins/wallet").data["balance"], 50)
        url = "/api/v1/coins/purchases"
        invalid = self.client.post(url, {"sku": "campus-cap", "item_version": 1, "price": 1}, format="json", HTTP_IDEMPOTENCY_KEY="forged-price")
        self.assertEqual(invalid.status_code, 400)
        bought = self.client.post(url, {"sku": "campus-cap", "item_version": 1}, format="json", HTTP_IDEMPOTENCY_KEY="valid-purchase")
        self.assertEqual(bought.status_code, 201, bought.data)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get("/api/v1/coins/wallet").data["balance"], 0)
        self.assertEqual(self.client.get("/api/v1/coins/inventory").data["results"], [])

    def test_reviewed_legacy_freeze_retains_history_and_xp(self):
        from xp.services import spend_points
        from xp.tests.helpers import give_points
        give_points(self.student, 100)
        before = get_balance(self.student), get_lifetime_xp(self.student)
        FeatureFlag.objects.create(name="legacy_rewards_frozen_v1", enabled=True, audience="all")
        with self.assertRaises(ConflictError):
            spend_points(self.student, cost=10, reason_code="reward_redeem", source_feature="rewards",
                source_record_id="synthetic", idempotency_key="legacy-spend")
        self.assertEqual(before, (get_balance(self.student), get_lifetime_xp(self.student)))
