from datetime import timedelta
from io import BytesIO, StringIO
from unittest.mock import patch
import json
from django.contrib.auth.models import Permission
from django.core.management import call_command, CommandError
from django.db import connection
from django.test import TestCase, TransactionTestCase
from common.models import FeatureFlag
from core.models import University, Faculty, Department
from accounts.models import UserProfile
from materials.models import MaterialContribution
from rewards.models import CoinRule, CosmeticItem, CoinTransaction, Redemption
from rewards.reconciliation import legacy_report
from xp.services import get_balance
from xp.tests.helpers import give_points
from . import test_economy


class StaffWorkflowTests(TestCase):
    def setUp(self):
        fixture = test_economy.CoinFoundationTests(methodName="runTest")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        for field in ("client", "student", "peer", "admin", "university", "course", "now"):
            setattr(self, field, getattr(fixture, field))

    def post_rule(self, **changes):
        body = {"code": "quest", "amount": 5, "daily_cap": 15, "weekly_cap": None,
                "effective_at": (self.now + timedelta(minutes=1)).isoformat(),
                "enabled": False, "why": "Synthetic reviewed policy", **changes}
        return self.client.post("/api/v1/staff/coins/rules", body, format="json",
                                HTTP_IDEMPOTENCY_KEY="publish-rule")

    def test_rule_publication_requires_staff_global_authority_and_replays(self):
        self.assertEqual(self.post_rule().status_code, 403)
        self.client.force_authenticate(self.admin)
        first = self.post_rule()
        self.assertEqual(first.status_code, 201, first.data)
        again = self.post_rule()
        self.assertEqual(first.json(), again.json())
        self.assertEqual(again["Idempotent-Replayed"], "true")
        self.assertEqual(self.post_rule(amount=6).status_code, 409)
        self.assertEqual(CoinRule.objects.count(), 1)
        self.assertFalse(CoinRule.objects.get().enabled)
        history = self.client.get("/api/v1/staff/coins/rules")
        self.assertEqual(history.status_code, 200, history.data)
        self.assertEqual(history.data["results"][0]["version"], 1)
        self.assertFalse(history.data["results"][0]["enabled"])

    def test_catalogue_publication_rejects_unknown_and_competitive_fields(self):
        self.client.force_authenticate(self.admin)
        body = {"sku": "reviewed-glasses", "name": "Reviewed glasses", "slot": "eyes", "price": 20,
                "asset": "synthetic/glasses", "licence": "Synthetic rights approval", "avatar_version": 1,
                "effective_at": (self.now + timedelta(minutes=1)).isoformat(), "enabled": False,
                "why": "Synthetic reviewed catalogue"}
        route = "/api/v1/staff/coins/catalogue"
        self.assertEqual(self.client.post(route, {**body, "speed": 2}, format="json", HTTP_IDEMPOTENCY_KEY="item").status_code, 400)
        first = self.client.post(route, body, format="json", HTTP_IDEMPOTENCY_KEY="item")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertFalse(CosmeticItem.objects.get(sku=body["sku"]).enabled)
        history = self.client.get(route)
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.data["results"]), 2)
        self.assertTrue(all("licence" in row for row in history.data["results"]))

    def test_staff_with_specific_permission_cannot_publish_global_policy(self):
        self.student.is_staff = True
        self.student.save()
        self.student.user_permissions.add(Permission.objects.get(codename="manage_coin_rules"))
        self.assertEqual(self.post_rule().status_code, 403)
        self.assertFalse(CoinRule.objects.exists())

    def test_revoked_staff_cannot_replay_publication(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.post_rule().status_code, 201)
        self.admin.is_staff = False
        self.admin.save()
        self.assertEqual(self.post_rule().status_code, 403)
        self.assertEqual(CoinRule.objects.count(), 1)

    def test_review_replay_rechecks_staff_university(self):
        FeatureFlag.objects.create(name="material_contributions_v1", enabled=True, audience="all")
        row = MaterialContribution.objects.create(user=self.student, university=self.university, course=self.course,
            file="opaque-private.pdf", sha256="b" * 64, title="Synthetic", source="Original notes",
            licence="Synthetic rights", publication_consent=True, scan_reference="synthetic")
        self.client.force_authenticate(self.admin)
        route = f"/api/v1/contributions/{row.pk}/review"
        body = {"outcome": "rejected", "why": "Synthetic duplicate review"}
        first = self.client.post(route, body, format="json", HTTP_IDEMPOTENCY_KEY="review")
        self.assertEqual(first.status_code, 200, first.data)
        foreign = University.objects.create(name="Other review university", code="other-review-u")
        faculty = Faculty.objects.create(name="Other", university=foreign)
        department = Department.objects.create(name="Other", faculty=faculty)
        UserProfile.objects.filter(user=self.admin).update(faculty=faculty, department=department)
        replay = self.client.post(route, body, format="json", HTTP_IDEMPOTENCY_KEY="review")
        self.assertEqual(replay.status_code, 404)

    def test_review_queue_file_and_cross_university_isolation(self):
        FeatureFlag.objects.create(name="material_contributions_v1", enabled=True, audience="all")
        row = MaterialContribution.objects.create(user=self.student, university=self.university, course=self.course,
            file="opaque-private.pdf", sha256="a" * 64, title="Synthetic", source="Original notes",
            licence="Synthetic rights", publication_consent=True, scan_reference="synthetic")
        route = "/api/v1/staff/contributions"
        self.assertEqual(self.client.get(route).status_code, 403)
        self.client.force_authenticate(self.admin)
        listed = self.client.get(route)
        self.assertEqual(listed.status_code, 200, listed.data)
        self.assertEqual([r["id"] for r in listed.data["results"]], [row.pk])
        self.assertNotIn("file", listed.data["results"][0])
        with patch("materials.contribution_storage.PrivateContributionStorage._open", return_value=BytesIO(b"%PDF-synthetic")):
            response = self.client.get(f"{route}/{row.pk}/file")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.assertEqual(b"".join(response.streaming_content), b"%PDF-synthetic")
        foreign = University.objects.create(name="Other synthetic", code="other-synthetic")
        faculty = Faculty.objects.create(name="Other", university=foreign)
        department = Department.objects.create(name="Other", faculty=faculty)
        UserProfile.objects.filter(user=self.admin).update(faculty=faculty, department=department)
        self.assertEqual(self.client.get(route).data["results"], [])
        self.assertEqual(self.client.get(f"{route}/{row.pk}/file").status_code, 404)

    def test_legacy_report_is_select_only_and_preserves_balances(self):
        give_points(self.student, 100)
        UserProfile.objects.filter(user=self.student).update(points=123)
        Redemption.objects.create(user=self.student, reward_type="legacy", point_cost=50,
                                  phone="synthetic", network="synthetic")
        before = get_balance(self.student)
        queries = []
        def capture(execute, sql, params, many, context):
            queries.append(sql)
            return execute(sql, params, many, context)
        with connection.execute_wrapper(capture):
            report = legacy_report()
        self.assertTrue(all(sql.lstrip().upper().startswith("SELECT") for sql in queries))
        self.assertEqual(report["unlinked_redemptions"], 1)
        self.assertIn({"user_id": self.student.pk, "profile_points": 123, "ledger_balance": before}, report["discrepancies"])
        self.assertEqual(get_balance(self.student), before)
        self.assertIsNone(report["conversion_rate"])
        self.assertFalse(CoinTransaction.objects.exists())
        with self.assertRaises(CommandError):
            call_command("legacy_reward_report", database="default", stdout=StringIO())


class LegacyReportCommandTests(TransactionTestCase):
    def test_report_command_uses_read_only_snapshot(self):
        output = StringIO()
        call_command("legacy_reward_report", database="default", ack_restored_copy=True, stdout=output)
        self.assertEqual(json.loads(output.getvalue())["mode"], "read_only_no_conversion")
