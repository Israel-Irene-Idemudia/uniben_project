import json
from django.core.management.base import BaseCommand, CommandError
from common.jobs import enqueue, run_one, KINDS


class Command(BaseCommand):
    help = "Run bounded database jobs; no scheduler or external infrastructure is started."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, required=True)
        parser.add_argument("--kind", choices=sorted(KINDS))
        parser.add_argument("--key")
        parser.add_argument("--payload", default="{}")

    def handle(self, *args, **options):
        if options["limit"] < 1:
            raise CommandError("limit must be positive")
        if options["kind"]:
            if not options["key"]:
                raise CommandError("Explicit job key is required")
            if enqueue(options["kind"], options["key"], json.loads(options["payload"])) is None:
                raise CommandError("jobs.policy is not configured")
        count = 0
        while count < options["limit"] and run_one():
            count += 1
        self.stdout.write(str(count))
