from common.services import set_setting
from .test_publication import NewsFixture
from .feed import assemble_feed
from .models import FeedInteraction


class FeedTests(NewsFixture):
    def configure(self, cap):
        set_setting("feed.item_cap", cap, actor=self.admin, reason="Synthetic cap only")

    def test_unconfigured_feed_is_empty_and_configured_cap_is_enforced(self):
        self.publish(feed_order=3, duration_seconds=5, deep_link="/news/1")
        self.assertEqual(self.client.get("/api/v1/feed").data["results"], [])
        self.configure(1)
        self.publish(feed_order=1, duration_seconds=6, deep_link="/news/2")
        assemble_feed(self.user)
        result = self.client.get("/api/v1/feed").data["results"]
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["order"], 1)

    def test_exposure_is_not_a_read_and_interactions_require_owned_exposure(self):
        self.configure(2)
        item = self.publish(feed_order=1, duration_seconds=4, deep_link="/news/1")
        assemble_feed(self.user)
        url = f"/api/v1/feed/news:{item.pk}/interaction"
        kwargs = {"format": "json", "HTTP_IDEMPOTENCY_KEY": "interaction"}
        self.assertEqual(self.client.post(url, {"action": "seen"}, **kwargs).status_code, 404)
        self.client.get("/api/v1/feed")
        self.assertFalse(FeedInteraction.objects.exists())
        self.assertEqual(self.client.post(url, {"action": "skipped"}, **kwargs).status_code, 201)
        self.assertEqual(self.client.post(url, {"action": "skipped"}, **kwargs).status_code, 201)
        self.assertEqual(FeedInteraction.objects.count(), 1)
        self.assertFalse(FeedInteraction.objects.filter(action="seen").exists())
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.post(url, {"action": "seen"}, **kwargs).status_code, 404)

    def test_cache_cannot_publish_expired_or_foreign_news(self):
        self.configure(3)
        item = self.publish(feed_order=1, duration_seconds=4, deep_link="/news/1")
        assemble_feed(self.user)
        item.verification_state = "rejected"
        item.save()
        self.assertEqual(self.client.get("/api/v1/feed").data["results"], [])

    def test_cached_event_titles_follow_current_legacy_content_edits(self):
        from datetime import timedelta
        from events.models import Event, EventSchedule
        self.configure(1)
        set_setting("feed.presentation", {"event": {"order": 1, "duration_seconds": 4}}, actor=self.admin, reason="Synthetic presentation")
        event = Event.objects.create(title="Original synthetic event", description="Fixture", location="Synthetic", event_date=self.now+timedelta(hours=1))
        EventSchedule.objects.create(event=event, university=self.world["u1"], state="published", starts_at=self.now+timedelta(hours=1), ends_at=self.now+timedelta(hours=2))
        assemble_feed(self.user)
        event.title = "Updated synthetic event"
        event.save()
        self.assertEqual(self.client.get("/api/v1/feed").data["results"][0]["title"], event.title)
