import json
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from accounts.student_verification import _reviewer, eligibility
from accounts.verification_signals import record_eligibility
from common.services import log_audit


class Command(BaseCommand):
    help = "Preview or record current verified eligibility for FUTURE snapshots; never backdate evidence or award XP."

    def add_arguments(self, parser):
        parser.add_argument("--university-id", type=int, required=True)
        parser.add_argument("--actor-id", type=int, required=True)
        parser.add_argument("--reason", required=True)
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        try:
            actor = get_user_model().objects.get(pk=options["actor_id"])
            _reviewer(actor, options["university_id"])
            counts = {"eligible": 0, "ineligible": 0}
            for user in get_user_model().objects.filter(studentverification__university_id=options["university_id"]).iterator():
                counts["eligible" if eligibility(user) == "eligible" else "ineligible"] += 1
                if options["execute"]:
                    record_eligibility(user, "current_state_bootstrap")
            if options["execute"]:
                log_audit(actor=actor, action="student.eligibility.bootstrap", target_type="University", target_id=options["university_id"],
                    reason=options["reason"], after=counts)
        except Exception:
            raise CommandError("Eligibility bootstrap not completed; verify authorization/configuration. Never backdate current evidence.") from None
        self.stdout.write(json.dumps({"counts": counts, "executed": options["execute"], "xp_awarded": 0}, sort_keys=True))
