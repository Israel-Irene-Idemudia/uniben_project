from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError
from common.models import FeatureFlag
from accounts.social import transition
from accounts.account_state import SUSPENDED, set_account_state
from cbt.test_past_questions_sessions import SessionFixture
from classrooms.models import Classroom, ClassroomMember, Assignment, Submission, RoomPractice
from classrooms.services import create_room, join, manage, room_for, submit, start_practice


class ClassroomTests(SessionFixture):
    def setUp(self):
        super().setUp()
        FeatureFlag.objects.filter(name__in=["classrooms", "friends"]).update(enabled=True)
        self.room, self.code = create_room(self.student, {"name": "Synthetic room", "objective": "Learn together", "privacy": "code"})

    def test_code_is_hashed_rotation_revokes_and_membership_required(self):
        self.assertNotEqual(self.room.code_hash, self.code)
        with self.assertRaises(NotFound):
            room_for(self.peer, self.room.pk)
        old = self.code
        self.code = manage(self.student, self.room.pk, "rotate")["join_code"]
        with self.assertRaises(NotFound):
            join(self.peer, self.room.pk, old)
        join(self.peer, self.room.pk, self.code)
        self.assertEqual(room_for(self.peer, self.room.pk).pk, self.room.pk)

    def test_invitation_requires_opt_in_and_ban_prevents_rejoin(self):
        room, _ = create_room(self.student, {"name": "Invite room", "objective": "Study", "privacy": "invite"})
        manage(self.student, room.pk, "invite", self.peer.pk)
        self.client.force_authenticate(self.peer)
        invitation = self.client.get("/api/v1/classrooms").data["results"][0]
        self.assertEqual(invitation["membership_state"], "invited")
        self.assertNotIn("join_code", invitation)
        with self.assertRaises(NotFound):
            room_for(self.peer, room.pk)
        join(self.peer, room.pk)
        self.assertEqual(self.client.get("/api/v1/classrooms").data["results"][0]["membership_state"], "active")
        manage(self.student, room.pk, "ban", self.peer.pk)
        self.assertEqual(self.client.get("/api/v1/classrooms").data["results"], [])
        with self.assertRaises(NotFound):
            join(self.peer, room.pk)

    def test_block_and_suspension_revoke_room_access(self):
        join(self.peer, self.room.pk, self.code)
        transition(self.student, self.peer.pk, "block")
        with self.assertRaises(NotFound):
            room_for(self.peer, self.room.pk)
        with self.assertRaises(NotFound):
            join(self.peer, self.room.pk, self.code)
        transition(self.student, self.peer.pk, "unblock")
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic suspension")
        with self.assertRaises(NotFound):
            room_for(self.peer, self.room.pk)

    def test_assignments_require_submission_and_owner_review_no_reward(self):
        join(self.peer, self.room.pk, self.code)
        assignment = Assignment.objects.create(room=self.room, title="Synthetic assignment", instructions="Answer")
        row = submit(self.peer, self.room.pk, assignment.pk, "Private student answer")
        self.assertEqual(row.state, "submitted")
        with self.assertRaises(ValidationError):
            submit(self.peer, self.room.pk, assignment.pk, "Overwrite")
        url = f"/api/v1/classrooms/{self.room.pk}/submissions/{row.pk}/review"
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.post(url, {"state": "complete"}, format="json", HTTP_IDEMPOTENCY_KEY="self-grade").status_code, 403)
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.post(url, {"state": "complete"}, format="json", HTTP_IDEMPOTENCY_KEY="owner-grade").status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.reviewer_id, self.student.pk)
        from xp.models import XPLedgerEntry
        self.assertFalse(XPLedgerEntry.objects.filter(user=self.peer).exists())

    def test_room_practice_reuses_original_session_and_hides_peer_results(self):
        join(self.peer, self.room.pk, self.code)
        practice = RoomPractice.objects.create(room=self.room, title="Shared objective practice", config=self.config)
        a = start_practice(self.student, self.room.pk, practice.pk)
        b = start_practice(self.peer, self.room.pk, practice.pk)
        self.assertNotEqual(a.pk, b.pk)
        self.assertEqual(start_practice(self.peer, self.room.pk, practice.pk).pk, b.pk)
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(f"/api/v1/past-questions/sessions/{a.pk}").status_code, 404)

    def test_room_reporting_routes_to_existing_moderation(self):
        join(self.peer, self.room.pk, self.code)
        from news.moderation import create_report, moderate
        report = create_report(self.peer, {"target_type": "room", "target_id": str(self.room.pk), "category": "abuse", "description": "Synthetic report"})
        moderate(report.pk, actor=self.admin, action="hide", reason="Synthetic investigation")
        with self.assertRaises(NotFound):
            room_for(self.student, self.room.pk)

    def test_nonmember_cross_university_and_closed_writes(self):
        from core.models import University, Faculty, Department
        from accounts.models import UserProfile
        u = University.objects.create(code="other-room-u", name="Other")
        f = Faculty.objects.create(name="Other", university=u)
        d = Department.objects.create(name="Other", faculty=f)
        UserProfile.objects.filter(user=self.peer).update(department=d, faculty=f)
        with self.assertRaises(NotFound):
            join(self.peer, self.room.pk, self.code)
        manage(self.student, self.room.pk, "close")
        self.assertEqual(room_for(self.student, self.room.pk).state, "closed")
        with self.assertRaises(ValidationError):
            manage(self.student, self.room.pk, "rotate")

    def test_consent_is_owned_and_private_by_default(self):
        member = join(self.peer, self.room.pk, self.code)
        self.assertFalse(member.share_progress)
        self.client.force_authenticate(self.peer)
        response = self.client.patch(f"/api/v1/classrooms/{self.room.pk}/consent", {"share_progress": True},
                                     format="json", HTTP_IDEMPOTENCY_KEY="consent")
        self.assertEqual(response.status_code, 200)
        member.refresh_from_db()
        self.assertTrue(member.share_progress)
        self.assertFalse(ClassroomMember.objects.get(room=self.room, user=self.student).share_progress)
