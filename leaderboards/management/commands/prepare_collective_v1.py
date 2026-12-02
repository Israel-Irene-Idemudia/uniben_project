from copy import deepcopy
import json
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from core.models import University
from news.services import university_id_for
from leaderboards.activity_collective import V1_POLICIES
from leaderboards.services import create_draft


class Command(BaseCommand):
    help = "Preview or author an inactive D-18 v1 draft; no approval, binding or flag activation."

    def add_arguments(self, parser):
        parser.add_argument("--university-id", type=int, required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--summary", required=True)
        parser.add_argument("--actor-id", type=int)
        parser.add_argument("--reason")
        parser.add_argument("--execute", action="store_true")

    def handle(self, *args, **options):
        if not options["execute"]:
            self.stdout.write(json.dumps({"policies": V1_POLICIES, "student_cap": 100, "writes": False}, sort_keys=True))
            return
        try:
            actor = get_user_model().objects.get(pk=options["actor_id"], is_active=True)
            university = University.objects.get(pk=options["university_id"], is_active=True)
            if not actor.has_perm("leaderboards.add_contributionruleset") or (not actor.is_superuser and university_id_for(actor) != university.pk):
                raise ValueError
            draft = create_draft(name=options["name"], summary=options["summary"], university=university,
                student_cap=100, policies=deepcopy(V1_POLICIES), actor=actor, reason=options["reason"])
        except Exception:
            raise CommandError("Draft not created; verify permissions, scope and authored inputs.") from None
        self.stdout.write(f"Created draft {draft.pk}; approval, future binding and activation remain separate.")
