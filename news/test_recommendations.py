from cbt.test_past_questions_sessions import SessionFixture
from cbt.past_questions_practice import submit_practice
from common.services import set_setting
from .feed import assemble_feed
from .models import FeedSnapshot


class RecommendationTests(SessionFixture):
    def setUp(self):
        super().setUp()
        set_setting("feed.item_cap", 3, actor=self.admin, reason="Synthetic resource fixture")
        set_setting("feed.presentation", {"recommendation": {"order": 1, "duration_seconds": 4}}, actor=self.admin, reason="Synthetic presentation fixture")

    def test_only_owned_unfinished_activity_is_labelled_and_completed_activity_disappears(self):
        response = self.start()
        assemble_feed(self.student)
        row = self.client.get("/api/v1/feed").data["results"][0]
        self.assertTrue(row["is_recommendation"])
        self.assertEqual(row["reason"], "unfinished_practice")
        self.assert_private(row)
        submit_practice(student=self.student, session_id=response.data["id"], data={})
        self.assertEqual(self.client.get("/api/v1/feed").data["results"], [])

    def test_copying_cache_to_another_user_cannot_leak_private_recommendation(self):
        self.start()
        source = assemble_feed(self.student)
        FeedSnapshot.objects.create(user=self.peer, items=source.items)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get("/api/v1/feed").data["results"], [])

    def test_http_queues_assembly_and_worker_publishes_without_blocking_read(self):
        from common.jobs import run_one
        set_setting("jobs.policy", {"max_attempts": 2, "lease_seconds": 60, "retry_seconds": 0}, actor=self.admin, reason="Synthetic worker fixture")
        self.start()
        self.assertEqual(self.client.get("/api/v1/feed").data["status"], "pending_assembly")
        self.assertTrue(run_one())
        self.assertEqual(len(self.client.get("/api/v1/feed").data["results"]), 1)

    def test_another_students_completion_does_not_suppress_my_department_recommendation(self):
        from datetime import timedelta
        from django.utils import timezone
        from quests.models import Quest, QuestProgress
        from cbt.models import ExamSession
        from .recommendations import recommended_items, recommendation_visible
        now = timezone.now()
        quest = Quest.objects.create(title="Synthetic department quest", description="Fixture", kind="department", target_type="past_questions", target_id=self.exam.pk, university=self.university, department=self.department, completion_rule={"minimum_score": "0"}, reward_xp=3, starts_at=now-timedelta(hours=1), ends_at=now+timedelta(hours=1), state="published")
        proof = ExamSession.objects.create(student=self.peer, exam=self.exam, started_at=now-timedelta(minutes=5), submitted_at=now, status="submitted", score=0)
        QuestProgress.objects.create(user=self.peer, quest=quest, state="completed", accepted_at=now-timedelta(minutes=10), completed_at=now, session=proof)
        QuestProgress.objects.create(user=self.student, quest=quest, accepted_at=now)
        rows = recommended_items(self.student, {"order": 1, "duration_seconds": 4}, 3)
        self.assertEqual([row["source_id"] for row in rows], [str(quest.pk)])
        self.assertTrue(recommendation_visible(self.student, rows[0]))
