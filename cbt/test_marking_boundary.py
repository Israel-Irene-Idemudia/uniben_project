"""No workflow approval is implied by the reserved pending marking record."""
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import RequestFactory

from common.exceptions import ConflictError
from xp.models import XPLedgerEntry
from .models import Answer, MarkingTask, PastQuestionsSession
from .past_questions_competitive import submit_competitive
from .past_questions_practice import submit_practice
from .test_past_questions_sessions import SessionFixture


class MarkingBoundaryTests(SessionFixture):
    def test_theory_and_mixed_configuration_remain_disabled_in_both_modes(self):
        for mode in ("practice", "competitive"):
            for format in ("theory", "mixed"):
                response = self.start({"mode": mode, "format": format, "time_limit_seconds": 300}, key=f"disabled-{mode}-{format}")
                self.assertEqual(response.status_code, 400)
        self.assertFalse(PastQuestionsSession.objects.exists())
        self.assertFalse(MarkingTask.objects.exists())

    def test_reserved_tasks_are_pending_only_and_protect_theory_source(self):
        response = self.start()
        answer = Answer.objects.filter(session_id=response.data["id"]).first()
        with self.assertRaises(ValidationError):
            MarkingTask.objects.create(answer=answer)
        # Synthetic future theory record, unreachable through current APIs.
        answer.snapshot = {**answer.snapshot, "qtype": "text"}
        answer.save()
        task = MarkingTask.objects.create(answer=answer)
        self.assertEqual(task.state, "pending")
        with self.assertRaises(ProtectedError):
            answer.delete()
        with transaction.atomic():
            with self.assertRaises(IntegrityError):
                MarkingTask.objects.filter(pk=task.pk).update(state="final")
        task.refresh_from_db()
        self.assertEqual(task.state, "pending")
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_forged_theory_snapshot_cannot_be_finalised_or_rewarded(self):
        for mode, submitter in [("practice", submit_practice), ("competitive", submit_competitive)]:
            response = self.start({"mode": mode, "question_count": 1, "time_limit_seconds": 300}, key=f"synthetic-{mode}")
            answer = Answer.objects.get(session_id=response.data["id"])
            self.assertEqual(self.answer(response, answer.snapshot["correct_option_ids"], key="before-corruption").status_code, 200)
            answer.refresh_from_db()
            answer.snapshot = {**answer.snapshot, "qtype": "text"}
            answer.save()
            with self.assertRaises(ConflictError):
                submitter(student=self.student, session_id=response.data["id"], data={})
            session = PastQuestionsSession.objects.get(pk=response.data["id"])
            self.assertEqual(session.status, "in_progress")
            self.assertEqual(session.result, {})
        self.assertFalse(XPLedgerEntry.objects.exists())

    def test_admin_cannot_enable_create_edit_delete_or_assign_marking(self):
        request = RequestFactory().get("/admin/tps/cbt/markingtask/")
        request.user = self.admin
        model_admin = admin.site._registry[MarkingTask]
        self.assertFalse(model_admin.has_add_permission(request))
        self.assertFalse(model_admin.has_change_permission(request))
        self.assertFalse(model_admin.has_delete_permission(request))
