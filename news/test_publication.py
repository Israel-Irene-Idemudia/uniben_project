from datetime import timedelta
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import PermissionDenied
from common.models import AuditLog
from leaderboards.tests.board_helpers import make_world, student
from xp.tests.helpers import make_admin
from .models import News
from .services import eligible_news, verify_news


class NewsFixture(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.world = make_world()
        self.user = student("news-reader", self.world["physics"])
        self.foreign = student("foreign-reader", self.world["civil"])
        self.admin = make_admin("news-reviewer")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.now = timezone.now()

    def item(self, **extra):
        values = dict(title="Synthetic campus news", content="Synthetic content", source="Synthetic reference", university=self.world["u1"], for_all=True, publish_at=self.now-timedelta(hours=1), expires_at=self.now+timedelta(hours=1))
        values.update(extra)
        return News.objects.create(**values)

    def publish(self, **extra):
        return verify_news(self.item(**extra), actor=self.admin, reason="Synthetic verified source")


class PublicationTests(NewsFixture):
    def test_unverified_hidden_until_audited_publication_and_no_author_private_data(self):
        item = self.item()
        self.assertEqual(self.client.get("/api/v1/news").data["results"], [])
        verify_news(item, actor=self.admin, reason="Synthetic review")
        response = self.client.get("/api/v1/news")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["id"], item.pk)
        self.assertNotIn("author", response.data["results"][0])
        self.assertTrue(AuditLog.objects.filter(action="news.verify").exists())

    def test_university_isolation_and_explicit_global_content(self):
        own = self.publish()
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(f"/api/v1/news/{own.pk}").status_code, 404)
        global_item = self.publish(university=None)
        self.assertEqual(list(eligible_news(self.foreign).values_list("pk", flat=True)), [global_item.pk])

    def test_expired_and_future_items_never_appear(self):
        self.publish(publish_at=self.now-timedelta(hours=2), expires_at=self.now-timedelta(hours=1))
        self.publish(publish_at=self.now+timedelta(hours=1), expires_at=self.now+timedelta(hours=2))
        self.assertFalse(eligible_news(self.user).exists())

    def test_audience_scope_and_invalid_authoring(self):
        item = self.publish(for_all=False, faculty=self.world["physics"].faculty, department=self.world["physics"])
        self.assertTrue(eligible_news(self.user).filter(pk=item.pk).exists())
        with self.assertRaises(ValidationError):
            verify_news(self.item(source=""), actor=self.admin, reason="Synthetic invalid")
        with self.assertRaises(ValidationError):
            verify_news(self.item(department=self.world["civil"]), actor=self.admin, reason="Synthetic invalid")

    def test_permissions_authentication_and_suspension(self):
        from accounts.account_state import set_account_state, SUSPENDED
        with self.assertRaises(PermissionDenied):
            verify_news(self.item(), actor=self.user, reason="Not authorised")
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get("/api/v1/news").status_code, 401)
        self.client.force_authenticate(self.user)
        set_account_state(self.user, SUSPENDED, actor=self.admin, reason="Synthetic moderation")
        self.assertEqual(self.client.get("/api/v1/news").status_code, 403)

    def test_admin_publication_appears_without_deploy(self):
        from zoneinfo import ZoneInfo
        self.client.force_authenticate(None)
        self.client.force_login(self.admin)
        fmt = lambda dt: dt.astimezone(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d %H:%M:%S")
        data = {"title": "Admin authored", "content": "Synthetic body", "source": "Synthetic source", "for_all": "on", "university": self.world["u1"].pk, "reason": "Synthetic author review", "transition": "verify"}
        for name, value in [("publish_at", self.now-timedelta(hours=1)), ("expires_at", self.now+timedelta(hours=1))]:
            data[name+"_0"], data[name+"_1"] = fmt(value).split()
        response = self.client.post("/admin/tps/news/news/add/", data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(eligible_news(self.user).filter(title="Admin authored").exists())

    def test_legacy_schema_is_preserved_and_edits_invalidate_verification(self):
        item = self.publish()
        self.client.force_authenticate(self.admin)
        response = self.client.patch(f"/api/news/{item.pk}/", {"title": "Edited"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data), {"id", "title", "content", "image", "author", "created_at", "updated_at", "for_all", "faculty", "department", "level"})
        self.assertFalse(eligible_news(self.user).exists())
        self.assertEqual(self.client.delete(f"/api/news/{item.pk}/").status_code, 204)
        self.assertTrue(News.objects.filter(pk=item.pk, verification_state="rejected").exists())
