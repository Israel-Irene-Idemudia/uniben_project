from datetime import timedelta
from unittest.mock import patch
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from accounts.models import UserProfile
from accounts.student_verification import request_email_verification, confirm_email_verification, review_affiliation
from common.models import FeatureFlag
from common.exceptions import ConflictError
from cbt.test_past_questions_sessions import SessionFixture
from rewards import economy
from rewards.models import CoinTransaction
from xp.models import XPLedgerEntry
from .models import MaterialContribution, ContributionDecision
from . import contributions


def synthetic_clean_scanner(upload):
    return {"clean": True, "reference": "synthetic-configured-clean-scan"}


@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-contribution-test-key-only")
class ContributionRewardTests(SessionFixture):
    def setUp(self):
        super().setUp()
        UserProfile.objects.update_or_create(user=self.admin, defaults={"department": self.department, "faculty": self.department.faculty})
        self.university.competition_timezone = "Africa/Lagos"
        self.university.save()
        self.now = timezone.now()
        clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        for flag in ("coins_v1", "coin_earnings_v1", "material_contributions_v1"):
            FeatureFlag.objects.update_or_create(name=flag, defaults={"enabled": True, "audience": "all"})
        request_email_verification(self.student)
        confirm_email_verification(self.student, mail.outbox[-1].body.rsplit(" ", 1)[-1])
        review_affiliation(user=self.student, actor=self.admin, university_id=self.university.pk, action="approve",
            method="manual", identity_reference="synthetic-contribution-student", reason="Synthetic student verification")
        economy.publish_rule(actor=self.admin, code="contribution", effective_at=self.now, enabled=True,
            why="Synthetic contribution policy", **economy.DEFAULT_RULES["contribution"])

    def evidence(self, n):
        return MaterialContribution.objects.create(user=self.student, university=self.university, course=self.course,
            file=f"private-test-{n}.pdf", sha256=f"{n:064x}", title="Synthetic contribution", source="Original student notes",
            licence="Permitted academic sharing", publication_consent=True, scan_reference="synthetic-clean-scan")

    def approve(self, row):
        return contributions.review(actor=self.admin, contribution_id=row.pk, outcome="approved",
            why="Useful original nonduplicate notes reviewed", rights_reference="Synthetic written rights approval")

    def test_no_upload_reward_then_exact_pair_and_retry(self):
        row = self.evidence(1)
        self.assertFalse(CoinTransaction.objects.exists())
        decision = self.approve(row)
        self.assertEqual((decision.xp.amount, decision.coins.amount), (25, 10))
        self.assertEqual(self.approve(row).pk, decision.pk)
        self.assertEqual(ContributionDecision.objects.count(), 1)

    def test_third_approval_capped_and_never_deferred(self):
        for n in (1, 2):
            self.approve(self.evidence(n))
        row = self.evidence(3)
        decision = self.approve(row)
        self.assertEqual(decision.reward_status, "weekly_cap")
        self.assertIsNone(decision.xp_id)
        self.assertIsNone(decision.coins_id)
        self.now += timedelta(days=8)
        self.assertEqual(self.approve(row).pk, decision.pk)
        self.assertEqual(economy.balance(self.student), 20)

    def test_approval_time_boundary_and_rejected_content(self):
        old = self.evidence(1)
        self.approve(self.evidence(2))
        self.approve(self.evidence(3))
        self.now += timedelta(days=8)
        self.assertEqual(self.approve(old).reward_status, "awarded")
        rejected = contributions.review(actor=self.admin, contribution_id=self.evidence(4).pk,
            outcome="rejected", why="Duplicate content found by human review")
        self.assertEqual(rejected.reward_status, "rejected")
        self.assertIsNone(rejected.xp_id)

    def test_paired_reward_rolls_back_on_xp_failure(self):
        row = self.evidence(1)
        with patch("xp.services.award_approved_contribution", side_effect=RuntimeError("Synthetic ledger failure")):
            with self.assertRaises(RuntimeError):
                self.approve(row)
        self.assertFalse(ContributionDecision.objects.exists())
        self.assertFalse(CoinTransaction.objects.exists())
        self.assertFalse(XPLedgerEntry.objects.filter(source_feature="material_contributions").exists())

    def test_rights_staff_and_reapproval_permissions(self):
        row = self.evidence(1)
        with self.assertRaises(ValidationError):
            contributions.review(actor=self.admin, contribution_id=row.pk, outcome="approved", why="No rights evidence")
        with self.assertRaises(PermissionDenied):
            contributions.review(actor=self.student, contribution_id=row.pk, outcome="approved", why="Self approval")
        self.approve(row)
        with self.assertRaises(ConflictError):
            contributions.review(actor=self.admin, contribution_id=row.pk, outcome="rejected", why="Cannot silently rewrite approval")

    def test_missing_scanner_fails_closed(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        upload = SimpleUploadedFile("notes.pdf", b"%PDF-1.7\nSynthetic\n%%EOF")
        with override_settings(CONTRIBUTION_SCANNER=""):
            with self.assertRaises(ValidationError):
                contributions.submit(user=self.student, course_id=self.course.pk, title="Notes", source="Own notes",
                    licence="My sharing permission", publication_consent=True, upload=upload)
        self.assertFalse(MaterialContribution.objects.exists())

    def test_legacy_materials_require_reconciliation_before_any_new_reward(self):
        from .models import Material
        Material.objects.create(title="Preserved legacy material", file="legacy.pdf", user=self.student)
        with self.assertRaises(ConflictError):
            self.approve(self.evidence(1))
        self.assertFalse(CoinTransaction.objects.exists())

    def test_private_evidence_never_has_public_url(self):
        row = self.evidence(1)
        with self.assertRaises(ValueError):
            _ = row.file.url

    def test_configured_scan_private_storage_and_duplicate_upload(self):
        from django.conf import settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        data = b"%PDF-1.7\nSynthetic private academic notes\n%%EOF"
        configured = {**settings.STORAGES, "contribution_test": {"BACKEND": "django.core.files.storage.InMemoryStorage"}}
        with override_settings(CONTRIBUTION_SCANNER="materials.test_contributions.synthetic_clean_scanner",
                              CONTRIBUTION_PRIVATE_STORAGE_ALIAS="contribution_test", STORAGES=configured):
            values = {"user": self.student, "course_id": self.course.pk, "title": "Private notes",
                      "source": "Original author", "licence": "Synthetic sharing permission", "publication_consent": True}
            row = contributions.submit(**values, upload=SimpleUploadedFile("notes.pdf", data))
            self.assertEqual(row.file.read(), data)
            self.assertEqual(row.scan_reference, "synthetic-configured-clean-scan")
            self.assertFalse(ContributionDecision.objects.exists())
            self.assertFalse(CoinTransaction.objects.exists())
            with self.assertRaises(ConflictError):
                contributions.submit(**values, upload=SimpleUploadedFile("renamed.pdf", data))
            self.assertEqual(MaterialContribution.objects.count(), 1)
