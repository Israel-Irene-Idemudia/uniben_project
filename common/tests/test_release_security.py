import io
import json
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from common.release_security import configuration_checks, scan_text


class SecurityTests(SimpleTestCase):
    def test_detector_reports_categories_without_values(self):
        key = "AK" + "IA" + "A" * 16
        text = key + "\n" + "postgres" + "://user:PRIVATE@synthetic.invalid/database"
        result = scan_text(text)
        self.assertEqual({r["category"] for r in result}, {"aws_access_key", "database_credentials"})
        self.assertEqual({r["line"] for r in result}, {1, 2})
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotIn(key, json.dumps(result))
        self.assertEqual(scan_text("Normal documentation or code."), [])

    @override_settings(DEBUG=True, SECRET_KEY="django-" + "insecure-" + "x" * 50, ALLOWED_HOSTS=["*"], LOGGING={"root": {"level": "DEBUG"}})
    def test_configuration_is_value_free_and_no_database_needed(self):
        report = configuration_checks(settings)
        self.assertFalse(report["debug_disabled"])
        self.assertFalse(report["nondevelopment_secret"])
        self.assertFalse(report["explicit_allowed_hosts"])
        self.assertFalse(report["root_logging_not_debug"])
        self.assertNotIn("PRIVATE", json.dumps(report))
        output = io.StringIO()
        with self.assertRaises(CommandError):
            call_command("release_security", stdout=output)
        self.assertFalse(json.loads(output.getvalue())["release_approved"])
