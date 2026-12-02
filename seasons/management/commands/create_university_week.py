import json
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from core.models import University
from seasons.services import create_season


class Command(BaseCommand):
    help = "Preview or create a future university-local Monday week. No opening, rule approval or activation."

    def add_arguments(self, parser):
        parser.add_argument("--university-id", type=int, required=True)
        parser.add_argument("--monday", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--actor-id", type=int)
        parser.add_argument("--reason")
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        try:
            university = University.objects.get(pk=options["university_id"], is_active=True)
            monday = date.fromisoformat(options["monday"])
            if monday.weekday() != 0:
                raise ValueError
            start = datetime.combine(monday, time.min, tzinfo=ZoneInfo(university.competition_timezone))
            end = datetime.combine(monday+timedelta(days=7), time.min, tzinfo=ZoneInfo(university.competition_timezone))
            if not options["execute"]:
                self.stdout.write(json.dumps({"starts_at": start.isoformat(), "ends_at": end.isoformat(), "writes": False}))
                return
            season = create_season(name=options["name"], kind="week", starts_at=start, ends_at=end, university=university,
                actor=get_user_model().objects.get(pk=options["actor_id"]), reason=options["reason"])
        except Exception:
            raise CommandError("Week not created; verify university, approved timezone, Monday, permissions and future non-overlapping window.") from None
        self.stdout.write(f"Scheduled university week {season.pk}; not opened or activated.")
