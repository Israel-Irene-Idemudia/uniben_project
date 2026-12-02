from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from accounts.models import UserProfile
from accounts.student_verification import request_email_verification, confirm_email_verification, review_affiliation
from common.exceptions import ConflictError
from common.models import FeatureFlag, ImmutableRecordError
from xp.models import XPLedgerEntry
from xp.services import get_balance, get_lifetime_xp, spend_points
from xp.tests.helpers import make_student
from .models import (Answer, Tournament, TournamentEntry, TournamentAnomaly, TournamentResultVersion,
    TournamentScoreCorrection, TournamentRewardMovement, TournamentRewardSettlement)
from .past_questions_services import save_answer
from .tournaments import (create_tournament, publish_tournament, enter_tournament, submit_entry, review_integrity,
    publish_provisional, finalize_tournament, settle_rewards, submit_appeal, resolve_appeal, correct_score,
    publish_final_correction, approve_accommodation, integrity_status)
from .test_past_questions_sessions import SessionFixture


@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-verification-hash-key-for-tests-only")
class OfficialTournamentTests(SessionFixture):
    def setUp(self):
        super().setUp()
        self.now = timezone.now()
        clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.questions += [self.question(index) for index in range(8, 26)]
        self.third = make_student("tournament-third")
        UserProfile.objects.filter(user=self.third).update(department=self.department, faculty=self.department.faculty)
        for index, user in enumerate((self.student, self.peer, self.third)):
            request_email_verification(user)
            confirm_email_verification(user, mail.outbox[-1].body.rsplit(" ", 1)[-1])
            review_affiliation(user=user, actor=self.admin, university_id=self.university.pk, action="approve", method="manual",
                identity_reference=f"tournament-identity-{index}", reason="Synthetic authorized university approval")
        FeatureFlag.objects.filter(name__in=["tournaments_v1", "official_tournament_rewards_v1"]).update(enabled=True)
        self.tournament = create_tournament(actor=self.admin, university=self.university, course=self.course,
            name="Synthetic official weekly", kind="weekly_subject", starts_at=self.now+timedelta(days=1),
            ends_at=self.now+timedelta(days=1, hours=2), blueprint={"Synthetic label": 20},
            question_ids=[q.pk for q in self.questions], reason="Synthetic reviewed official configuration")
        publish_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic reviewed bank publication")
        self.now = self.tournament.starts_at+timedelta(minutes=1)

    def attempt(self, user=None, score=20, complete=True):
        user = user or self.student
        entry = enter_tournament(student=user, tournament_id=self.tournament.pk)
        for index, answer in enumerate(entry.session.answers.all()):
            if not complete and index >= score:
                continue
            selected = answer.snapshot["correct_option_ids"] if index < score else [next(o["id"] for o in answer.snapshot["options"] if o["id"] not in answer.snapshot["correct_option_ids"])]
            save_answer(student=user, session_id=entry.session_id, question_id=answer.question_id, data={"selected_option_ids": selected})
        session = submit_entry(student=user, tournament_id=self.tournament.pk, data={})
        self.assertEqual(int(session.result["score"]), score)
        return TournamentEntry.objects.select_related("session", "user").get(pk=entry.pk)

    def provisional(self, entries):
        for entry in entries:
            review_integrity(entry_id=entry.pk, actor=self.admin, verdict="cleared", reason="Synthetic completed integrity review")
        self.now = self.tournament.ends_at+timedelta(seconds=1)
        return publish_provisional(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic provisional publication")

    def finalize(self, entries):
        result = self.provisional(entries)
        self.now = result.appeal_deadline
        return finalize_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic final approval")

    def test_twenty_unit_mark_questions_reconnect_and_no_legacy_competitive_xp(self):
        entry = enter_tournament(student=self.student, tournament_id=self.tournament.pk)
        original_deadline = entry.session.deadline
        self.now += timedelta(minutes=2)
        replay = enter_tournament(student=self.student, tournament_id=self.tournament.pk)
        self.assertEqual(replay.pk, entry.pk)
        self.assertEqual(replay.session.deadline, original_deadline)
        self.assertEqual(entry.session.answers.count(), 20)
        self.assertTrue(all(answer.snapshot["marks"] == "1" for answer in entry.session.answers.all()))
        self.assertEqual(TournamentEntry.objects.filter(user=self.student).count(), 1)
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.student).count(), 0)
        with self.assertRaises(ImmutableRecordError):
            self.tournament.config = {}
            self.tournament.save()

    def test_tied_ranks_finalize_after_72_hours_and_settle_exactly_once(self):
        entries = [self.attempt(self.student, 20), self.attempt(self.peer, 20), self.attempt(self.third, 18)]
        self.assertFalse(XPLedgerEntry.objects.exists())
        result = self.provisional(entries)
        self.assertEqual([row["rank"] for row in result.entries], [1,1,3])
        with self.assertRaises(ConflictError):
            finalize_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Too early")
        self.now = result.appeal_deadline
        final = finalize_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Reviewed final")
        self.assertEqual(final.phase, "finalized")
        counts = settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic verified payout")
        self.assertEqual(counts["applied"], 6)
        self.assertEqual([get_balance(user) for user in (self.student, self.peer, self.third)], [40,40,20])
        settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Safe retry")
        self.assertEqual(XPLedgerEntry.objects.count(), 6)
        self.assertEqual(TournamentRewardMovement.objects.count(), 6)

    def test_incomplete_submissions_score_skips_but_no_completion_xp(self):
        entry = self.attempt(score=3, complete=False)
        self.assertFalse(entry.session.result["completion_eligible"])
        self.finalize([entry])
        settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Reviewed incomplete placement")
        self.assertEqual(get_balance(self.student), 30)
        self.assertFalse(XPLedgerEntry.objects.filter(user=self.student, reason_code="official_tournament_completion").exists())

    def test_appeals_block_finalization_and_corrections_preserve_original_scores(self):
        entry = self.attempt(score=15)
        first = self.provisional([entry])
        appeal = submit_appeal(student=self.student, tournament_id=self.tournament.pk, message="Private synthetic marking concern")
        self.now = first.appeal_deadline
        with self.assertRaises(ConflictError):
            finalize_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Pending appeal")
        resolve_appeal(appeal_id=appeal.pk, actor=self.admin, outcome="upheld", corrected_score=17, reason="Authorized source-key correction")
        second = publish_provisional(tournament_id=self.tournament.pk, actor=self.admin, reason="Corrected provisional publication")
        self.assertEqual(second.entries[0]["score"], 17)
        self.assertEqual(TournamentResultVersion.objects.get(pk=first.pk).entries[0]["score"], 15)
        entry.session.refresh_from_db()
        self.assertEqual(int(entry.session.result["score"]), 15)
        self.assertEqual(TournamentScoreCorrection.objects.get(entry=entry).original_score, 15)
        with self.assertRaises(ConflictError):
            finalize_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="New version window still open")
        self.now = second.appeal_deadline
        self.assertEqual(finalize_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Corrected final").entries[0]["score"], 17)

    def test_post_final_score_correction_uses_compensating_ledger_movements(self):
        entries = [self.attempt(self.student, 20), self.attempt(self.peer, 18)]
        original = self.finalize(entries)
        settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Initial final payout")
        self.assertEqual([get_balance(user) for user in (self.student,self.peer)], [40,30])
        correct_score(entry_id=entries[0].pk, corrected_score=15, actor=self.admin, reason="Authorized exceptional correction")
        corrected = publish_final_correction(tournament_id=self.tournament.pk, actor=self.admin, reason="Exceptional final ranking revision")
        settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Compensate revised official placement")
        self.assertEqual([get_balance(user) for user in (self.student,self.peer)], [30,40])
        self.assertTrue(XPLedgerEntry.objects.filter(kind="adjustment", amount=-30).exists())
        self.assertEqual(TournamentResultVersion.objects.get(pk=original.pk).entries[0]["score"], 20)
        self.assertGreater(corrected.version, original.version)
        self.assertEqual(get_lifetime_xp(self.student), 30)

    def test_reward_rollout_is_independent_of_result_publication(self):
        entry = self.attempt(score=0)
        self.finalize([entry])
        FeatureFlag.objects.filter(name="official_tournament_rewards_v1").update(enabled=False)
        with self.assertRaises(ConflictError):
            settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Rewards not activated")
        self.assertEqual(get_balance(self.student), 0)

    def test_expired_attempt_cannot_get_official_score_or_completion_xp(self):
        entry = enter_tournament(student=self.student, tournament_id=self.tournament.pk)
        self.now = entry.session.deadline
        session = submit_entry(student=self.student, tournament_id=self.tournament.pk, data={})
        self.assertEqual(session.status, "expired")
        self.now = self.tournament.ends_at
        result = publish_provisional(tournament_id=self.tournament.pk, actor=self.admin, reason="No submitted official results")
        self.assertEqual(result.entries, [])
        self.assertEqual(get_balance(self.student), 0)

    def test_staff_and_student_http_contracts_hide_keys_and_other_students_identities(self):
        entry = self.attempt(score=18)
        result = self.provisional([entry])
        self.client.force_authenticate(self.peer)
        response = self.client.get(f"/api/v1/tournaments/{self.tournament.pk}/standings")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["entries"][0]["participant"])
        self.assertNotIn("user_id", str(response.data))
        self.assertEqual(self.client.get(f"/api/v1/tournaments/entries/{entry.pk}/review").status_code, 403)
        self.client.force_authenticate(self.student)
        response = self.client.post(f"/api/v1/tournaments/{self.tournament.pk}/enter", {}, format="json", HTTP_IDEMPOTENCY_KEY="reconnect")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("correct_option_ids", str(response.data))
        self.assertNotIn("PRIVATE_GUIDE", str(response.data))
        self.assertEqual(response.data["session"]["id"], str(entry.session_id))


    def test_redeemed_reward_correction_stays_pending_and_reversal_restores_scoring(self):
        entries = [self.attempt(self.student, 20), self.attempt(self.peer, 18)]
        self.finalize(entries)
        settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Initial verified awards")
        spend_points(self.student, cost=39, reason_code="reward_redeem", source_feature="test", idempotency_key="spent-award")
        correct_score(entry_id=entries[0].pk, corrected_score=15, actor=self.admin, reason="Exceptional reviewed revision")
        publish_final_correction(tournament_id=self.tournament.pk, actor=self.admin, reason="Publish revised ranks")
        counts = settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Pending compensation review")
        self.assertEqual(counts["pending_balance"], 1)
        self.assertEqual(get_balance(self.student), 1)
        placement = XPLedgerEntry.objects.get(user=self.student, reason_code="official_tournament_placement")
        self.assertTrue(placement.quarantines.filter(state="quarantined").exists())
        # New evidence restores the original result. No extra XP is minted;
        # only this workflow's now-safe exclusion is cleared with audit.
        correct_score(entry_id=entries[0].pk, corrected_score=20, actor=self.admin, reason="Overturned allegation, original score verified")
        publish_final_correction(tournament_id=self.tournament.pk, actor=self.admin, reason="Restore legitimate official ranking")
        settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Restore verified scoring without duplicate funds")
        self.assertEqual(get_balance(self.student), 1)
        self.assertFalse(placement.quarantines.filter(state="quarantined").exists())
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.student, reason_code="official_tournament_placement").count(), 1)

    def test_preapproved_accommodation_preserves_timer_and_cannot_change_mid_tournament(self):
        self.now = self.tournament.starts_at-timedelta(minutes=5)
        approve_accommodation(tournament_id=self.tournament.pk, user=self.student, extra_seconds=300,
            actor=self.admin, reason="Approved accessible duration")
        self.now = self.tournament.starts_at
        entry = enter_tournament(student=self.student, tournament_id=self.tournament.pk)
        self.assertEqual(entry.session.deadline-entry.session.started_at, timedelta(seconds=1500))
        with self.assertRaises(ConflictError):
            approve_accommodation(tournament_id=self.tournament.pk, user=self.peer, extra_seconds=300,
                actor=self.admin, reason="Cannot change after start")

    def test_suspended_participant_can_appeal_but_cannot_enter_or_submit(self):
        from accounts.account_state import set_account_state, SUSPENDED
        entry = self.attempt()
        self.provisional([entry])
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic account review")
        self.client.force_authenticate(self.student)
        response = self.client.post(f"/api/v1/tournaments/{self.tournament.pk}/appeals", {"message": "Private appeal during suspension"},
            format="json", HTTP_IDEMPOTENCY_KEY="suspended-appeal")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.post(f"/api/v1/tournaments/{self.tournament.pk}/enter", {}, format="json", HTTP_IDEMPOTENCY_KEY="blocked-enter").status_code, 403)

    def test_later_anomaly_requires_a_new_review_even_with_equal_clock_timestamps(self):
        entry = self.attempt()
        review_integrity(entry_id=entry.pk, actor=self.admin, verdict="cleared", reason="Initial review")
        TournamentAnomaly.objects.create(entry=entry, code="synthetic_new_evidence", evidence={"synthetic": True})
        self.assertEqual(integrity_status(entry), "pending")
        self.now = self.tournament.ends_at
        with self.assertRaises(ConflictError):
            publish_provisional(tournament_id=self.tournament.pk, actor=self.admin, reason="Investigation still open")
        review_integrity(entry_id=entry.pk, actor=self.admin, verdict="cleared", reason="New evidence reviewed")
        self.assertEqual(integrity_status(entry), "cleared")

    def test_reward_rollout_cohort_is_checked_per_recipient_not_the_operator(self):
        entries = [self.attempt(self.student), self.attempt(self.peer)]
        self.finalize(entries)
        flag = FeatureFlag.objects.get(name="official_tournament_rewards_v1")
        flag.audience = "cohort"
        flag.save()
        flag.users.add(self.student)
        counts = settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Approved synthetic recipient cohort")
        self.assertEqual(counts["skipped_rollout"], 2)
        self.assertEqual(get_balance(self.student), 40)
        self.assertEqual(get_balance(self.peer), 0)


    def test_post_final_anomaly_holds_payout_and_cannot_clear_unsubmitted_attempts(self):
        entry = enter_tournament(student=self.student, tournament_id=self.tournament.pk)
        with self.assertRaises(ConflictError):
            review_integrity(entry_id=entry.pk, actor=self.admin, verdict="cleared", reason="Premature review")
        entry = self.attempt()
        self.finalize([entry])
        TournamentAnomaly.objects.create(entry=entry, code="new_post_final_evidence", evidence={"synthetic": True})
        counts = settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="New evidence must be reviewed")
        self.assertEqual(counts["pending_integrity"], 2)
        self.assertEqual(get_balance(self.student), 0)
        review_integrity(entry_id=entry.pk, actor=self.admin, verdict="cleared", reason="New evidence reviewed")
        settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Pay only after resolved integrity")
        self.assertEqual(get_balance(self.student), 40)


    def test_audit_failure_rolls_back_awards_movements_and_profile_mirror(self):
        entry = self.attempt()
        self.finalize([entry])
        with patch("xp.services.log_audit", side_effect=RuntimeError("Synthetic audit failure")):
            with self.assertRaises(RuntimeError):
                settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Atomic settlement failure")
        self.assertEqual(get_balance(self.student), 0)
        self.assertFalse(TournamentRewardMovement.objects.exists())
        self.assertFalse(TournamentRewardSettlement.objects.exists())
        self.student.userprofile.refresh_from_db()
        self.assertEqual(self.student.userprofile.points, 0)

    def test_authored_fast_submission_detector_never_automatically_bans(self):
        # A new organizer-authored threshold, not a seeded product assumption.
        self.now = self.tournament.starts_at-timedelta(hours=1)
        row = create_tournament(actor=self.admin, university=self.university, course=self.course,
            name="Authored detector", kind="weekly_subject", starts_at=self.tournament.starts_at,
            ends_at=self.tournament.ends_at, blueprint={"Synthetic label": 20}, question_ids=[q.pk for q in self.questions],
            reason="Explicit synthetic detector approval", minimum_submission_seconds=60)
        publish_tournament(tournament_id=row.pk, actor=self.admin, reason="Reviewed detector configuration")
        self.tournament = row
        self.now = row.starts_at
        entry = self.attempt()
        self.assertTrue(entry.anomalies.filter(code="authored_fast_submission").exists())
        self.assertEqual(integrity_status(entry), "pending")
        from accounts.account_state import get_account_state
        self.assertEqual(get_account_state(self.student), "active")


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from accounts.models import StudentVerification
from accounts.student_verification import fingerprint
from core.models import University, Faculty, Department, Level, Course
from .models import Question, Option, Exam, ExamQuestion
from xp.tests.helpers import make_admin


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL row locks")
@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-verification-hash-key-for-tests-only")
class TournamentConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.now = timezone.now()
        clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.admin, self.student = make_admin("tournament-race-admin"), make_student("tournament-race")
        university = University.objects.create(name="Synthetic tournament race", code="tournament-race")
        faculty = Faculty.objects.create(name="Synthetic faculty", university=university)
        department = Department.objects.create(name="Synthetic department", faculty=faculty)
        level = Level.objects.create(name="Synthetic level", department=department)
        course = Course.objects.create(code="RACE101", title="Synthetic", level=level)
        UserProfile.objects.filter(user=self.student).update(faculty=faculty, department=department)
        StudentVerification.objects.create(user=self.student, university=university, affiliation_active=True,
            identity_fingerprint="synthetic-private-evidence", approved_by=self.admin, approved_at=self.now,
            email_fingerprint=fingerprint("email", self.student.email), email_verified_at=self.now)
        exam = Exam.objects.create(title="Synthetic published bank", course=course, is_published=True)
        question_ids = []
        for index in range(20):
            question = Question.objects.create(text=f"Synthetic {index}", qtype="mcq", difficulty="Authored", rights_status="cleared")
            Option.objects.create(question=question, text="A", is_correct=True)
            Option.objects.create(question=question, text="B", is_correct=False)
            ExamQuestion.objects.create(exam=exam, question=question)
            question_ids.append(question.pk)
        FeatureFlag.objects.filter(name__in=["tournaments_v1", "official_tournament_rewards_v1"]).update(enabled=True)
        self.tournament = create_tournament(actor=self.admin, university=university, course=course, name="Synthetic race",
            kind="weekly_subject", starts_at=self.now+timedelta(days=1), ends_at=self.now+timedelta(days=1,hours=1),
            blueprint={"Authored":20}, question_ids=question_ids, reason="Synthetic race fixture")
        publish_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic bank publication")
        self.now = self.tournament.starts_at

    def race(self, function):
        barrier = Barrier(2)
        def work(index):
            close_old_connections()
            try:
                barrier.wait(timeout=15)
                return function()
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(work, [1,2]))

    def test_parallel_start_reconnects_to_one_official_attempt(self):
        ids = self.race(lambda: enter_tournament(student=self.student, tournament_id=self.tournament.pk).pk)
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(TournamentEntry.objects.count(), 1)
        self.assertEqual(Answer.objects.count(), 20)

    def test_parallel_settlement_cannot_duplicate_rewards(self):
        entry = enter_tournament(student=self.student, tournament_id=self.tournament.pk)
        for answer in entry.session.answers.all():
            save_answer(student=self.student, session_id=entry.session_id, question_id=answer.question_id,
                data={"selected_option_ids": answer.snapshot["correct_option_ids"]})
        submit_entry(student=self.student, tournament_id=self.tournament.pk, data={})
        review_integrity(entry_id=entry.pk, actor=self.admin, verdict="cleared", reason="Synthetic review")
        self.now = self.tournament.ends_at
        provisional = publish_provisional(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic publication")
        self.now = provisional.appeal_deadline
        finalize_tournament(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic final")
        self.race(lambda: settle_rewards(tournament_id=self.tournament.pk, actor=self.admin, reason="Synthetic concurrent settlement"))
        self.assertEqual(get_balance(self.student), 40)
        self.assertEqual(XPLedgerEntry.objects.filter(user=self.student).count(), 2)
