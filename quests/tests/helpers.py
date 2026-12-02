from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import UserProfile
from cbt.models import Exam, ExamSession
from core.models import Course, Level
from leaderboards.tests.board_helpers import lagos, make_world, student
from quests.models import Quest
from quests.services import publish_quest


class QuestFixtureMixin:
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.now = lagos(2026, 11, 3, 12)
        self.clock = mock.patch("django.utils.timezone.now", return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.world = make_world()
        self.admin = get_user_model().objects.create_superuser("quest-author", "author@example.com", "x")
        self.user = student("quest-student", self.world["physics"])
        self.other = student("other", self.world["chemistry"])
        self.foreign = student("foreign", self.world["civil"])
        self.level = Level.objects.create(name="100L", department=self.world["physics"])
        profile = UserProfile.objects.get(user=self.user)
        profile.level = self.level
        profile.save()
        self.course = Course.objects.create(code="PHY100", title="Physics", level=self.level)
        self.exam = Exam.objects.create(title="Practice", course=self.course, is_published=True)
        self.quest = self.make_quest()
        self.proof = self.make_session()
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def make_quest(self, **extra):
        values = dict(title="Practice discovery", description="Finish a configured practice session.", kind="daily", university=self.world["u1"], target_type="past_questions", target_id=self.exam.pk, completion_rule={"minimum_score": "2"}, reward_xp=20, starts_at=self.now-timedelta(days=1), ends_at=self.now+timedelta(days=1))
        values.update(extra)
        return Quest.objects.create(**values)

    def make_session(self, **extra):
        values = dict(exam=self.exam, student=self.user, started_at=self.now-timedelta(minutes=20), submitted_at=self.now-timedelta(minutes=5), status=ExamSession.STATUS_SUBMITTED, score=Decimal("5"))
        values.update(extra)
        return ExamSession.objects.create(**values)

    def publish(self, quest=None):
        self.quest = publish_quest(quest or self.quest, actor=self.admin, reason="publish configured quest")
        return self.quest

    def post(self, action, data=None, key=None, quest=None):
        q = quest or self.quest
        return self.client.post(f"/api/v1/quests/{q.pk}/{action}", data or {}, format="json", HTTP_IDEMPOTENCY_KEY=key or action)


class QuestCase(QuestFixtureMixin, TestCase):
    pass
