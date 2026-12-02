"""The only place a Season is created or changes state (BE-20.2).

Every action is audited with a mandatory reason. State moves one way only:
scheduled -> open -> closed. A closed season is never reopened, because its
archived boards (Phase 4.6) must stay final.

Locking: each transition locks the season row, and opening also locks every
open season of the same kind, so two admins cannot open two weeks at once.
The partial unique constraint on (kind, state=open) is the last line of
defence. (Row locks are no-ops on SQLite; effective on PostgreSQL.)
"""
from datetime import datetime, timedelta, time
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.db import transaction
from django.utils import timezone

from common.services import log_audit

from .models import Season

LAGOS = ZoneInfo("Africa/Lagos")


class SeasonError(Exception):
    """An expected, user-facing refusal (bad dates, wrong state)."""


def _reason(reason: str) -> str:
    reason = (reason or "").strip()
    if not reason:
        raise SeasonError("A reason is required.")
    return reason


def _aware(value: datetime) -> datetime:
    # A naive datetime is read as Lagos wall-clock time, never as UTC.
    if timezone.is_naive(value):
        return value.replace(tzinfo=LAGOS)
    return value


def _snapshot(season: Season) -> dict:
    data = {
        "name": season.name,
        "kind": season.kind,
        "state": season.state,
        "starts_at": season.starts_at.isoformat(),
        "ends_at": season.ends_at.isoformat(),
    }
    if season.university_id:
        data.update(university_id=season.university_id, calendar_timezone=season.calendar_timezone)
    return data


def _scoped_actor(actor, university_id, permission="seasons.change_season"):
    if not university_id:
        return
    from news.services import university_id_for
    from accounts.account_state import ACTIVE, get_account_state
    if not actor or not actor.is_active or get_account_state(actor) != ACTIVE or not actor.has_perm(permission):
        raise SeasonError("Scoped season permission required.")
    if not actor.is_superuser and university_id_for(actor) != university_id:
        raise SeasonError("Season operators must belong to the same university.")


def _overlapping(kind: str, starts_at: datetime, ends_at: datetime, exclude_pk=None, university_id=None):
    qs = Season.objects.filter(kind=kind, university_id=university_id, starts_at__lt=ends_at, ends_at__gt=starts_at)
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return qs


def validate_window(kind: str, starts_at: datetime, ends_at: datetime, exclude_pk=None, university_id=None) -> None:
    """Seasons of one kind never overlap: an XP row must belong to at most
    one week and one term, or boards would double count."""
    if kind not in dict(Season.KIND_CHOICES):
        raise SeasonError("Unknown season kind.")
    if ends_at <= starts_at:
        raise SeasonError("The season must end after it starts.")
    if _overlapping(kind, starts_at, ends_at, exclude_pk, university_id).exists():
        raise SeasonError(f"This overlaps another {kind} season.")


def _scoped_window(kind, starts_at, ends_at, zone_name):
    if timezone.is_naive(starts_at) or timezone.is_naive(ends_at):
        raise SeasonError("University periods require explicit aware timestamps.")
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise SeasonError("Configure an approved university competition timezone.") from None
    start, end = starts_at.astimezone(zone), ends_at.astimezone(zone)
    if kind == Season.KIND_WEEK and (start.weekday() != 0 or start.time() != time.min or
            end.time() != time.min or end.date() != start.date()+timedelta(days=7)):
        raise SeasonError("University weeks must run Monday local midnight to the following Monday.")


def create_season(*, name: str, kind: str, starts_at: datetime, ends_at: datetime, actor, reason: str, university=None) -> Season:
    reason = _reason(reason)
    name = (name or "").strip()
    if not name:
        raise SeasonError("A name is required.")
    zone_name = ""
    if university is not None:
        _scoped_actor(actor, university.pk, "seasons.add_season")
        if timezone.is_naive(starts_at) or timezone.is_naive(ends_at):
            raise SeasonError("University periods require aware timestamps.")
        if starts_at <= timezone.now():
            raise SeasonError("New university calendars must be scheduled before their cutoff.")
        zone_name = university.competition_timezone
        _scoped_window(kind, starts_at, ends_at, zone_name)
    starts_at, ends_at = _aware(starts_at), _aware(ends_at)
    with transaction.atomic():
        if university is not None:
            from core.models import University
            university = University.objects.select_for_update().get(pk=university.pk, is_active=True)
            zone_name = university.competition_timezone
            _scoped_window(kind, starts_at, ends_at, zone_name)
        validate_window(kind, starts_at, ends_at, university_id=university.pk if university else None)
        season = Season.objects.create(name=name, kind=kind, starts_at=starts_at, ends_at=ends_at,
            university=university, calendar_timezone=zone_name)
        log_audit(
            actor=actor, action="season.create", target_type="Season", target_id=season.pk,
            before=None, after=_snapshot(season), reason=reason,
        )
    return season


def reschedule_season(season: Season, *, name: str, starts_at: datetime, ends_at: datetime, actor, reason: str) -> Season:
    """Only a scheduled season may change its name or dates."""
    naive_inputs = timezone.is_naive(starts_at) or timezone.is_naive(ends_at)
    reason = _reason(reason)
    starts_at, ends_at = _aware(starts_at), _aware(ends_at)
    with transaction.atomic():
        season = Season.objects.select_for_update().get(pk=season.pk)
        _scoped_actor(actor, season.university_id)
        if season.state != Season.STATE_SCHEDULED:
            raise SeasonError("Only a scheduled season can be changed.")
        if season.university_id:
            if naive_inputs:
                raise SeasonError("University periods require explicit aware timestamps.")
            from leaderboards.models import SeasonContributionRules
            if SeasonContributionRules.objects.filter(season=season).exists():
                raise SeasonError("A bound university calendar is frozen; author a new period.")
            _scoped_window(season.kind, starts_at, ends_at, season.calendar_timezone)
        validate_window(season.kind, starts_at, ends_at, exclude_pk=season.pk, university_id=season.university_id)
        before = _snapshot(season)
        season.name = (name or season.name).strip()
        season.starts_at, season.ends_at = starts_at, ends_at
        season.save(update_fields=["name", "starts_at", "ends_at"])
        log_audit(
            actor=actor, action="season.update", target_type="Season", target_id=season.pk,
            before=before, after=_snapshot(season), reason=reason,
        )
    return season


def open_season(season: Season, *, actor, reason: str) -> Season:
    reason = _reason(reason)
    with transaction.atomic():
        season = Season.objects.select_for_update().get(pk=season.pk)
        _scoped_actor(actor, season.university_id)
        if season.state != Season.STATE_SCHEDULED:
            raise SeasonError(f"A {season.state} season cannot be opened.")
        if Season.objects.select_for_update().filter(kind=season.kind, university_id=season.university_id, state=Season.STATE_OPEN).exists():
            raise SeasonError(f"Another {season.kind} season is already open. Close it first.")
        if season.university_id and not (season.starts_at <= timezone.now() < season.ends_at):
            raise SeasonError("University periods can only open inside their scheduled window.")
        before = _snapshot(season)
        season.state = Season.STATE_OPEN
        season.opened_at = timezone.now()
        season.save(update_fields=["state", "opened_at"])
        from leaderboards.activity_collective import freeze_membership
        from leaderboards.models import SeasonContributionRules
        for binding in SeasonContributionRules.objects.filter(season=season).select_related("season"):
            freeze_membership(binding)
        log_audit(
            actor=actor, action="season.open", target_type="Season", target_id=season.pk,
            before=before, after=_snapshot(season), reason=reason,
        )
    return season


def close_season(season: Season, *, actor, reason: str) -> Season:
    """Publish immutable boards and the Phase 6 event atomically with closure."""
    reason = _reason(reason)
    with transaction.atomic():
        season = Season.objects.select_for_update().get(pk=season.pk)
        _scoped_actor(actor, season.university_id)
        if season.state != Season.STATE_OPEN:
            raise SeasonError(f"A {season.state} season cannot be closed.")
        if season.university_id and timezone.now() < season.ends_at:
            raise SeasonError("University periods cannot finalize before their exclusive end.")
        before = _snapshot(season)
        from leaderboards.snapshots import _archive_season_boards
        _archive_season_boards(season)
        from leaderboards.collective import archive_collective_boards
        archive_collective_boards(season)
        from xp.badges import settle_season
        settle_season(season)
        season.state = Season.STATE_CLOSED
        season.closed_at = timezone.now()
        season.save(update_fields=["state", "closed_at"])
        log_audit(
            actor=actor, action="season.close", target_type="Season", target_id=season.pk,
            before=before, after=_snapshot(season), reason=reason,
        )
    return season


def current_season(kind: str, university_id=None) -> Optional[Season]:
    """The open season of this kind, or None. State, not the clock, decides:
    an admin opens and closes seasons explicitly (BE-20.2)."""
    scoped = Season.objects.filter(kind=kind, state=Season.STATE_OPEN, university_id=university_id).first()
    return scoped or Season.objects.filter(kind=kind, state=Season.STATE_OPEN, university_id=None).first()
