"""Private report on an explicitly acknowledged restored copy; never converts."""
import json
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, transaction
from rewards.reconciliation import legacy_report


class Command(BaseCommand):
    help = "Print private read-only legacy balance evidence from an approved restored copy."

    def add_arguments(self, parser):
        parser.add_argument("--database", required=True)
        parser.add_argument("--ack-restored-copy", action="store_true")

    def handle(self, *args, **options):
        if not options["ack_restored_copy"]:
            raise CommandError("Explicit restored-copy acknowledgement required; no database queried.")
        alias = options["database"]
        connection = connections[alias]
        with transaction.atomic(using=alias):
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            elif connection.vendor != "sqlite":
                raise CommandError("Unsupported read-only report database.")
            self.stdout.write(json.dumps(legacy_report(using=alias), sort_keys=True))
