from copy import deepcopy
from datetime import datetime, timedelta, timezone as dt_timezone
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import patch
from django.core import mail
from django.test import override_settings
from accounts.models import StudentEligibilityEvent, UserProfile
from accounts.student_verification import request_email_verification, confirm_email_verification, review_affiliation
from cbt.test_past_questions_sessions import SessionFixture
from cbt import test_past_questions_practice as practice_fixtures
from common.models import FeatureFlag, ImmutableRecordError
from core.models import Department, Faculty, University
from leaderboards.activity_collective import V1_POLICIES, record_activity, calculate, review_activity, correct_archive, rank_rows
from leaderboards.collective import approve_rule_set, bind_season_rules, collective_board
from leaderboards.models import CollectiveActivity, CollectiveMember, CollectiveMembershipFreeze, CollectiveSnapshot
from leaderboards.services import create_draft, activate_rule_set, RuleSetError
from leaderboards.tests.board_helpers import move
from seasons.services import create_season, open_season, close_season, SeasonError
from xp.quarantine import quarantine_award
from xp.services import get_balance
from xp.tests.helpers import make_student


@override_settings(STUDENT_VERIFICATION_HASH_KEY="synthetic-verification-hash-key-for-tests-only")
class ActivityCollectiveTests(SessionFixture):
    fill = practice_fixtures.PracticeTests.fill
    submit = practice_fixtures.PracticeTests.submit

    def setUp(self):
        super().setUp()
        self.cutoff = datetime(2026, 11, 9, tzinfo=dt_timezone.utc)
        self.now = self.cutoff-timedelta(days=2)
        self.clock = patch("django.utils.timezone.now", side_effect=lambda: self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.university.competition_timezone = "UTC"
        self.university.save()
        self.members = [self.student, self.peer]+[make_student(f"collective-{i}") for i in range(3)]
        for index, user in enumerate(self.members):
            move(user, self.department, when=self.now)
            self.verify(user, f"identity-{index}")
        self.rule_set = create_draft(name="Synthetic D18 v1", summary="Synthetic exact reviewed activity configuration",
            university=self.university, student_cap=100, policies=deepcopy(V1_POLICIES), actor=self.admin, reason="Synthetic fixture")
        approve_rule_set(self.rule_set, actor=self.admin, reason="Synthetic explicit approval", policies_approved=True)
        self.rule_set = activate_rule_set(self.rule_set, actor=self.admin, reason="Synthetic activation")
        self.week = create_season(name="Synthetic university week", kind="week", starts_at=self.cutoff,
            ends_at=self.cutoff+timedelta(days=7), university=self.university, actor=self.admin, reason="Synthetic university calendar")
        self.binding = bind_season_rules(self.week, self.university, self.rule_set, actor=self.admin, reason="Synthetic future binding")
        FeatureFlag.objects.filter(name="collective_v1").update(enabled=True)
        self.now = self.cutoff+timedelta(hours=1)

    def verify(self, user, identity):
        request_email_verification(user)
        confirm_email_verification(user, mail.outbox[-1].body.rsplit(" ", 1)[-1])
        review_affiliation(user=user, actor=self.admin, university_id=self.university.pk, action="approve", method="manual",
            identity_reference=identity, reason="Synthetic authorized affiliation")

    def open(self):
        self.week = open_season(self.week, actor=self.admin, reason="Synthetic actual open")

    def complete(self, index, user=None, correct=False):
        self.client.force_authenticate(user or self.student)
        response = self.start({"question_count": 1}, key=f"collective-practice-{index}")
        self.assertEqual(response.status_code, 201, response.data)
        self.fill(response, correct=correct)
        result = self.submit(response)
        self.assertEqual(result.status_code, 200, result.data)
        return response

    def board(self, scope="department"):
        return collective_board(university=self.university, scope=scope, period="week", season=self.week)

    def test_inactive_verified_members_remain_in_denominator_and_caps_are_once_per_student(self):
        self.open()
        for index in range(8):
            self.complete(index)
        balance = get_balance(self.student)
        for scope in ("department", "faculty", "university"):
            row = self.board(scope)["entries"][0]
            self.assertEqual(row["total_points"], 30)
            self.assertEqual(row["eligible_members"], 5)
            self.assertEqual(row["contribution"], "6.00")
            self.assertEqual(row["active_contributors"], 1)
            self.assertFalse(row["award_eligible"])
        self.assertEqual(get_balance(self.student), balance)
        self.assertEqual(CollectiveMember.objects.count(), 5)

    def test_verified_assessments_use_distinct_proofs_without_double_counting(self):
        self.open()
        for index in range(6):
            self.complete(index)
        for index in range(4):
            response = self.complete(f"assessment-{index}", correct=True)
            first = record_activity(kind="assessment", source_id=response.data["id"], actor=self.admin, reason="Verified topic assessment")
            again = record_activity(kind="assessment", source_id=response.data["id"], actor=self.admin, reason="Retry")
            self.assertEqual(first.pk, again.pk)
        self.assertEqual(CollectiveActivity.objects.count(), 10)
        self.assertEqual(self.board()["entries"][0]["total_points"], 45)

    def test_new_verification_and_midweek_membership_changes_wait_for_next_week(self):
        self.now = self.cutoff+timedelta(minutes=30)
        late = make_student("late-verified")
        move(late, self.department, when=self.now)
        self.verify(late, "late-identity")
        self.now = self.cutoff+timedelta(hours=1)
        self.open()
        self.assertFalse(CollectiveMember.objects.filter(user=late).exists())
        other = Department.objects.create(name="New department", faculty=self.department.faculty)
        move(self.student, other, when=self.now)
        self.complete("moved")
        row = self.board()["entries"][0]
        self.assertEqual(row["unit"]["id"], self.department.pk)
        self.assertEqual(row["total_points"], 5)
        self.assertEqual(row["eligible_members"], 5)

    def test_quarantine_clear_and_archive_correction_preserve_original_and_notify(self):
        self.open()
        response = self.complete("reviewed")
        activity = CollectiveActivity.objects.get(practice_session_id=response.data["id"])
        review_activity(activity_id=activity.pk, actor=self.admin, verdict="quarantined", reason="Investigate synthetic anomaly")
        self.assertEqual(self.board()["entries"][0]["total_points"], 0)
        self.now = self.cutoff+timedelta(days=7)
        close_season(self.week, actor=self.admin, reason="Synthetic close")
        snapshot = CollectiveSnapshot.objects.get(binding=self.binding, scope="department")
        self.assertEqual(snapshot.entries[0]["total_points"], 0)
        review_activity(activity_id=activity.pk, actor=self.admin, verdict="cleared", reason="Legitimate proof verified")
        self.assertEqual(self.board()["entries"][0]["total_points"], 0)
        correction = correct_archive(snapshot_id=snapshot.pk, actor=self.admin, reason="Authorized archive restoration")
        self.assertEqual(self.board()["entries"][0]["total_points"], 5)
        snapshot.refresh_from_db()
        self.assertEqual(snapshot.entries[0]["total_points"], 0)
        from notifications.models import InAppNotification
        self.assertEqual(InAppNotification.objects.filter(dedupe_key__startswith=f"collective-correction:{correction.pk}:").count(), 5)
        self.assertEqual(correct_archive(snapshot_id=snapshot.pk, actor=self.admin, reason="Retry").pk, correction.pk)

    def test_xp_quarantine_and_off_flag_are_honored(self):
        self.open()
        response = self.complete("xp-quarantine")
        activity = CollectiveActivity.objects.get(practice_session_id=response.data["id"])
        quarantine_award(activity.ledger_entry, actor=self.admin, reason="Synthetic held award")
        self.assertEqual(self.board()["entries"][0]["total_points"], 0)
        FeatureFlag.objects.filter(name="collective_v1").update(enabled=False)
        response = self.client.get("/api/v1/collective-leaderboards/department/week")
        self.assertEqual(response.data["status"], "disabled")
        self.assertEqual(response.data["entries"], [])

    def test_permissions_empty_reviews_and_immutability(self):
        self.open()
        response = self.complete("permissions", correct=True)
        with self.assertRaises(RuleSetError):
            record_activity(kind="assessment", source_id=response.data["id"], actor=self.peer, reason="Unauthorized")
        with self.assertRaises(ImmutableRecordError):
            CollectiveMember.objects.update(department_id=self.department.pk)
        with self.assertRaises(SeasonError):
            close_season(self.week, actor=self.admin, reason="Premature finalization")

    def test_exact_ranks_do_not_create_ties_from_display_rounding(self):
        units = {index: SimpleNamespace(pk=index, name=str(index), code=str(index)) for index in (1, 2, 3)}
        rows = [(Fraction(1,3), 1, 1, 3, 1), (Fraction(333,1000), 2, 333, 1000, 10), (Fraction(1,3), 3, 1, 3, 1)]
        result = rank_rows(rows, units, {"policies": deepcopy(V1_POLICIES)})
        self.assertEqual([row["contribution"] for row in result["entries"]], ["0.33", "0.33", "0.33"])
        self.assertEqual([row["rank"] for row in result["entries"]], [1, 1, 3])

    def test_group_award_gate_requires_five_active_contributors(self):
        self.open()
        for index, user in enumerate(self.members):
            self.complete(index, user=user)
        row = self.board()["entries"][0]
        self.assertEqual(row["active_contributors"], 5)
        self.assertTrue(row["award_eligible"])


    def test_category_caps_total_one_hundred_without_percentage_multipliers(self):
        from events.models import Event, EventSchedule, EventRegistration
        from quests.models import Quest, QuestProgress
        from materials.models import Material
        self.open()
        for index in range(6):
            self.complete(index)
        for index in range(3):
            response = self.complete(f"assess-{index}", correct=True)
            record_activity(kind="assessment", source_id=response.data["id"], actor=self.admin, reason="Reviewed topic assessment")
        for index in range(5):
            event = Event.objects.create(title=f"Event {index}", event_date=self.now, description="Synthetic", location="Synthetic")
            schedule = EventSchedule.objects.create(event=event, university=self.university, starts_at=self.now-timedelta(hours=1),
                ends_at=self.now+timedelta(hours=1), state="published")
            attendance = EventRegistration.objects.create(event=schedule, user=self.student, attended_at=self.now, verified_by=self.admin)
            quest = Quest.objects.create(title=f"Quest {index}", description="Synthetic", kind="event", university=self.university,
                target_type="event", target_id=schedule.pk, reward_xp=20, starts_at=self.now-timedelta(hours=1), ends_at=self.now+timedelta(hours=2), state="published")
            QuestProgress.objects.create(user=self.student, quest=quest, accepted_at=self.now, completed_at=self.now,
                state="completed", attendance=attendance)
        for index in range(3):
            material = Material.objects.create(title=f"Original {index}", user=self.student, faculty=self.department.faculty,
                department=self.department, is_verified=True, file="synthetic/not-a-real-document.pdf")
            record_activity(kind="contribution", source_id=material.pk, actor=self.admin, reason="Originality reviewed against private evidence")
        row = self.board()["entries"][0]
        self.assertEqual(row["total_points"], 100)
        self.assertEqual(row["contribution"], "20.00")

    def test_divisions_use_explicit_ranges_and_minimum_group_counts(self):
        data = {"policies": deepcopy(V1_POLICIES)}
        data["policies"]["divisions"] = [{"name": "Synthetic small", "min_members": 5, "max_members": 20, "min_groups": 2}]
        units = {index: SimpleNamespace(pk=index, name=str(index), code=str(index)) for index in (1, 2)}
        rows = [(Fraction(5), 1, 25, 5, 5), (Fraction(4), 2, 40, 10, 5)]
        result = rank_rows(rows, units, data)
        self.assertEqual([row["division"] for row in result["entries"]], ["Synthetic small"]*2)
        self.assertTrue(all(row["award_eligible"] for row in result["entries"]))
        result = rank_rows(rows[:1], units, data)
        self.assertFalse(result["entries"][0]["award_eligible"])

    def test_review_http_requires_authorized_staff_and_preserves_idempotency(self):
        self.open()
        response = self.complete("http-review", correct=True)
        body = {"kind": "assessment", "source_id": str(response.data["id"]), "reason": "Synthetic authorized assessment"}
        self.assertEqual(self.client.post("/api/v1/collective/activities/verify", body, format="json", HTTP_IDEMPOTENCY_KEY="review").status_code, 403)
        self.client.force_authenticate(self.admin)
        first = self.client.post("/api/v1/collective/activities/verify", body, format="json", HTTP_IDEMPOTENCY_KEY="review")
        second = self.client.post("/api/v1/collective/activities/verify", body, format="json", HTTP_IDEMPOTENCY_KEY="review")
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.data, second.data)

    def test_parallel_university_calendars_keep_windows_and_archives_isolated(self):
        other = University.objects.create(name="Other university", code="d18-other", competition_timezone="America/New_York")
        from zoneinfo import ZoneInfo
        other_start = datetime(2026, 11, 9, tzinfo=ZoneInfo("America/New_York"))
        self.now = self.cutoff-timedelta(days=2)
        other_week = create_season(name="Other week", kind="week", starts_at=other_start,
            ends_at=other_start+timedelta(days=7), university=other, actor=self.admin, reason="Synthetic isolated calendar")
        self.now = self.cutoff+timedelta(hours=6)
        self.open()
        open_season(other_week, actor=self.admin, reason="Synthetic parallel open")
        self.assertEqual(self.client.get("/api/v1/seasons/current").data["week"]["id"], self.week.pk)
        self.assertEqual(self.client.get(f"/api/v1/leaderboards/department/week?season_id={other_week.pk}").status_code, 404)

    def test_dst_week_duration_is_167_hours_without_reinterpreting_legacy_seasons(self):
        from zoneinfo import ZoneInfo
        self.now = datetime(2026, 2, 1, tzinfo=dt_timezone.utc)
        university = University.objects.create(name="DST university", code="d18-dst", competition_timezone="America/New_York")
        start = datetime(2026, 3, 2, tzinfo=ZoneInfo("America/New_York"))
        week = create_season(name="DST week", kind="week", starts_at=start, ends_at=start+timedelta(days=7),
            university=university, actor=self.admin, reason="Synthetic DST window")
        week.refresh_from_db()
        self.assertEqual(week.ends_at-week.starts_at, timedelta(hours=167))


    def test_membership_corrections_append_evidence_without_rewriting_the_freeze(self):
        from leaderboards.activity_collective import correct_membership
        self.open()
        self.complete("membership-correction")
        other = Department.objects.create(name="Corrected department", faculty=self.department.faculty)
        correction = correct_membership(binding_id=self.binding.pk, user_id=self.student.pk, department_id=other.pk,
            excluded=False, actor=self.admin, reason="Authorized correction of frozen department evidence")
        self.assertEqual(CollectiveMember.objects.get(user=self.student).department_id, self.department.pk)
        corrected_row = next(row for row in self.board()["entries"] if row["unit"]["id"] == other.pk)
        self.assertEqual(corrected_row["total_points"], 5)
        self.assertEqual(correction.before["department_id"], self.department.pk)
        self.assertEqual(correct_membership(binding_id=self.binding.pk, user_id=self.student.pk, department_id=other.pk,
            excluded=False, actor=self.admin, reason="Retry").pk, correction.pk)


    def test_all_archive_scopes_share_one_private_replayable_scoring_dataset(self):
        from leaderboards.models import CollectiveScoringEvidence
        from leaderboards.activity_collective import scoring_inputs
        self.open()
        self.complete("shared-evidence")
        self.now = self.cutoff+timedelta(days=7)
        with patch("leaderboards.activity_collective.scoring_inputs", wraps=scoring_inputs) as collect:
            close_season(self.week, actor=self.admin, reason="Capture one consistent set of student contributions")
        self.assertEqual(collect.call_count, 1)
        evidence = CollectiveScoringEvidence.objects.get(binding=self.binding)
        self.assertEqual(evidence.inputs["scores"][str(self.student.pk)], 5)
        for scope in ("department", "faculty", "university"):
            replay = calculate(binding=self.binding, scope=scope, data=self.binding.configuration, inputs=evidence.inputs)
            archive = CollectiveSnapshot.objects.get(binding=self.binding, scope=scope)
            self.assertEqual(replay["entries"], archive.entries)


    def test_calendar_preview_does_not_open_or_create_periods(self):
        import io
        from django.core.management import call_command
        from seasons.models import Season
        self.now = self.cutoff-timedelta(days=2)
        before = Season.objects.count()
        output = io.StringIO()
        call_command("create_university_week", university_id=self.university.pk, monday="2026-11-09", name="Preview", stdout=output)
        self.assertEqual(Season.objects.count(), before)
        self.assertIn('"writes": false', output.getvalue())
        with self.assertRaises(SeasonError):
            create_season(name="Naive", kind="week", starts_at=self.cutoff.replace(tzinfo=None),
                ends_at=(self.cutoff+timedelta(days=7)).replace(tzinfo=None), university=self.university, actor=self.admin, reason="Synthetic invalid calendar")


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from leaderboards.models import ContributionRuleSet, ContributionRuleApproval, SeasonContributionRules
from leaderboards.collective import configuration, configuration_hash
from leaderboards.activity_collective import freeze_membership
from seasons.models import Season
from xp.tests.helpers import make_admin


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL row locks")
class CollectiveFreezeConcurrencyTests(TransactionTestCase):
    def test_parallel_freeze_publishes_one_membership_snapshot(self):
        actor = make_admin("freeze-race-admin")
        university = University.objects.create(name="Synthetic freeze race", code="freeze-race", competition_timezone="UTC")
        start = datetime(2026, 11, 9, tzinfo=dt_timezone.utc)
        week = Season.objects.create(name="Synthetic race week", kind="week", university=university,
            calendar_timezone="UTC", starts_at=start, ends_at=start+timedelta(days=7), state="open")
        rules = ContributionRuleSet.objects.create(name="Synthetic race rules", university=university, summary="Synthetic",
            student_cap=100, policies=deepcopy(V1_POLICIES), state="active")
        approval = ContributionRuleApproval.objects.create(rule_set=rules, configuration_hash=configuration_hash(rules), approved_by=actor, reason="Synthetic approval")
        binding = SeasonContributionRules.objects.create(season=week, university=university, rule_set=rules, approval=approval, configuration=configuration(rules))
        barrier = Barrier(2)
        def freeze(index):
            close_old_connections()
            try:
                barrier.wait(timeout=15)
                return freeze_membership(binding).pk
            finally:
                close_old_connections()
        with patch("django.utils.timezone.now", return_value=start+timedelta(hours=1)), ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(freeze, [1, 2]))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(CollectiveMembershipFreeze.objects.count(), 1)
