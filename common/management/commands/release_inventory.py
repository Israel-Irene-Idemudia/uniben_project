import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from django.db import connections, DatabaseError
from django.utils.connection import ConnectionDoesNotExist
from common.release_inventory import inventory, compare


class Command(BaseCommand):
    help = "Read-only restored-copy inventory or offline comparison; outputs private fingerprints, never source rows."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default")
        parser.add_argument("--manifest", help="Earlier private inventory fixes the before/after field manifest.")
        parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"))

    def handle(self, *args, **options):
        try:
            if options["compare"]:
                if options["manifest"]:
                    raise CommandError("compare and manifest cannot be combined")
                result = compare(*(json.loads(Path(p).read_text(encoding="utf-8")) for p in options["compare"]))
            else:
                manifest = json.loads(Path(options["manifest"]).read_text(encoding="utf-8")) if options["manifest"] else None
                result = inventory(connections[options["database"]], manifest)
        except (ValueError, KeyError, OSError, DatabaseError, ConnectionDoesNotExist):
            # No file content, connection string or private values in errors.
            raise CommandError("Invalid or unavailable inventory input.") from None
        self.stdout.write(json.dumps(result, sort_keys=True))
        if options["compare"] and not result["preserved_baseline"]:
            raise CommandError("Baseline preservation could not be verified.")
