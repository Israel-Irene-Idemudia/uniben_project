"""Phase 4.6: immutable close, rollover, archive reads and atomic events."""
from datetime import timedelta
from unittest import mock, skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import AccountStatus
from common.models import AuditLog, ImmutableRecordError
from core.models import Department, Faculty, University
from leaderboards.boards import BoardWindow, personal_board, resolve_window
from leaderboards.models import LeaderboardSnapshot, LeaderboardSnapshotEntry, SeasonClosedEvent
from leaderboards.snapshots import archived_board
from seasons.models import Season
from seasons.services import SeasonError, close_season, create_season, open_season
from xp.quarantine import quarantine_award
from xp.services import get_balance, get_lifetime_xp

from .board_helpers import earn, lagos, make_world, move, season, student


def standings(page):
    return [(e.user_id, e.xp, e.rank, e.position) for e in page.entries]


class SnapshotTests(TestCase):
    def setUp(self):
        self.w = make_world()
        self.actor = get_user_model().objects.create_superuser("archivist", "archive@example.com", "x")
        self.me = student("me", self.w["physics"])
        self.rival = student("rival", self.w["chemistry"])
        self.foreign = student("foreign", self.w["civil"])
        self.award = earn(self.me, 30, when=lagos(2026, 11, 3))
        earn(self.rival, 50, when=lagos(2026, 11, 3))
        earn(self.foreign, 90, when=lagos(2026, 11, 3))
        self.week = season("week", lagos(2026, 11, 2), lagos(2026, 11, 9))
        self.client = APIClient()
        self.client.force_authenticate(self.me)

    def close(self):
        return close_season(self.week, actor=self.actor, reason="weekly rollover")

    def read(self, **kwargs):
        return personal_board(
            scope="university", unit_id=self.w["u1"].pk,
            window=resolve_window("week", Season.objects.get(pk=self.week.pk)),
            viewer_id=self.me.pk, limit=100, **kwargs,
        )

    def test_every_registered_board_matches_its_live_result_including_empty_boards(self):
        units = [("university", u) for u in University.objects.all()]
        units += [("faculty", f) for f in Faculty.objects.exclude(university=None)]
        units += [("department", d) for d in Department.objects.exclude(faculty__university=None)]
        before = {(scope, unit.pk): standings(personal_board(
            scope=scope, unit_id=unit.pk, window=resolve_window("week", self.week), limit=100,
        )) for scope, unit in units}
        self.close()
        self.assertEqual(LeaderboardSnapshot.objects.count(), len(units))
        self.assertTrue(LeaderboardSnapshot.objects.filter(total=0).exists())
        for scope, unit in units:
            self.assertEqual(standings(archived_board(
                season=self.week, scope=scope, unit_id=unit.pk, limit=100,
            )), before[scope, unit.pk])

    def test_rollover_empties_current_week_and_preserves_lifetime_and_balances(self):
        before = (get_balance(self.me), get_lifetime_xp(self.me))
        lifetime = standings(personal_board(scope="university", unit_id=self.w["u1"].pk, window=BoardWindow()))
        self.close()
        self.assertIsNone(resolve_window("week"))
        self.assertEqual(self.client.get("/api/v1/leaderboards/university/week").json()["total"], 0)
        upcoming = create_season(
            name="Next", kind="week", starts_at=self.week.ends_at,
            ends_at=self.week.ends_at + timedelta(days=7), actor=self.actor, reason="next week",
        )
        open_season(upcoming, actor=self.actor, reason="start next week")
        self.assertEqual(self.client.get("/api/v1/leaderboards/university/week").json()["entries"], [])
        self.assertEqual(standings(personal_board(scope="university", unit_id=self.w["u1"].pk, window=BoardWindow())), lifetime)
        self.assertEqual((get_balance(self.me), get_lifetime_xp(self.me)), before)
        self.assertEqual(self.read().total, 2)

    def test_closing_term_archives_term_and_does_not_close_the_week(self):
        term = season("term", lagos(2026, 10, 1), lagos(2027, 1, 1))
        close_season(term, actor=self.actor, reason="term over")
        self.assertEqual(LeaderboardSnapshot.objects.filter(season=term, scope="university", university=self.w["u1"]).get().total, 2)
        self.assertEqual(resolve_window("week").season.pk, self.week.pk)
        self.assertIsNone(resolve_window("season"))

    def test_exclusions_and_competition_ties_are_frozen_at_close(self):
        tied = student("tied", self.w["physics"])
        earn(tied, 50, when=lagos(2026, 11, 3))
        banned = student("banned", self.w["physics"])
        earn(banned, 100, when=lagos(2026, 11, 3))
        AccountStatus.objects.create(user=banned, state="suspended")
        held = earn(self.me, 100, when=lagos(2026, 11, 4))
        quarantine_award(held, actor=self.actor, reason="hold before close")
        self.close()
        self.assertEqual([(e.rank, e.xp) for e in self.read().entries], [(1, 50), (1, 50), (3, 30)])
        self.assertNotIn(banned.pk, [e.user_id for e in self.read().entries])

    def test_late_awards_department_changes_and_quarantine_do_not_recompute_archive(self):
        self.close()
        before = standings(self.read())
        earn(self.me, 200, when=lagos(2026, 11, 5))  # backdated ingestion after close
        move(self.me, self.w["history"], when=lagos(2026, 11, 6))
        quarantine_award(self.award, actor=self.actor, reason="later investigation")
        with mock.patch("leaderboards.boards._scores_sql", side_effect=AssertionError("archive read recomputed scores")):
            self.assertEqual(standings(self.read()), before)
            response = self.client.get("/api/v1/leaderboards/university/week", {"season_id": self.week.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([(e["user"]["id"], e["xp"]) for e in response.json()["entries"]], [(self.rival.pk, 50), (self.me.pk, 30)])

    def test_historical_department_result_survives_later_membership_change(self):
        self.close()
        move(self.me, self.w["history"], when=lagos(2026, 11, 10))
        response = self.client.get("/api/v1/leaderboards/department/week", {"season_id": self.week.pk, "department_id": self.w["physics"].pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["me"]["xp"], 30)

    def test_archive_ownership_and_unit_labels_survive_faculty_move_and_rename(self):
        viewer = student("viewer", self.w["history"])
        self.close()
        Faculty.objects.filter(pk=self.w["science"].pk).update(university=self.w["u2"])
        Department.objects.filter(pk=self.w["physics"].pk).update(name="Renamed")
        self.client.force_authenticate(viewer)
        params = {"season_id": self.week.pk, "department_id": self.w["physics"].pk}
        response = self.client.get("/api/v1/leaderboards/department/week", params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["unit"]["name"], "Physics")
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get("/api/v1/leaderboards/department/week", params).status_code, 404)

    def test_close_emits_one_durable_event_and_repeated_close_cannot_duplicate(self):
        self.close()
        event = SeasonClosedEvent.objects.get(season=self.week)
        self.assertEqual(event.event_type, "season.closed")
        self.assertEqual(event.payload["snapshot_count"], LeaderboardSnapshot.objects.count())
        count = LeaderboardSnapshotEntry.objects.count()
        with self.assertRaises(SeasonError):
            self.close()
        self.assertEqual(SeasonClosedEvent.objects.count(), 1)
        self.assertEqual(LeaderboardSnapshotEntry.objects.count(), count)
        self.assertEqual(AuditLog.objects.filter(action="season.close").count(), 1)

    def test_archive_failure_rolls_back_close_and_partial_snapshots(self):
        with mock.patch("leaderboards.snapshots.LeaderboardSnapshotEntry.objects.bulk_create", side_effect=RuntimeError("write failed")):
            with self.assertRaises(RuntimeError):
                self.close()
        self.week.refresh_from_db()
        self.assertEqual(self.week.state, "open")
        self.assertFalse(LeaderboardSnapshot.objects.exists())
        self.assertFalse(SeasonClosedEvent.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action="season.close").exists())

    def test_audit_failure_rolls_back_snapshots_event_and_season(self):
        with mock.patch("seasons.services.log_audit", side_effect=RuntimeError("audit failed")):
            with self.assertRaises(RuntimeError):
                self.close()
        self.week.refresh_from_db()
        self.assertEqual(self.week.state, "open")
        self.assertFalse(LeaderboardSnapshotEntry.objects.exists())
        self.assertFalse(LeaderboardSnapshot.objects.exists())
        self.assertFalse(SeasonClosedEvent.objects.exists())

    def test_records_are_immutable_in_model_queryset_and_admin(self):
        self.close()
        for model in [LeaderboardSnapshot, LeaderboardSnapshotEntry, SeasonClosedEvent]:
            obj = model.objects.first()
            for change in [lambda: obj.save(), lambda: obj.delete(), lambda: model.objects.filter(pk=obj.pk).update(pk=obj.pk), lambda: model.objects.filter(pk=obj.pk).delete(), lambda: model.objects.bulk_update([obj], ["id"])]:
                with self.assertRaises(ImmutableRecordError):
                    change()
            with self.assertRaises(ImmutableRecordError):
                model.objects.bulk_create([obj], update_conflicts=True, update_fields=["id"], unique_fields=["id"])
            with self.assertRaises(ImmutableRecordError):
                model.objects.bulk_create([obj], None, False, True, ["id"], ["id"])
            request = mock.Mock(user=self.actor)
            handler = admin.site._registry[model]
            self.assertFalse(handler.has_add_permission(request))
            self.assertFalse(handler.has_change_permission(request, obj))
            self.assertFalse(handler.has_delete_permission(request, obj))

    def test_creating_with_an_existing_primary_key_cannot_overwrite_archive(self):
        self.close()
        event = SeasonClosedEvent.objects.get(season=self.week)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SeasonClosedEvent(pk=event.pk, season=self.week, payload={"changed": True}).save()
        event.refresh_from_db()
        self.assertNotIn("changed", event.payload)

    def test_legacy_closed_season_without_snapshot_is_explicit_conflict(self):
        old = season("week", lagos(2026, 10, 19), lagos(2026, 10, 26), state="closed")
        response = self.client.get("/api/v1/leaderboards/university/week", {"season_id": old.pk})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "conflict")

    def test_empty_registry_still_emits_a_close_event(self):
        empty = season("term", lagos(2027, 1, 1), lagos(2027, 2, 1))
        # Empty boards are covered above; mock registry reads to exercise zero boards.
        with mock.patch("leaderboards.snapshots.University.objects.all") as universities, mock.patch("leaderboards.snapshots.Faculty.objects.exclude") as faculties, mock.patch("leaderboards.snapshots.Department.objects.exclude") as departments:
            universities.return_value.order_by.return_value = []
            faculties.return_value.order_by.return_value = []
            departments.return_value.select_related.return_value.order_by.return_value = []
            close_season(empty, actor=self.actor, reason="empty season")
        self.assertEqual(SeasonClosedEvent.objects.get(season=empty).payload["snapshot_count"], 0)
        self.assertFalse(LeaderboardSnapshot.objects.filter(season=empty).exists())


class ArchivedPagingTests(TestCase):
    def test_rank_47_gets_top_page_neighbours_and_me_without_live_score_reads(self):
        world = make_world()
        users = [student(f"p{n}", world["physics"]) for n in range(60)]
        for n, user in enumerate(users):
            earn(user, 1000 - n, when=lagos(2026, 11, 3))
        week = season("week", lagos(2026, 11, 2), lagos(2026, 11, 9))
        close_season(week, actor=None, reason="rollover")
        client = APIClient()
        client.force_authenticate(users[46])
        with mock.patch("leaderboards.boards._scores_sql", side_effect=AssertionError("recomputed")), CaptureQueriesContext(connection) as captured:
            response = client.get("/api/v1/leaderboards/university/week", {"season_id": week.pk, "offset": 20, "limit": 5})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["total"], 60)
        self.assertEqual(body["me"]["rank"], 47)
        self.assertEqual([e["position"] for e in body["top"]], list(range(1, 11)))
        self.assertEqual([e["position"] for e in body["entries"]], list(range(21, 26)))
        self.assertEqual([e["position"] for e in body["around_me"]], list(range(45, 50)))
        self.assertEqual(body["next_offset"], 25)
        table = LeaderboardSnapshotEntry._meta.db_table
        self.assertEqual(sum(f'FROM "{table}"' in query["sql"] for query in captured), 1)
        past_end = client.get("/api/v1/leaderboards/university/week", {"season_id": week.pk, "offset": 100, "top": 0}).json()
        self.assertEqual(past_end["entries"], [])
        self.assertEqual(past_end["total"], 60)
        self.assertIsNone(past_end["next_offset"])


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row locks required")
class ConcurrentCloseTests(TransactionTestCase):
    def test_two_closers_publish_only_one_archive_and_event(self):
        week = season("week", lagos(2026, 11, 2), lagos(2026, 11, 9))
        barrier = Barrier(2)

        def close_in_connection():
            close_old_connections()
            try:
                candidate = Season.objects.get(pk=week.pk)
                barrier.wait(timeout=10)
                try:
                    close_season(candidate, actor=None, reason="concurrent rollover")
                    return "closed"
                except SeasonError:
                    return "already closed"
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(close_in_connection)
            second = executor.submit(close_in_connection)
            outcomes = [first.result(timeout=30), second.result(timeout=30)]
        self.assertCountEqual(outcomes, ["closed", "already closed"])
        self.assertEqual(SeasonClosedEvent.objects.filter(season=week).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="season.close").count(), 1)
