import json
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime
from xp.student_rewards import schedule_student_policy


class Command(BaseCommand):
    help = "Preview or explicitly schedule a future university welcome/daily policy; never enables rewards."

    def add_arguments(self, parser):
        parser.add_argument("--university-id", type=int, required=True)
        parser.add_argument("--version", type=int, required=True)
        parser.add_argument("--day-timezone", required=True)
        parser.add_argument("--effective-from", required=True)
        parser.add_argument("--welcome-amount", type=int, default=50)
        parser.add_argument("--daily-amount", type=int, default=5)
        parser.add_argument("--actor-id", type=int)
        parser.add_argument("--reason")
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        payload = {key: options[key] for key in ("university_id", "version", "day_timezone", "effective_from", "welcome_amount", "daily_amount")}
        if not options["execute"]:
            self.stdout.write(json.dumps({"proposed": payload, "writes": False, "activation": False}, sort_keys=True))
            return
        try:
            payload["effective_from"] = parse_datetime(payload["effective_from"])
            if payload["effective_from"] is None:
                raise ValueError
            policy = schedule_student_policy(**payload, actor=get_user_model().objects.get(pk=options["actor_id"]), reason=options["reason"])
        except Exception:
            raise CommandError("Policy not scheduled; verify permission, university, version, timezone and future midnight.") from None
        self.stdout.write(f"Scheduled policy {policy.pk}; hash {policy.config_hash}; flags unchanged.")
