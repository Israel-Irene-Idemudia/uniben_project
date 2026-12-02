import json
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from common.release_security import configuration_checks


class Command(BaseCommand):
    help = "Report configuration booleans without printing secret values or changing settings."

    def handle(self, *args, **options):
        report = configuration_checks(settings)
        self.stdout.write(json.dumps(report, sort_keys=True))
        if any(not v for key, v in report.items() if key != "release_approved"):
            raise CommandError("Configuration has unresolved release checks; no settings were changed.")
