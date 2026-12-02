from .test_publication import NewsFixture


class CommunityTests(NewsFixture):
    def test_membership_is_derived_and_other_universities_are_not_discoverable(self):
        response = self.client.get("/api/v1/communities")
        self.assertEqual({row["scope"] for row in response.data["results"]}, {"department", "faculty"})
        self.assertEqual(self.client.get(f"/api/v1/communities/department/{self.world['civil'].pk}").status_code, 404)
        self.assertNotIn("members", response.data)

    def test_activity_contains_only_eligible_notices_quests_and_existing_standings_links(self):
        item = self.publish()
        self.publish(university=self.world["u2"])
        response = self.client.get(f"/api/v1/communities/department/{self.world['physics'].pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.data["notices"]["results"]], [item.pk])
        self.assertIn("next_cursor", response.data["quests"])
        self.assertEqual(response.data["personal_standings_url"], "/api/v1/leaderboards/department/lifetime")

    def test_board_job_adapter_reuses_existing_server_computation(self):
        from common.jobs import dispatch
        from common.models import BackgroundJob
        result = dispatch(BackgroundJob(kind="leaderboard", payload={"scope": "university", "unit_id": self.world["u1"].pk, "period": "lifetime", "limit": 10}))
        self.assertEqual(result["total"], 0)
