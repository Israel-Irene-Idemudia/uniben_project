"""A student's own data, as one JSON-friendly dict (BE-01.6)."""
from django.utils import timezone

from accounts.models import (
    AuthEvent,
    StudentDepartmentHistory,
    UserDebaterProgress,
    UserGpaEntry,
    UserNoteEntry,
    UserPreferences,
    UserProfile,
    UserTimetableEntry,
    UserTodoEntry,
)
from rewards.models import Redemption


def _rows(queryset, fields):
    return list(queryset.values(*fields))


def export_user_data(user):
    from rewards.models import CoinTransaction, CosmeticPurchase, CosmeticEquipment
    from materials.models import MaterialContribution, ContributionDecision
    from cbt.models import TheorySubmission, TheoryVerification, TheoryAppeal, TheoryAppealResolution
    from django.db.models import Q
    from accounts.models import Friendship, Block, VisibilitySetting
    from xp.models import StudentBadge
    from aiassistant.models import AIRequest
    from course.models import CourseProgress
    from classrooms.models import ClassroomMember, Submission, RoomPracticeAttempt
    profile = UserProfile.objects.select_related("faculty", "department", "level").filter(user=user).first()
    prefs = UserPreferences.objects.filter(user=user).first()
    debater = UserDebaterProgress.objects.filter(user=user).first()
    from accounts.models import StudentVerification
    verification = StudentVerification.objects.filter(user=user)
    from accounts.models import StudentEligibilityEvent
    from leaderboards.models import CollectiveActivity, CollectiveMember
    from cbt.models import TournamentEntry, TournamentAppeal, TournamentRewardMovement
    return {
        "coin_transactions": _rows(CoinTransaction.objects.filter(user=user), ["id", "amount", "kind", "source_type", "source_id", "rule_id", "reason", "created_at"]),
        "cosmetic_purchases": _rows(CosmeticPurchase.objects.filter(user=user), ["id", "sku", "item_id", "price", "created_at"]),
        "cosmetic_equipment": _rows(CosmeticEquipment.objects.filter(user=user), ["slot", "purchase_id", "updated_at"]),
        "material_contributions": _rows(MaterialContribution.objects.filter(user=user), ["id", "course_id", "title", "source", "licence", "publication_consent", "created_at"]),
        "contribution_decisions": _rows(ContributionDecision.objects.filter(contribution__user=user), ["contribution_id", "outcome", "reason", "reward_status", "xp_id", "coins_id", "created_at"]),
        "theory_responses": _rows(TheorySubmission.objects.filter(answer__session__student=user), ["id", "answer_id", "rubric_id", "response", "created_at"]),
        "theory_verified_marks": _rows(TheoryVerification.objects.filter(submission__answer__session__student=user), ["id", "submission_id", "version", "grade__scores", "grade__total", "grade__feedback", "created_at"]),
        "theory_appeals": _rows(TheoryAppeal.objects.filter(verification__submission__answer__session__student=user), ["id", "verification_id", "message", "created_at"]),
        "theory_appeal_decisions": _rows(TheoryAppealResolution.objects.filter(appeal__verification__submission__answer__session__student=user), ["appeal_id", "outcome", "replacement_id", "reason", "created_at"]),
        "tournament_entries": _rows(TournamentEntry.objects.filter(user=user), ["id", "tournament_id", "session_id", "created_at"]),
        "tournament_appeals": _rows(TournamentAppeal.objects.filter(entry__user=user), ["id", "entry_id", "result_id", "message", "state", "outcome", "review_reason", "reviewed_at"]),
        "tournament_reward_movements": _rows(TournamentRewardMovement.objects.filter(entry__user=user), ["entry_id", "result_id", "action", "ledger_entry_id", "created_at"]),
        "collective_activity": _rows(CollectiveActivity.objects.filter(user=user), ["id", "kind", "occurred_at", "evidence", "practice_session_id", "quest_progress_id", "attendance_id", "material_id"]),
        "collective_memberships": _rows(CollectiveMember.objects.filter(user=user), ["freeze_id", "faculty_id", "department_id"]),
        "student_eligibility_events": _rows(StudentEligibilityEvent.objects.filter(user=user), ["university_id", "eligible", "source", "created_at"]),
        "student_verification": _rows(verification, ["university_id", "email_verified_at", "affiliation_active", "method", "approved_at", "reward_hold"]),
        "learning_progress": _rows(CourseProgress.objects.filter(user=user), ["section_id", "position_seconds", "started_at", "completed_at", "ledger_entry_id"]),
        "classroom_memberships": _rows(ClassroomMember.objects.filter(user=user), ["room_id", "state", "share_progress", "joined_at"]),
        "classwork": _rows(Submission.objects.filter(user=user), ["assignment_id", "text", "state", "reviewer_id", "reviewed_at", "created_at"]),
        "room_practice": _rows(RoomPracticeAttempt.objects.filter(user=user), ["practice_id", "session_id", "created_at"]),
        "ai_requests": _rows(AIRequest.objects.filter(user=user), ["key", "purpose", "application", "state", "response", "created_at"]),
        "badges": _rows(StudentBadge.objects.filter(user=user), ["badge_id", "trigger_id", "definition", "created_at"]),
        "friendships": _rows(Friendship.objects.filter(Q(first=user) | Q(second=user)), ["first_id", "second_id", "requester_id", "state", "created_at", "updated_at"]),
        "blocks": _rows(Block.objects.filter(user=user), ["blocked_id", "created_at"]),
        "visibility": _rows(VisibilitySetting.objects.filter(user=user), ["discoverability", "profile", "presence"]),
        "generated_at": timezone.now(),
        "account": {
            "username": user.username,
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
            "date_joined": user.date_joined,
        },
        "profile": None
        if profile is None
        else {
            "faculty": profile.faculty.name if profile.faculty else None,
            "department": profile.department.name if profile.department else None,
            "academic_level": profile.level.name if profile.level else None,
            "phone": profile.phone,
            "network": profile.network,
            "student_id": profile.student_id,
            "matric_number": profile.matric_number,
            "points": profile.points,
        },
        "department_history": _rows(
            StudentDepartmentHistory.objects.filter(user=user).order_by("effective_from"),
            ["faculty_name", "department_name", "effective_from", "effective_to", "reason"],
        ),
        "preferences": None
        if prefs is None
        else {
            "notifications_enabled": prefs.notifications_enabled,
            "notification_sound": prefs.notification_sound,
            "theme": prefs.theme,
            "other_settings": prefs.other_settings,
        },
        "timetable": _rows(
            UserTimetableEntry.objects.filter(user=user),
            ["subject", "day", "time", "alarm_enabled", "alarm_times"],
        ),
        "todos": _rows(
            UserTodoEntry.objects.filter(user=user), ["task", "time", "is_completed", "created_at"]
        ),
        "notes": _rows(
            UserNoteEntry.objects.filter(user=user),
            ["note_id", "title", "body", "color", "pinned", "note_updated_at"],
        ),
        "gpa": _rows(
            UserGpaEntry.objects.filter(user=user),
            ["course_code", "course_name", "unit", "grade", "grade_point"],
        ),
        "debater_progress": None
        if debater is None
        else {
            "beginner_score": debater.beginner_score,
            "intermediate_score": debater.intermediate_score,
            "advanced_score": debater.advanced_score,
            "expert_score": debater.expert_score,
        },
        "redemptions": _rows(
            Redemption.objects.filter(user=user),
            ["reward_type", "point_cost", "phone", "network", "status", "created_at"],
        ),
        "login_events": _rows(
            AuthEvent.objects.filter(user=user, kind=AuthEvent.KIND_LOGIN).order_by("-created_at")[:50],
            ["created_at", "success", "detail", "ip_address"],
        ),
    }
