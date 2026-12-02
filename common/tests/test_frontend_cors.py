"""Real browser preflight/response contract, independent of frontend source."""
from django.test import SimpleTestCase, override_settings


@override_settings(CORS_ALLOWED_ORIGINS=["https://synthetic-world.example"], CORS_ALLOWED_ORIGIN_REGEXES=[])
class FrontendCorsTests(SimpleTestCase):
    def test_authorized_world_can_send_idempotent_writes_and_audio_ranges(self):
        for method, headers in [("POST", "authorization,content-type,idempotency-key,x-request-id"),
                                ("GET", "authorization,range")]:
            with self.subTest(method=method):
                response = self.client.options("/api/v1/classrooms", HTTP_ORIGIN="https://synthetic-world.example",
                    HTTP_ACCESS_CONTROL_REQUEST_METHOD=method, HTTP_ACCESS_CONTROL_REQUEST_HEADERS=headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Access-Control-Allow-Origin"], "https://synthetic-world.example")
                allowed = {item.strip().lower() for item in response["Access-Control-Allow-Headers"].split(",")}
                self.assertTrue(set(headers.split(",")) <= allowed)

    def test_browser_can_read_retry_request_and_audio_response_headers(self):
        response = self.client.get("/api/v1/health", HTTP_ORIGIN="https://synthetic-world.example")
        self.assertEqual(response.status_code, 200)
        exposed = {item.strip().lower() for item in response.get("Access-Control-Expose-Headers", "").split(",")}
        self.assertTrue({"x-request-id", "retry-after", "idempotent-replayed", "accept-ranges", "content-range"} <= exposed)

    def test_unapproved_origins_receive_no_cors_authorization(self):
        response = self.client.options("/api/v1/classrooms", HTTP_ORIGIN="https://unapproved.example",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST", HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,idempotency-key")
        self.assertNotIn("Access-Control-Allow-Origin", response)
