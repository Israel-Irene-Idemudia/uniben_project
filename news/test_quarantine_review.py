from unittest import mock
from django.utils import timezone
from common.exceptions import ConflictError
from common.models import ImmutableRecordError
from leaderboards.tests.board_helpers import earn
from leaderboards.boards import personal_board, BoardWindow
from xp.services import get_balance, get_lifetime_xp
from xp.quarantine import quarantine_award
from .quarantine_review import review_quarantine
from .models import QuarantineReview
from .test_publication import NewsFixture


class QuarantineReviewTests(NewsFixture):
    def case(self):
        entry = earn(self.user, 9, when=timezone.now())
        return entry, quarantine_award(entry, actor=self.admin, reason="Synthetic review fixture")

    def board(self):
        return personal_board(scope="university", unit_id=self.world["u1"].pk, window=BoardWindow(), viewer_id=self.user.pk)

    def test_clear_restores_live_board_without_changing_ledger_balance_or_level_xp(self):
        entry, case = self.case()
        before = get_balance(self.user), get_lifetime_xp(self.user)
        self.assertEqual(self.board().total, 0)
        review = review_quarantine(case.pk, actor=self.admin, outcome="clear", reason="Synthetic authorised clear")
        self.assertEqual(self.board().total, 1)
        self.assertEqual((get_balance(self.user), get_lifetime_xp(self.user)), before)
        self.assertEqual(review_quarantine(case.pk, actor=self.admin, outcome="clear", reason="Retry").pk, review.pk)
        with self.assertRaises(ConflictError):
            review_quarantine(case.pk, actor=self.admin, outcome="confirm", reason="Overwrite")
        with self.assertRaises(ImmutableRecordError):
            review.delete()

    def test_confirmation_keeps_exclusion_and_queue_is_restricted(self):
        entry, case = self.case()
        self.assertEqual(self.client.get("/api/v1/moderation/quarantines").status_code, 403)
        self.client.force_authenticate(self.admin)
        self.assertEqual(len(self.client.get("/api/v1/moderation/quarantines").data["results"]), 1)
        review_quarantine(case.pk, actor=self.admin, outcome="confirm", reason="Synthetic reviewed hold")
        self.assertEqual(self.board().total, 0)
        self.assertEqual(self.client.get("/api/v1/moderation/quarantines").data["results"], [])

    def test_audit_failure_rolls_back_clear_and_review(self):
        entry, case = self.case()
        with mock.patch("news.quarantine_review.log_audit", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaises(RuntimeError):
                review_quarantine(case.pk, actor=self.admin, outcome="clear", reason="Synthetic")
        case.refresh_from_db()
        self.assertEqual(case.state, "quarantined")
        self.assertFalse(QuarantineReview.objects.exists())


    def test_authorized_rereview_retains_original_verdict_and_restores_live_scoring(self):
        from .quarantine_review import rereview_quarantine
        from .models import QuarantineReReview
        entry, case = self.case()
        original = review_quarantine(case.pk, actor=self.admin, outcome="confirm", reason="Initial reviewed allegation")
        newer = rereview_quarantine(case.pk, actor=self.admin, outcome="clear", reason="Authorized new evidence overturned allegation")
        self.assertEqual(QuarantineReview.objects.get(pk=original.pk).outcome, "confirm")
        self.assertEqual(QuarantineReReview.objects.get(pk=newer.pk).outcome, "clear")
        self.assertEqual(self.board().total, 1)
        self.assertEqual(get_balance(self.user), 9)
        self.assertEqual(rereview_quarantine(case.pk, actor=self.admin, outcome="clear", reason="Retry").pk, newer.pk)


    def test_rereview_admin_is_university_scoped(self):
        from django.contrib import admin
        from django.test import RequestFactory
        from core.models import University, Faculty
        from accounts.models import UserProfile
        from xp.tests.helpers import make_student
        from .models import QuarantineReReview
        from .quarantine_review import rereview_quarantine
        entry, case = self.case()
        review_quarantine(case.pk, actor=self.admin, outcome="confirm", reason="Initial review")
        row = rereview_quarantine(case.pk, actor=self.admin, outcome="clear", reason="Authorized reviewed correction")
        operator = admin.site._registry[QuarantineReReview]
        request = RequestFactory().get("/admin/")
        request.user = self.user
        self.assertTrue(operator.get_queryset(request).filter(pk=row.pk).exists())
        other = University.objects.create(name="Other", code="rereview-other")
        faculty = Faculty.objects.create(name="Other faculty", university=other)
        user = make_student("rereview-foreign-operator")
        UserProfile.objects.filter(user=user).update(faculty=faculty, department=None)
        request.user = user
        self.assertFalse(operator.get_queryset(request).filter(pk=row.pk).exists())
