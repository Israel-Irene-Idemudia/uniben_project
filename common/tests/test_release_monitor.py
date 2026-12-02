import json
from unittest import mock
from django.test import SimpleTestCase
from common.release_monitor import probe, https_base, NoRedirects, fetch, webhook


class MonitorTests(SimpleTestCase):
    def test_both_checks_and_no_success_alert(self):
        reader = mock.Mock(side_effect=[{"status": "ok"}, {"status": "ready"}])
        alert = mock.Mock()
        self.assertTrue(probe("https://synthetic.example", 2, reader, alert)["ok"])
        self.assertEqual(reader.call_count, 2)
        alert.assert_not_called()

    def test_failure_alert_is_sanitised_and_both_checks_are_attempted(self):
        reader = mock.Mock(side_effect=[RuntimeError("PRIVATE_DATABASE_URL"), {"status": "ready"}])
        alert = mock.Mock()
        report = probe("https://synthetic.example", 2, reader, alert)
        self.assertFalse(report["ok"])
        self.assertEqual(reader.call_count, 2)
        alert.assert_called_once_with(report)
        self.assertNotIn("PRIVATE", json.dumps(report))
        self.assertNotIn("example", json.dumps(report))

    def test_invalid_targets_and_unbounded_timeouts_rejected_before_network(self):
        for url in ("http://example.com", "https://user:private@example.com", "https://example.com?q=secret", "https://example.com#secret", "https://"):
            with self.assertRaises(ValueError):
                https_base(url)
        for timeout in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                probe("https://synthetic.example", timeout)

    def test_redirects_are_disabled_and_large_response_is_rejected(self):
        self.assertIsNone(NoRedirects().redirect_request(None, None, 302, "", {}, "https://other.example"))
        with mock.patch("common.release_monitor.build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b"x" * 16385
            with self.assertRaises(ValueError):
                fetch("https://synthetic.example/api/v1/health", 2)

    def test_webhook_posts_only_explicit_sanitised_report(self):
        with mock.patch("common.release_monitor.build_opener") as build:
            build.return_value.open.return_value.__enter__.return_value.status = 204
            webhook("https://synthetic.example/hook", {"ok": False}, 2)
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.method, "POST")
            self.assertEqual(json.loads(request.data), {"ok": False})
