"""Offline-friendly default preview; execution is an explicit reviewed operation."""
import json
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.utils.dateparse import parse_datetime
from xp.models import XPRule
from xp.practice_policy import legacy_snapshot, schedule_policy


class Command(BaseCommand):
    help = "Preview legacy reconciliation or schedule a future reviewed practice policy (no flag activation)."

    def add_arguments(self, parser):
        parser.add_argument("--university-id", type=int, required=True)
        parser.add_argument("--version", type=int, required=True)
        parser.add_argument("--day-timezone", required=True)
        parser.add_argument("--effective-from", required=True)
        parser.add_argument("--actor-id", type=int)
        parser.add_argument("--reason")
        parser.add_argument("--expected-legacy", help="Exact JSON object from the reviewed preview")
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        rule = XPRule.objects.get(action_code="past_questions_practice")
        snapshot = legacy_snapshot(rule)
        if not options["execute"]:
            self.stdout.write(json.dumps({"legacy": snapshot, "proposed": {"amount": 10, "daily_count_cap": 6,
                "diminishing": False, "day_timezone": options["day_timezone"], "effective_from": options["effective_from"]},
                "writes": False, "activation": False}, sort_keys=True))
            return
        try:
            actor = get_user_model().objects.get(pk=options["actor_id"])
            effective = parse_datetime(options["effective_from"])
            if effective is None:
                raise ValueError("Invalid effective timestamp")
            policy = schedule_policy(university_id=options["university_id"], version=options["version"],
                day_timezone=options["day_timezone"], effective_from=effective, actor=actor,
                reason=options["reason"], expected_legacy=json.loads(options["expected_legacy"] or "null"))
        except Exception as exc:
            from django.core.exceptions import ValidationError, PermissionDenied, ObjectDoesNotExist
            if isinstance(exc, (ValidationError, PermissionDenied, ObjectDoesNotExist, ValueError, TypeError)):
                raise CommandError("Policy not scheduled: permission, preview, university, version or effective boundary invalid.") from None
            raise
        self.stdout.write(f"Scheduled policy {policy.pk}, hash {policy.config_hash}; rollout flag unchanged.")
