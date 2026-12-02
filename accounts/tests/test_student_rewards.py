from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from accounts.account_state import SUSPENDED, set_account_state, anonymise_user
from accounts.models import EmailVerificationChallenge, StudentVerification, UserProfile
from accounts.student_verification import request_email_verification, confirm_email_verification, review_affiliation, eligibility
from common.models import FeatureFlag, AuditLog
from xp.models import XPLedgerEntry, XPRule
from xp.services import claim_student_rewards, get_balance, get_lifetime_xp, award_xp
from xp.student_rewards import schedule_student_policy, preview_backfill, execute_backfill, recognize_welcome
from cbt.test_past_questions_sessions import SessionFixture


@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-verification-hash-key-for-tests-only")
class VerifiedStudentRewardTests(SessionFixture):
    def setUp(self):
        super().setUp()
        self.effective = datetime.combine(timezone.now().date()+timedelta(days=1), datetime.min.time(), tzinfo=dt_timezone.utc)
        self.policy = schedule_student_policy(university_id=self.university.pk, version=1, day_timezone="UTC",
            effective_from=self.effective, actor=self.admin, reason="Synthetic reviewed reward policy")
        self.now = self.effective+timedelta(hours=12)
        clock = patch("django.utils.timezone.now", return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)
        FeatureFlag.objects.filter(name="student_verification").update(enabled=True)
        self.verify(self.student, "synthetic-primary")
        FeatureFlag.objects.filter(name="student_return_rewards_v1").update(enabled=True)

    def verify(self, user, reference):
        request_email_verification(user)
        token = mail.outbox[-1].body.rsplit(" ", 1)[-1]
        confirm_email_verification(user, token)
        review_affiliation(user=user, actor=self.admin, university_id=self.university.pk, action="approve",
            reason="Synthetic approval; evidence stored separately", method="manual", identity_reference=reference)
        return token

    def new_student(self):
        get_user_model().objects.filter(pk=self.student.pk).update(date_joined=self.effective)
        self.student.refresh_from_db()
        return self.student

    def test_new_verified_welcome_once_and_daily_only_after_welcome_day(self):
        self.new_student()
        result = claim_student_rewards(self.student)
        self.assertEqual(result["status"], "welcome_awarded")
        self.assertEqual(result["awards"][0]["amount"], 50)
        self.assertEqual(claim_student_rewards(self.student)["status"], "welcome_day")
        with patch("django.utils.timezone.now", return_value=self.effective+timedelta(days=1)):
            first = claim_student_rewards(self.student)
            second = claim_student_rewards(self.student)
        self.assertEqual(first["awards"][0]["amount"], 5)
        self.assertEqual(second["status"], "already_claimed")
        self.assertEqual(first["awards"], second["awards"])
        self.assertEqual(get_balance(self.student), 55)
        self.assertEqual(get_lifetime_xp(self.student), 55)
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.student).count(), 2)

    def test_existing_accounts_require_dry_run_and_explicit_idempotent_backfill(self):
        self.assertEqual(claim_student_rewards(self.student)["status"], "backfill_required")
        plan, counts = preview_backfill(university_id=self.university.pk, actor=self.admin, reason="Synthetic private dry run")
        self.assertEqual(counts["eligible"], 1)
        self.assertEqual(get_balance(self.student), 0)
        with self.assertRaises(ValidationError):
            execute_backfill(plan_id=plan.pk, expected_hash="wrong", actor=self.admin, approval_reference="Synthetic authorization")
        args = dict(plan_id=plan.pk, expected_hash=plan.plan_hash, actor=self.admin, approval_reference="Synthetic local approval")
        self.assertEqual(execute_backfill(**args)["awarded"], 1)
        self.assertEqual(execute_backfill(**args)["replayed"], 1)
        self.assertEqual(get_balance(self.student), 50)
        self.assertTrue(AuditLog.objects.filter(action="xp.welcome.backfill.preview").exists())

    def test_changed_email_and_affiliation_holds_invalidate_a_reviewed_backfill(self):
        plan, _ = preview_backfill(university_id=self.university.pk, actor=self.admin, reason="Dry run")
        review_affiliation(user=self.student, actor=self.admin, university_id=self.university.pk, action="hold", reason="Synthetic suspicious-account review")
        self.assertEqual(execute_backfill(plan_id=plan.pk, expected_hash=plan.plan_hash, actor=self.admin, approval_reference="Approved")["awarded"], 0)
        self.assertEqual(claim_student_rewards(self.student)["status"], "review_hold")
        self.student.email = "changed@example.test"
        self.student.save()
        self.assertEqual(claim_student_rewards(self.student)["status"], "email_unverified")

    def test_duplicate_identity_or_email_blocks_rewards_without_banning_accounts(self):
        self.new_student()
        self.verify(self.peer, "synthetic-primary")
        self.assertEqual(claim_student_rewards(self.student)["status"], "duplicate_identity")
        self.assertEqual(get_balance(self.student), 0)
        self.assertTrue(self.student.is_active)
        StudentVerification.objects.filter(user=self.student).update(identity_fingerprint="unrelated")
        self.peer.email = self.student.email.upper()
        self.peer.save()
        self.assertEqual(eligibility(self.student), "duplicate_identity")

    def test_legacy_equivalent_is_reviewed_not_repaid_and_not_repriced(self):
        XPRule.objects.create(action_code="legacy_welcome", amount=40)
        entry = award_xp(self.student, action_code="legacy_welcome", source_feature="legacy", source_record_id="old").entry
        self.assertEqual(claim_student_rewards(self.student)["status"], "review_required")
        recognize_welcome(user=self.student, actor=self.admin, reason="Reviewed equivalent legacy award", equivalent_entry_id=entry.pk)
        self.assertEqual(claim_student_rewards(self.student)["status"], "welcome_day")
        self.assertEqual(get_balance(self.student), 40)
        entry.refresh_from_db()
        self.assertEqual(entry.amount, 40)

    def test_nonprivileged_and_foreign_review_are_rejected(self):
        with self.assertRaises(PermissionDenied):
            review_affiliation(user=self.student, actor=self.peer, university_id=self.university.pk,
                action="approve", reason="Untrusted", method="manual", identity_reference="forged")
        from core.models import University, Faculty
        other = University.objects.create(name="Foreign", code="foreign-review")
        foreign_faculty = Faculty.objects.create(name="Foreign faculty", university=other)
        self.peer.user_permissions.add(Permission.objects.get(codename="verify_student_affiliation"))
        UserProfile.objects.filter(user=self.peer).update(department=None, faculty=foreign_faculty)
        with self.assertRaises(PermissionDenied):
            review_affiliation(user=self.student, actor=self.peer, university_id=self.university.pk,
                action="hold", reason="Unauthorized cross-university")

    def test_tokens_are_hashed_owned_expiring_and_invalidated_by_email_change(self):
        challenge = EmailVerificationChallenge.objects.get(user=self.student)
        self.assertIsNotNone(challenge.used_at)
        with self.assertRaises(ValidationError):
            confirm_email_verification(self.student, "invalid-token"*4)
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(minutes=2)):
            request_email_verification(self.student)
            token = mail.outbox[-1].body.rsplit(" ", 1)[-1]
            self.assertNotEqual(EmailVerificationChallenge.objects.filter(user=self.student).latest("pk").token_hash, token)
            with self.assertRaises(ValidationError):
                confirm_email_verification(self.peer, token)
            self.student.email = "different@example.test"
            self.student.save()
            with self.assertRaises(ValidationError):
                confirm_email_verification(self.student, token)
        self.assertNotIn(token, str(list(AuditLog.objects.values("before", "after"))))

    def test_suspension_deletion_and_off_flags_fail_closed(self):
        self.new_student()
        FeatureFlag.objects.filter(name="student_return_rewards_v1").update(enabled=False)
        self.assertEqual(claim_student_rewards(self.student)["status"], "disabled")
        FeatureFlag.objects.filter(name="student_return_rewards_v1").update(enabled=True)
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic suspension")
        self.assertEqual(claim_student_rewards(self.student)["status"], "inactive")
        anonymise_user(self.student, actor=self.admin, reason="Synthetic deletion")
        self.assertFalse(EmailVerificationChallenge.objects.filter(user=self.student).exists())
        self.assertEqual(claim_student_rewards(self.student)["status"], "inactive")

    def test_claim_and_status_http_reject_client_authority_and_keep_proofs_private(self):
        self.new_student()
        response = self.client.post("/api/v1/me/rewards/check-in", {"amount": 9000}, format="json", HTTP_IDEMPOTENCY_KEY="forged")
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/api/v1/me/rewards/check-in", {}, format="json", HTTP_IDEMPOTENCY_KEY="verified-welcome")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["awards"][0]["amount"], 50)
        own = self.client.get("/api/v1/me/verification")
        self.assertEqual(own.status_code, 200)
        self.assertNotIn("fingerprint", str(own.data))
        self.assertNotIn("synthetic-primary", str(own.data))


    def test_policy_revision_preserves_welcome_and_uses_new_daily_amount(self):
        self.new_student()
        claim_student_rewards(self.student)
        next_policy = schedule_student_policy(university_id=self.university.pk, version=2, day_timezone="UTC",
            effective_from=self.effective+timedelta(days=2), actor=self.admin, reason="Reviewed synthetic revision",
            welcome_amount=60, daily_amount=8)
        with patch("django.utils.timezone.now", return_value=self.effective+timedelta(days=2, hours=1)):
            result = claim_student_rewards(self.student)
        self.assertEqual(result["awards"][0]["amount"], 8)
        self.assertEqual(XPLedgerEntry.objects.get(reason_code="student_welcome").amount, 50)
        self.assertEqual(XPLedgerEntry.objects.get(reason_code="daily_return").metadata["policy_id"], next_policy.pk)

    def test_welcome_daily_and_equivalents_are_excluded_from_live_and_new_archives(self):
        from leaderboards.tests.board_helpers import move, earn, season
        from leaderboards.boards import personal_board, BoardWindow
        from leaderboards.snapshots import archived_board
        from seasons.services import close_season
        self.new_student()
        move(self.student, self.department, when=self.now-timedelta(hours=1))
        claim_student_rewards(self.student)
        earn(self.student, 10, when=self.now, action_code="academic-test")
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(days=1)):
            claim_student_rewards(self.student)
        page = personal_board(scope="department", unit_id=self.department.pk, window=BoardWindow())
        self.assertEqual([entry.xp for entry in page.entries], [10])
        week = season("week", self.now-timedelta(days=1), self.now+timedelta(days=6))
        close_season(week, actor=self.admin, reason="Synthetic archive")
        archive = archived_board(season=week, scope="department", unit_id=self.department.pk)
        self.assertEqual([entry.xp for entry in archive.entries], [10])
        self.assertEqual(get_balance(self.student), 65)

    def test_claim_failure_rolls_back_award_and_mirror(self):
        self.new_student()
        with patch("xp.services.log_audit", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaises(RuntimeError):
                claim_student_rewards(self.student)
        self.assertEqual(get_balance(self.student), 0)
        self.student.userprofile.refresh_from_db()
        self.assertEqual(self.student.userprofile.points, 0)

    def test_email_verification_and_affiliation_approval_can_award_new_verified_students(self):
        self.new_student()
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(minutes=2)):
            request_email_verification(self.student)
            token = mail.outbox[-1].body.rsplit(" ", 1)[-1]
            confirm_email_verification(self.student, token)
        self.assertEqual(get_balance(self.student), 50)
        review_affiliation(user=self.student, actor=self.admin, university_id=self.university.pk, action="approve",
            reason="Rechecked", method="validated_student_id", identity_reference="synthetic-primary")
        self.assertEqual(get_balance(self.student), 50)


    def test_existing_other_xp_does_not_reduce_welcome_entitlement(self):
        from xp.tests.helpers import give_points
        give_points(self.student, 20)
        plan, _ = preview_backfill(university_id=self.university.pk, actor=self.admin, reason="Review existing earned XP")
        execute_backfill(plan_id=plan.pk, expected_hash=plan.plan_hash, actor=self.admin, approval_reference="Synthetic authorized backfill")
        self.assertEqual(get_balance(self.student), 70)

    def test_expired_email_token_is_never_accepted(self):
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(minutes=2)):
            request_email_verification(self.student)
            token = mail.outbox[-1].body.rsplit(" ", 1)[-1]
        with patch("django.utils.timezone.now", return_value=self.now+timedelta(minutes=17)):
            with self.assertRaises(ValidationError):
                confirm_email_verification(self.student, token)


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from core.models import University, Faculty
from xp.tests.helpers import make_student, make_admin
from accounts.student_verification import fingerprint


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL row locks")
@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-verification-hash-key-for-tests-only")
class StudentRewardConcurrencyTests(TransactionTestCase):
    def test_parallel_welcome_and_daily_claims_are_once_only(self):
        student, admin = make_student("return-race"), make_admin("return-race-admin")
        university = University.objects.create(name="Synthetic return race", code="return-race")
        faculty = Faculty.objects.create(name="Synthetic faculty", university=university)
        UserProfile.objects.filter(user=student).update(faculty=faculty)
        future = datetime.combine(timezone.now().date()+timedelta(days=1), datetime.min.time(), tzinfo=dt_timezone.utc)
        schedule_student_policy(university_id=university.pk, version=1, day_timezone="UTC", effective_from=future,
            actor=admin, reason="Synthetic reviewed policy")
        get_user_model().objects.filter(pk=student.pk).update(date_joined=future)
        StudentVerification.objects.create(user=student, university=university, email_fingerprint=fingerprint("email", student.email),
            email_verified_at=future, identity_fingerprint="synthetic-private-evidence", affiliation_active=True, approved_by=admin, approved_at=future)
        FeatureFlag.objects.update_or_create(name="student_return_rewards_v1", defaults={"enabled": True})
        def race(when):
            barrier = Barrier(2)
            def claim(index):
                close_old_connections()
                try:
                    barrier.wait(timeout=15)
                    return claim_student_rewards(student)["status"]
                finally:
                    close_old_connections()
            with patch("django.utils.timezone.now", return_value=when), ThreadPoolExecutor(max_workers=2) as pool:
                return sorted(pool.map(claim, [1, 2]))
        self.assertEqual(race(future+timedelta(hours=1)), ["welcome_awarded", "welcome_day"])
        self.assertEqual(race(future+timedelta(days=1)), ["already_claimed", "daily_awarded"])
        self.assertEqual(XPLedgerEntry.objects.filter(user=student).count(), 2)
        self.assertEqual(get_balance(student), 55)
