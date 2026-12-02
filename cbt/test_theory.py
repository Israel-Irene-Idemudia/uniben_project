"""Reconstructed after crash: original all-NUL file preserved in .recovery."""
from unittest.mock import patch
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from common.exceptions import ConflictError
from common.models import FeatureFlag
from xp.models import XPLedgerEntry
from .test_past_questions_sessions import SessionFixture
from .models import TheorySubmission, TheoryGrade
from . import theory


class HumanTheoryRecoveryTests(SessionFixture):
    def setUp(self):
        super().setUp()
        FeatureFlag.objects.update_or_create(name="theory_marking_v1", defaults={"enabled": True, "audience": "all"})
        self.question_row = self.question(100, qtype="text")
        # Superusers still require a university context for private theory work.
        from accounts.models import UserProfile
        UserProfile.objects.update_or_create(user=self.admin, defaults={"department": self.department, "faculty": self.department.faculty})
        self.rubric = theory.approve_rubric(actor=self.admin, question_id=self.question_row.pk,
            criteria=[{"id": "a", "label": "Reasoning", "max_marks": "5", "guidance": "Explain reasoning"}],
            reason="Synthetic approved rubric")

    def submitted(self):
        session = theory.start_practice(student=self.student, rubric_ids=[self.rubric.pk])
        theory.save_response(student=self.student, session_id=session.pk, question_id=self.question_row.pk, response="Synthetic reasoning")
        theory.submit(student=self.student, session_id=session.pk)
        return session, TheorySubmission.objects.get(answer__session=session)

    def grade(self, row, score="3"):
        return theory.grade(actor=self.admin, submission_id=row.pk, scores={"a": score}, feedback="Human feedback", reason="Synthetic review")

    def test_submission_retry_and_verified_only_review(self):
        session, row = self.submitted()
        theory.submit(student=self.student, session_id=session.pk)
        self.assertEqual(TheorySubmission.objects.count(), 1)
        grade = self.grade(row)
        pending = theory.review(student=self.student, session_id=session.pk)["answers"][0]
        self.assertIsNone(pending["score"])
        self.assertIsNone(pending["feedback"])
        verified = theory.verify(actor=self.admin, submission_id=row.pk, grade_id=grade.pk, reason="Human verification")
        again = theory.verify(actor=self.admin, submission_id=row.pk, grade_id=grade.pk, reason="Human verification")
        self.assertEqual(verified.pk, again.pk)
        result = theory.review(student=self.student, session_id=session.pk)
        self.assertFalse(result["is_official"])
        self.assertEqual(result["answers"][0]["score"], "3.00")
        self.assertFalse(XPLedgerEntry.objects.filter(source_feature="tournaments").exists())

    def test_incomplete_response_rolls_back_and_submission_is_frozen(self):
        session = theory.start_practice(student=self.student, rubric_ids=[self.rubric.pk])
        with self.assertRaises(ValidationError):
            theory.submit(student=self.student, session_id=session.pk)
        self.assertFalse(TheorySubmission.objects.exists())
        theory.save_response(student=self.student, session_id=session.pk, question_id=self.question_row.pk, response="Complete")
        theory.submit(student=self.student, session_id=session.pk)
        with self.assertRaises(ConflictError):
            theory.save_response(student=self.student, session_id=session.pk, question_id=self.question_row.pk, response="Edited")

    def test_appeal_keeps_original_and_records_verified_correction(self):
        session, row = self.submitted()
        original = theory.verify(actor=self.admin, submission_id=row.pk, grade_id=self.grade(row).pk, reason="Verified original")
        appeal = theory.appeal(student=self.student, submission_id=row.pk, verification_id=original.pk, message="Please review reasoning")
        replacement = theory.verify(actor=self.admin, submission_id=row.pk, grade_id=self.grade(row, "4").pk, reason="Verified correction")
        resolution = theory.resolve(actor=self.admin, submission_id=row.pk, appeal_id=appeal.pk, outcome="upheld", replacement_id=replacement.pk, reason="Human appeal decision")
        self.assertEqual(resolution.replacement_id, replacement.pk)
        self.assertEqual(row.verifications.count(), 2)
        self.assertEqual(TheoryGrade.objects.count(), 2)

    def test_owner_and_university_boundaries(self):
        session, row = self.submitted()
        with self.assertRaises(NotFound):
            theory.review(student=self.peer, session_id=session.pk)
        with self.assertRaises(PermissionDenied):
            theory.grade(actor=self.student, submission_id=row.pk, scores={"a": "5"}, feedback="Self grade", reason="Invalid")
        from accounts.models import UserProfile
        UserProfile.objects.filter(user=self.peer).update(department=None, faculty=None)
        with self.assertRaises(ValidationError):
            theory.start_practice(student=self.peer, rubric_ids=[self.rubric.pk])

    def test_invalid_marks_and_stale_grades_are_rejected(self):
        _, row = self.submitted()
        for score in (True, 1.0, "NaN", "-1", "5.01", "1.001"):
            with self.subTest(score=score), self.assertRaises(ValidationError):
                self.grade(row, score)
        old = self.grade(row)
        self.grade(row, "4")
        with self.assertRaises(ConflictError):
            theory.verify(actor=self.admin, submission_id=row.pk, grade_id=old.pk, reason="Stale")

    def test_disabled_flag_and_ai_permission_fail_closed(self):
        session, _ = self.submitted()
        with patch("aiassistant.gateway.invoke") as invoke:
            with self.assertRaises(NotFound):
                theory.provisional_feedback(student=self.student, session_id=session.pk, question_id=self.question_row.pk)
            invoke.assert_not_called()
        FeatureFlag.objects.filter(name="theory_marking_v1").update(enabled=False)
        with self.assertRaises(NotFound):
            theory.review(student=self.student, session_id=session.pk)
