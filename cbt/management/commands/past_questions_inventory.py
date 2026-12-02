"""Inspect the explicitly configured database; no migration or write action."""
import json

from django.core.management.base import BaseCommand
from django.db import connections

from cbt.preservation_inventory import preservation_inventory


class Command(BaseCommand):
    help = "Read-only Past Questions counts and preservation hashes. Run on a quiescent restored copy; exports no raw answers or personal data."

    def add_arguments(self, parser):
        parser.add_argument("--database", default="default", choices=list(connections))

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(preservation_inventory(database=options["database"]), sort_keys=True))
