import io
import json
import os
import wave
from datetime import timedelta
from unittest.mock import patch
from unittest import skipUnless
from django.db import connection
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from common.models import FeatureFlag, ImmutableRecordError
from leaderboards.tests.board_helpers import make_world, student
from xp.tests.helpers import make_admin
from accounts.models import UserProfile
from aiassistant.models import AIRequest, AIUsage
from course.models import LearningCourse, SourceMaterial, CourseSection, RetrievalChunk, Explanation, CourseProgress
from course.learning import review_rights, publish_course, save_progress, section_for
from course.rag import index_source, retrieve, generate_explanation, review_explanation
from course.audio import generate_audio, audio_for


def vectors(texts):
    return [[1.0, 0.0] for text in texts], "synthetic-local-v1"


def wav_audio(**kwargs):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\0\0"*8000)
    return {"audio": buffer.getvalue(), "cost": None}


class LearningFixture(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.world = make_world()
        self.user = student("course-user", self.world["physics"])
        self.peer = student("course-peer", self.world["chemistry"])
        self.foreign = student("course-foreign", self.world["civil"])
        self.admin = make_admin("course-reviewer")
        UserProfile.objects.update_or_create(user=self.admin, defaults={"faculty": self.world["science"], "department": self.world["physics"]})
        FeatureFlag.objects.filter(name__in=["courses_audio", "classrooms"]).update(enabled=True)
        self.course = LearningCourse.objects.create(title="Synthetic learning course", description="Fixture",
            university=self.world["u1"], faculty=self.world["science"])
        self.source = SourceMaterial.objects.create(course=self.course, reference="Synthetic licensed source", text="Energy is conserved in this synthetic system.",
            rights_basis="Synthetic written permission for testing")
        self.section = CourseSection.objects.create(course=self.course, source=self.source, title="Conservation", position=1,
            checkpoint={"question": "Is energy conserved?", "options": ["Yes", "No"], "answer": 0})
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def publish(self):
        review_rights(self.source.pk, self.admin, "approved", "Synthetic rights review")
        publish_course(self.course.pk, self.admin, "Synthetic publication review")


class LearningTests(LearningFixture):
    def test_new_source_version_immediately_invalidates_old_cached_section_and_queues_rebuild(self):
        from common.services import set_setting
        from common.models import BackgroundJob
        self.publish()
        newer = SourceMaterial.objects.create(course=self.course, reference=self.source.reference, version=2,
            text="Revised approved source", rights_basis="Synthetic new permission")
        with self.assertRaises(NotFound):
            section_for(self.user, self.section.pk)
        self.assertEqual(self.client.get(f"/api/v1/learning/courses/{self.course.pk}").data["sections"], [])
        review_rights(newer.pk, self.admin, "approved", "Synthetic updated rights review")
        set_setting("jobs.policy", {"max_attempts": 2, "lease_seconds": 120, "retry_seconds": 10}, actor=self.admin, reason="Synthetic job policy")
        section = CourseSection.objects.create(course=self.course, source=newer, title="Revised", position=1, version=2, checkpoint=self.section.checkpoint)
        self.assertEqual(section_for(self.user, section.pk).source_id, newer.pk)
        self.assertTrue(BackgroundJob.objects.filter(key=f"course-index:{section.pk}").exists())

    def test_unknown_prices_remain_explicit_and_cost_alerts_are_audited_once(self):
        from course.costs import report, scan_alerts
        from course.models import AudioAsset
        from common.services import set_setting
        self.publish()
        AudioAsset.objects.create(section=self.section, mode="original", fingerprint="f"*64, audio=b"synthetic", duration_seconds=1)
        AudioAsset.objects.create(section=self.section, mode="explained", fingerprint="e"*64, audio=b"synthetic", duration_seconds=1, cost="2.5")
        self.assertEqual(report(self.course)["unknown_cost_records"], 1)
        self.assertFalse(report(self.course)["complete_operating_cost"])
        set_setting("course.cost_alert", {"days": 7, "ceiling": "1"}, actor=self.admin, reason="Synthetic cost alert")
        self.assertEqual(scan_alerts()["alerts"], 1)
        self.assertEqual(scan_alerts()["alerts"], 0)

    def test_rights_gate_and_source_immutability(self):
        with self.assertRaises(ValidationError):
            publish_course(self.course.pk, self.admin, "Must not publish")
        with self.assertRaises(ValidationError):
            index_source(self.source.pk, self.admin)
        self.publish()
        self.assertEqual(self.client.get(f"/api/v1/learning/courses/{self.course.pk}").status_code, 200)
        self.source.text = "Changed without a version"
        with self.assertRaises(ImmutableRecordError):
            self.source.save()

    def test_tenant_and_ownership_isolation_and_checkpoint_secrecy(self):
        self.publish()
        response = self.client.get(f"/api/v1/learning/courses/{self.course.pk}")
        self.assertNotIn("answer", response.data["sections"][0]["checkpoint"])
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(f"/api/v1/learning/courses/{self.course.pk}").status_code, 404)
        with self.assertRaises(NotFound):
            section_for(self.foreign, self.section.pk)
        with self.assertRaises(PermissionDenied):
            review_rights(self.source.pk, self.user, "revoked", "Not authorized")

    def test_completion_once_across_replay_and_new_section_versions(self):
        self.publish()
        with self.assertRaises(ValidationError):
            save_progress(self.user, self.section.pk, answer=1)
        row = save_progress(self.user, self.section.pk, position_seconds=12, answer=0)
        self.assertIsNotNone(row.completed_at)
        self.assertIsNotNone(row.ledger_entry_id)
        self.assertEqual(save_progress(self.user, self.section.pk, answer=0).ledger_entry_id, row.ledger_entry_id)
        newer = CourseSection.objects.create(course=self.course, source=self.source, title="Conservation revised", position=1, version=2,
            checkpoint=self.section.checkpoint)
        with self.assertRaises(NotFound):
            section_for(self.user, self.section.pk)
        self.assertEqual(save_progress(self.user, newer.pk, answer=0).ledger_entry_id, row.ledger_entry_id)

    @patch("course.rag.embed_texts", side_effect=vectors)
    def test_retrieval_and_review_never_publish_unverified_text(self, embed):
        self.publish()
        index_source(self.source.pk, self.admin)
        chunk = RetrievalChunk.objects.get()
        with self.assertRaises(NotFound):
            retrieve(self.foreign, self.course.pk, "Energy")
        request = AIRequest.objects.create(user=self.admin, university=self.world["u1"], key="synthetic-generation", fingerprint="f"*64, purpose="rag")
        usage = AIUsage.objects.create(request=request, model="synthetic", capability="chat")
        with patch("course.rag.invoke", return_value={"text": json.dumps({"text": "PRIVATE_DRAFT", "citations": [chunk.pk], "unsupported": False}), "usage_id": usage.pk}):
            draft = generate_explanation(self.section.pk, self.admin, "synthetic-generation")
        self.assertEqual(draft.state, "pending")
        self.assertIsNone(self.client.get(f"/api/v1/learning/courses/{self.course.pk}").data["sections"][0]["explanation"])
        with self.assertRaises(ValidationError):
            review_explanation(draft.pk, self.admin, "approved", "Invalid citations", citations=[999999])
        review_explanation(draft.pk, self.admin, "approved", "Human verified against source", text="Reviewed explanation")
        exposed = self.client.get(f"/api/v1/learning/courses/{self.course.pk}").data["sections"][0]["explanation"]
        self.assertEqual(exposed["text"], "Reviewed explanation")
        self.assertEqual(exposed["citations"][0]["id"], chunk.pk)
        review_rights(self.source.pk, self.admin, "revoked", "Rights revoked")
        self.assertEqual(retrieve(self.user, self.course.pk, "Energy"), [])
        self.assertEqual(self.client.get(f"/api/v1/learning/courses/{self.course.pk}").data["sections"], [])

    @patch("course.audio.import_string", return_value=wav_audio)
    def test_audio_cached_for_second_student_range_and_revocation(self, backend):
        self.publish()
        with patch.dict(os.environ, {"AI_SPEECH_BACKEND": "synthetic.local", "AI_SPEECH_APPROVED": "true"}):
            first = generate_audio(self.section.pk, self.admin, "original")
            self.assertEqual(generate_audio(self.section.pk, self.admin, "original").pk, first.pk)
            self.assertEqual(audio_for(self.peer, self.section.pk, "original").pk, first.pk)
        self.assertEqual(backend.call_count, 1)
        response = self.client.get(f"/api/v1/learning/sections/{self.section.pk}/audio/original", HTTP_RANGE="bytes=0-9")
        self.assertEqual(response.status_code, 206)
        self.assertEqual(len(b"".join(response.streaming_content)), 10)
        response.close()
        review_rights(self.source.pk, self.admin, "revoked", "Synthetic revocation")
        self.assertEqual(self.client.get(f"/api/v1/learning/sections/{self.section.pk}/audio/original").status_code, 404)

    def test_course_quest_uses_owned_completion_and_existing_ledger(self):
        self.publish()
        from quests.models import Quest
        from quests.services import publish_quest, accept_quest, complete_quest
        quest = Quest.objects.create(title="Synthetic course quest", description="Fixture", kind="learning", university=self.world["u1"],
            target_type="course_section", target_id=self.section.pk, completion_rule={}, reward_xp=3,
            starts_at=timezone.now()-timedelta(hours=1), ends_at=timezone.now()+timedelta(hours=1))
        publish_quest(quest, actor=self.admin, reason="Synthetic authored reward")
        accept_quest(quest, self.user)
        other = save_progress(self.peer, self.section.pk, answer=0)
        from quests.services import QuestError
        with self.assertRaises(QuestError):
            complete_quest(quest, self.user, source_id=other.pk)
        response = self.client.patch(f"/api/v1/learning/sections/{self.section.pk}/progress", {"answer": 0},
            format="json", HTTP_IDEMPOTENCY_KEY="course-checkpoint")
        self.assertEqual(response.status_code, 200, response.data)
        proof = CourseProgress.objects.get(pk=response.data["progress_id"], user=self.user)
        detail = self.client.get(f"/api/v1/learning/courses/{self.course.pk}")
        self.assertEqual(detail.data["sections"][0]["progress"]["progress_id"], proof.pk)
        done = complete_quest(quest, self.user, source_id=proof.pk)
        self.assertEqual(done.course_progress_id, proof.pk)
        self.assertEqual(complete_quest(quest, self.user, source_id=proof.pk).ledger_entry_id, done.ledger_entry_id)

    def test_room_course_aggregate_is_consent_based_without_private_answers(self):
        self.publish()
        from classrooms.services import create_room, join
        from classrooms.models import ClassroomMember, RoomCourseShare
        room, code = create_room(self.user, {"name": "Study", "objective": "Learn", "privacy": "code"})
        join(self.peer, room.pk, code)
        RoomCourseShare.objects.create(room=room, section=self.section)
        save_progress(self.peer, self.section.pk, answer=0)
        url = f"/api/v1/classrooms/{room.pk}/courses"
        self.assertEqual(self.client.get(url).data["results"][0]["aggregate"]["completed_members"], 0)
        ClassroomMember.objects.filter(room=room, user=self.peer).update(share_progress=True)
        result = self.client.get(url).data["results"][0]
        self.assertEqual(result["aggregate"], {"consenting_members": 1, "completed_members": 1})
        self.assertNotIn("answers", result)
        self.assertNotIn("members", result)
        self.client.force_authenticate(self.foreign)
        self.assertEqual(self.client.get(url).status_code, 404)


@skipUnless(connection.vendor == "postgresql" and os.environ.get("AI_PGVECTOR_VALIDATED") == "true",
            "Requires isolated PostgreSQL with a separately verified pgvector extension")
class PgVectorRetrievalTests(LearningFixture):
    @patch("course.rag.embed_texts", side_effect=vectors)
    def test_database_cosine_search_keeps_tenant_and_revoked_source_filters(self, embed):
        self.publish()
        index_source(self.source.pk, self.admin)
        self.assertEqual(retrieve(self.user, self.course.pk, "Energy")[0].source_id, self.source.pk)
        with self.assertRaises(NotFound):
            retrieve(self.foreign, self.course.pk, "Energy")
        review_rights(self.source.pk, self.admin, "revoked", "Synthetic revoked source")
        self.assertEqual(retrieve(self.user, self.course.pk, "Energy"), [])
