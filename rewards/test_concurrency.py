"""Actual row-lock tests; SQLite skips do not establish concurrency safety."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase, override_settings
from common.exceptions import ConflictError
from . import economy
from .models import CosmeticPurchase, CoinTransaction
from . import test_economy, test_earning
from materials import test_contributions


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks")
@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-concurrency-verification-key")
class CoinConcurrencyTests(TransactionTestCase):
    def fixture(self, cls):
        fixture = cls(methodName="runTest")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    def race(self, operation):
        barrier = Barrier(2)
        def worker(index):
            close_old_connections()
            try:
                barrier.wait(timeout=20)
                return operation(index)
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker, index) for index in range(2)]
            return [future.result(timeout=60) for future in futures]

    def test_competing_purchases_cannot_overdraw(self):
        f = self.fixture(test_economy.CoinFoundationTests)
        f.fund(50)
        economy.publish_item(actor=f.admin, sku="other-cap", name="Other cap", slot="head", price=30,
            asset="synthetic/other", licence="Synthetic licence", effective_at=f.now,
            enabled=True, why="Synthetic competing item")
        def buy(index):
            try:
                return economy.purchase(user=f.student, sku=["campus-cap", "other-cap"][index],
                    item_version=1, idempotency_key=f"race-{index}").pk
            except ConflictError:
                return "insufficient"
        results = self.race(buy)
        self.assertEqual(results.count("insufficient"), 1)
        self.assertEqual(economy.balance(f.student), 20)
        self.assertEqual(CosmeticPurchase.objects.count(), 1)
        self.assertEqual(CoinTransaction.objects.filter(kind="spend").count(), 1)

    def test_duplicate_purchase_returns_same_ownership(self):
        f = self.fixture(test_economy.CoinFoundationTests)
        f.fund()
        results = self.race(lambda index: f.buy().pk)
        self.assertEqual(results[0], results[1])
        self.assertEqual(CosmeticPurchase.objects.count(), 1)
        self.assertEqual(economy.balance(f.student), 20)

    def test_parallel_approvals_obey_weekly_pair_cap(self):
        f = self.fixture(test_contributions.ContributionRewardTests)
        f.approve(f.evidence(1))
        rows = [f.evidence(2), f.evidence(3)]
        results = self.race(lambda index: f.approve(rows[index]).reward_status)
        self.assertCountEqual(results, ["awarded", "weekly_cap"])
        self.assertEqual(economy.balance(f.student), 20)
        from xp.models import XPLedgerEntry
        self.assertEqual(list(XPLedgerEntry.objects.filter(user=f.student).values_list("amount", flat=True)), [25, 25])

    def test_parallel_level_crossings_issue_once(self):
        from xp.models import XPRule, LevelConfig
        # TransactionTestCase flushes seeded rules between methods.
        XPRule.objects.get_or_create(action_code="quest_complete", defaults={"amount": 10})
        f = self.fixture(test_earning.EarningTests)
        f.rule("level")
        LevelConfig.objects.create(level=2, xp_threshold=10, title="Synthetic", effective_from=f.now)
        self.race(lambda index: f.xp(f"parallel-level-{index}", 10).entry.pk)
        from .models import LevelCoinAward
        self.assertEqual(LevelCoinAward.objects.count(), 1)
        self.assertEqual(economy.balance(f.student), 10)
