from django.utils import timezone
from common.services import log_audit
from news.test_publication import NewsFixture
from .emission import emit, sync_audit_events
from .models import UserActivity


class EmissionTests(NewsFixture):
    def test_server_events_are_deduped_and_private_or_location_fields_rejected(self):
        first = emit(self.user, "quest.claim", "synthetic-key", {"target_type": "Quest", "target_id": "1"})
        self.assertEqual(emit(self.user, "quest.claim", "synthetic-key", {"target_type": "Quest", "target_id": "1"}).pk, first.pk)
        self.assertEqual(first.source, "server")
        for payload in [{"latitude": 1}, {"answers": [1]}, {"target_id": {"secret": "not allowed"}}]:
            with self.assertRaises(ValueError):
                emit(self.user, "quest.claim", "invalid", payload)

    def test_audit_sync_does_not_copy_private_evidence_or_answers(self):
        log_audit(actor=self.user, action="quest.claim", target_type="Quest", target_id=1, reason="Private reason", after={"answers": ["PRIVATE"], "latitude": 1})
        sync_audit_events()
        sync_audit_events()
        row = UserActivity.objects.get(source="server", action="quest.claim")
        self.assertEqual(row.metadata, {"target_type": "Quest", "target_id": "1"})

    def test_legacy_client_cannot_forge_server_event_and_coordinates_are_removed(self):
        endpoint = "/api/analytics/track/"
        self.assertEqual(self.client.post(endpoint, {"action": "quest.claim"}, format="json").status_code, 400)
        response = self.client.post(endpoint, {"action": "map_view", "metadata": {"latitude": 1, "nested": {"longitude": 2, "campus": "synthetic"}}}, format="json")
        self.assertEqual(response.status_code, 201)
        row = UserActivity.objects.get()
        self.assertEqual(row.source, "legacy")
        self.assertEqual(row.metadata, {"nested": {"campus": "synthetic"}})

    def test_successful_board_read_emits_after_commit_only(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.get("/api/v1/leaderboards/university/lifetime")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(UserActivity.objects.filter(source="server", action="leaderboard.view", user=self.user).count(), 1)

    def test_registration_emits_account_created_fact_without_private_payload(self):
        from core.models import Level
        level = Level.objects.create(name="100L", department=self.world["physics"])
        self.client.force_authenticate(None)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/api/accounts/register/", {"username": "synthetic-new-account", "email": "new@example.test", "password": "Synthetic-Password-421!", "faculty_id": self.world["physics"].faculty_id, "department_id": self.world["physics"].pk, "level_id": level.pk}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        row = UserActivity.objects.get(action="onboarding.account_created", source="server")
        self.assertEqual(set(row.metadata), {"target_type", "target_id"})
