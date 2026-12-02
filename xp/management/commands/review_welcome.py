from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from xp.student_rewards import recognize_welcome


class Command(BaseCommand):
    help = "Explicitly recognize a historical equivalent welcome award or record no equivalent after private review."

    def add_arguments(self, parser):
        parser.add_argument("--user-id", type=int, required=True)
        parser.add_argument("--actor-id", type=int, required=True)
        parser.add_argument("--entry-id", type=int)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        if not options["execute"]:
            self.stdout.write("Review only; no recognition or XP written. Inspect owned ledger evidence privately before execution.")
            return
        try:
            row = recognize_welcome(user=get_user_model().objects.get(pk=options["user_id"]),
                actor=get_user_model().objects.get(pk=options["actor_id"]), reason=options["reason"], equivalent_entry_id=options["entry_id"])
        except Exception:
            raise CommandError("Recognition not recorded; verify permissions, ownership and existing review state.") from None
        self.stdout.write(f"Recorded recognition {row.pk}; no XP written.")
