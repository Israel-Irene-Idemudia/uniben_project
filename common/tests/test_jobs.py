from unittest import mock
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import close_old_connections, connection
from django.utils import timezone
from django.test import TransactionTestCase
from django.test import TestCase
from common.jobs import enqueue, run_one, claim
from common.models import BackgroundJob
from common.services import set_setting
from xp.tests.helpers import make_admin


class JobTests(TestCase):
    def configure(self):
        set_setting("jobs.policy", {"max_attempts": 2, "lease_seconds": 60, "retry_seconds": 0}, actor=make_admin("job-author"), reason="Synthetic test policy only")

    def test_unconfigured_jobs_do_not_run_and_keys_are_idempotent(self):
        self.assertIsNone(enqueue("feed", "key", {"user_id": 1}))
        self.configure()
        first = enqueue("feed", "key", {"user_id": 1})
        self.assertEqual(enqueue("feed", "key", {"user_id": 1}).pk, first.pk)

    def test_failure_is_bounded_visible_and_contains_no_exception_payload(self):
        self.configure()
        row = enqueue("feed", "failure", {"user_id": 1})
        with mock.patch("common.jobs.dispatch", side_effect=RuntimeError("private content must not be stored")):
            self.assertTrue(run_one())
            self.assertTrue(run_one())
            self.assertFalse(run_one())
        row.refresh_from_db()
        self.assertEqual(row.state, "failed")
        self.assertEqual(row.attempts, 2)
        self.assertEqual(row.error_code, "RuntimeError")

    def test_successful_job_is_not_executed_again(self):
        self.configure()
        row = enqueue("feed", "success", {"user_id": 1})
        with mock.patch("common.jobs.dispatch", return_value={"done": True}) as handler:
            self.assertTrue(run_one())
            self.assertFalse(run_one())
        self.assertEqual(handler.call_count, 1)
        row.refresh_from_db()
        self.assertEqual(row.result, {"done": True})


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL job claim locks")
class ConcurrentJobTests(TransactionTestCase):
    def test_only_one_worker_claims_the_same_pending_job(self):
        row = BackgroundJob.objects.create(key="synthetic-concurrent", kind="feed", payload={}, policy={"max_attempts": 2, "lease_seconds": 60, "retry_seconds": 0}, available_at=timezone.now())
        barrier = Barrier(2)
        def run():
            close_old_connections()
            try:
                barrier.wait(timeout=15)
                result = claim()
                return result.pk if result else None
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            results = [future.result(timeout=30) for future in futures]
        self.assertEqual(results.count(row.pk), 1)
