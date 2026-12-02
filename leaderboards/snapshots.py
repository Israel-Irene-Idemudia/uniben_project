"""Immutable personal board archives (BE-05.4, DATA-05).

The close transaction owns publication. No notifications are delivered here;
SeasonClosedEvent is a durable hand-off to the Phase 6 consumer.
"""
from typing import Optional

from django.db import connection
from django.db.models import Q, Subquery

from common.exceptions import ConflictError
from core.models import Department, Faculty, University
from seasons.models import Season

from .boards import BoardEntry, BoardPage, SCOPES, _scores_sql, window_for_season
from .models import LeaderboardSnapshot, LeaderboardSnapshotEntry, SeasonClosedEvent


def _archive_season_boards(season: Season) -> None:
    """Called only by close_season, while its season row is locked.

    A single SQL statement observes all eligible scores in every scope. This
    avoids reading a different award set for each unit under PostgreSQL's
    default READ COMMITTED isolation. Empty registry boards are archived too.
    """
    if not connection.in_atomic_block or season.state != Season.STATE_OPEN:
        raise ValueError("Archives require the open season's close transaction.")
    units = []
    universities = University.objects.all()
    faculties = Faculty.objects.exclude(university_id=None)
    departments = Department.objects.exclude(faculty__university_id=None)
    if season.university_id:
        universities = universities.filter(pk=season.university_id)
        faculties = faculties.filter(university_id=season.university_id)
        departments = departments.filter(faculty__university_id=season.university_id)
    for unit in universities.order_by("pk"):
        units.append(("university", unit, unit.pk))
    for unit in faculties.order_by("pk"):
        units.append(("faculty", unit, unit.university_id))
    for unit in departments.select_related("faculty").order_by("pk"):
        units.append(("department", unit, unit.faculty.university_id))

    unions, params = [], []
    for scope in SCOPES:
        sql, values = _scores_sql(scope, None, window_for_season(season))
        unions.append(f"SELECT %s AS scope, s.unit_id, s.user_id, s.xp FROM ({sql}) s")
        params.extend([scope, *values])
    sql = (
        "WITH scores AS (" + " UNION ALL ".join(unions) + ") "
        "SELECT scope, unit_id, user_id, xp, "
        "RANK() OVER (PARTITION BY scope, unit_id ORDER BY xp DESC), "
        "ROW_NUMBER() OVER (PARTITION BY scope, unit_id ORDER BY xp DESC, user_id ASC) "
        "FROM scores ORDER BY scope, unit_id, xp DESC, user_id ASC"
    )
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        rows = cursor.fetchall()
    grouped = {}
    for scope, unit_id, user_id, xp, rank, position in rows:
        grouped.setdefault((scope, unit_id), []).append((user_id, xp, rank, position))

    for scope, unit, university_id in units:
        entries = grouped.get((scope, unit.pk), [])
        snapshot = LeaderboardSnapshot.objects.create(
            season=season, university_id=university_id, scope=scope,
            unit_id=unit.pk, unit_name=unit.name, unit_code=getattr(unit, "code", None),
            total=len(entries),
        )
        LeaderboardSnapshotEntry.objects.bulk_create([
            LeaderboardSnapshotEntry(snapshot=snapshot, user_id=user_id, xp=xp, rank=rank, position=position)
            for user_id, xp, rank, position in entries
        ], batch_size=500)
    SeasonClosedEvent.objects.create(
        season=season,
        payload={
            "version": 1, "season_id": season.pk, "kind": season.kind,
            "starts_at": season.starts_at.isoformat(), "ends_at": season.ends_at.isoformat(),
            "snapshot_count": len(units),
        },
    )


def require_archive(season: Season) -> None:
    if not SeasonClosedEvent.objects.filter(season=season).exists():
        # Never invent an immutable past result from today's mutable inputs.
        raise ConflictError("This closed season has no published leaderboard archive.")


def archived_board(
    *, season: Season, scope: str, unit_id: int, viewer_id: Optional[int] = None,
    offset: int = 0, limit: int = 10, around: int = 2, top: int = 0,
    snapshot: Optional[LeaderboardSnapshot] = None,
) -> BoardPage:
    """Same BoardPage contract as a live board; no ledger/history reads."""
    require_archive(season)
    if snapshot is None:
        snapshot = LeaderboardSnapshot.objects.filter(season=season, scope=scope, unit_id=unit_id).first()
    if snapshot is None:
        return BoardPage(total=0)
    if (snapshot.season_id, snapshot.scope, snapshot.unit_id) != (season.pk, scope, unit_id):
        raise ValueError("Snapshot does not match the requested board.")
    entries = snapshot.entries.all()
    mine = Subquery(entries.filter(user_id=viewer_id).values("position")[:1])
    wanted = Q(position__lte=top) | Q(position__gt=offset, position__lte=offset + limit)
    # Match the live board contract: page, top, me and neighbours from one
    # board-entry statement, including when the requested page is empty.
    wanted |= Q(position__gte=mine - around, position__lte=mine + around)
    selected = []
    for row in entries.filter(wanted).select_related("user").order_by("position"):
        user = row.user
        selected.append(BoardEntry(
            rank=row.rank, position=row.position, user_id=row.user_id, xp=row.xp,
            username=user.username, display_name=user.get_full_name().strip() or user.username,
        ))
    my_position = next((e.position for e in selected if e.user_id == viewer_id), None)
    return BoardPage(
        total=snapshot.total,
        entries=[e for e in selected if offset < e.position <= offset + limit],
        top=[e for e in selected if e.position <= top],
        me=next((e for e in selected if e.user_id == viewer_id), None),
        around_me=[e for e in selected if my_position is not None and abs(e.position - my_position) <= around],
    )
