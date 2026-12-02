import io
import json
from pathlib import Path
import tempfile
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, SimpleTestCase
from common.release_inventory import inventory, compare, VERSION
from common.models import AuditLog


class InventoryTests(TestCase):
    def test_read_only_stable_digests_hide_private_values(self):
        AuditLog.objects.create(actor_label="PRIVATE_ACTOR", action="synthetic", target_type="Test", target_id="1", reason="PRIVATE_EVIDENCE")
        statements = []
        def watch(execute, sql, params, many, context):
            statements.append(sql.lstrip().upper())
            return execute(sql, params, many, context)
        with connection.execute_wrapper(watch):
            before = inventory(connection)
            after = inventory(connection, before)
        self.assertTrue(statements)
        self.assertTrue(all(s.startswith(("SELECT", "PRAGMA")) for s in statements))
        self.assertNotIn("PRIVATE_ACTOR", json.dumps(before))
        self.assertNotIn("PRIVATE_EVIDENCE", json.dumps(before))
        self.assertEqual(before, after)
        self.assertTrue(compare(before, after)["preserved_baseline"])

    def test_changed_source_is_reported_without_export(self):
        before = inventory(connection)
        AuditLog.objects.create(actor_label="private", action="synthetic", target_type="Test", target_id="1", reason="private")
        report = compare(before, inventory(connection, before))
        self.assertFalse(report["preserved_baseline"])
        self.assertIn(AuditLog._meta.db_table, report["unverified_or_changed"])
        self.assertFalse(report["release_approved"])

    def test_fixed_manifest_survives_additive_columns_and_missing_is_not_zero(self):
        before = inventory(connection)
        table = AuditLog._meta.db_table
        before["tables"][table]["columns"].remove("reason")
        after = inventory(connection, before)
        self.assertNotIn("reason", after["tables"][table]["columns"])
        before["tables"]["absent_synthetic_table"] = {"columns": ["id"], "state": "ok", "count": 0}
        after = inventory(connection, before)
        self.assertEqual(after["tables"]["absent_synthetic_table"]["state"], "missing_table")
        self.assertFalse(compare(before, after)["preserved_baseline"])

    def test_command_and_bad_manifest_fail_closed(self):
        output = io.StringIO()
        call_command("release_inventory", stdout=output)
        self.assertEqual(json.loads(output.getvalue())["version"], VERSION)
        with self.assertRaises(ValueError):
            inventory(connection, {"version": "unknown"})
        with self.assertRaises(ValueError):
            inventory(connection, ["invalid"])

    def test_reconciliation_supports_explicit_copy_alias(self):
        output = io.StringIO()
        call_command("reconcile_points", database="default", dry_run=True, stdout=output)
        self.assertIn("Unexplained differences:        0", output.getvalue())


class OfflineComparisonTests(SimpleTestCase):
    def test_offline_comparison_never_needs_database(self):
        data = {"version": VERSION, "vendor": "synthetic", "tables": {}}
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "private.json"
            p.write_text(json.dumps(data), encoding="utf-8")
            output = io.StringIO()
            call_command("release_inventory", compare=[str(p), str(p)], stdout=output, skip_checks=True)
            self.assertTrue(json.loads(output.getvalue())["preserved_baseline"])
        with self.assertRaises(ValueError):
            compare(data, {**data, "vendor": "different"})
