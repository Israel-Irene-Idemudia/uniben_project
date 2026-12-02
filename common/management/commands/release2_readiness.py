import json
from django.core.management.base import BaseCommand
from common.release2_readiness import report


class Command(BaseCommand):
    help = "Read-only value-free Release 2 facts and outstanding external gates; never activates features."

    def handle(self, *args, **options):
        self.stdout.write(json.dumps(report(), sort_keys=True, indent=2))
