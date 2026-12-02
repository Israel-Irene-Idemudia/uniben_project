import json
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from xp.student_rewards import preview_backfill, execute_backfill


class Command(BaseCommand):
    help = "Persist an audited welcome dry-run by default; execute only an explicitly approved exact plan."

    def add_arguments(self, parser):
        parser.add_argument("--university-id", type=int)
        parser.add_argument("--actor-id", type=int, required=True)
        parser.add_argument("--reason")
        parser.add_argument("--execute", action="store_true")
        parser.add_argument("--plan-id", type=int)
        parser.add_argument("--expected-hash")
        parser.add_argument("--approval-reference")

    def handle(self, *args, **options):
        try:
            actor = get_user_model().objects.get(pk=options["actor_id"])
            if options["execute"]:
                counts = execute_backfill(plan_id=options["plan_id"], expected_hash=options["expected_hash"],
                    actor=actor, approval_reference=options["approval_reference"])
                self.stdout.write(json.dumps({"counts": counts, "executed": True}, sort_keys=True))
            else:
                plan, counts = preview_backfill(university_id=options["university_id"], actor=actor, reason=options["reason"])
                self.stdout.write(json.dumps({"plan_id": plan.pk, "plan_hash": plan.plan_hash, "counts": counts, "awards_written": 0}, sort_keys=True))
        except Exception:
            raise CommandError("Backfill not completed; verify authorization and the exact privately reviewed plan. Committed per-user awards, if any, are safe to retry.") from None
