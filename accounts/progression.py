"""Personal progress from existing lifetime boards and authored quests."""
from django.db.models import Q, Sum
from django.utils import timezone
from accounts.account_state import ACTIVE, get_account_state
from accounts.models import StudentDepartmentHistory
from leaderboards.boards import BoardWindow, personal_board
from quests.models import QuestProgress
from quests.services import available_quests
from xp.models import XPLedgerEntry, XPRule
from xp.services import lagos_day_bounds


def progression_context(profile) -> dict:
    result = {"personal_rank": None, "department_rank": None, "rank_period": "lifetime", "suggested_activities": []}
    user = profile.user
    if get_account_state(user) != ACTIVE:
        return result
    faculty = profile.faculty or (profile.department.faculty if profile.department else None)
    university = faculty.university if faculty else None
    if university is None:
        return result
    department = profile.department
    if department and department.faculty.university_id != university.pk:
        department = None
    for scope, unit, key in [("university", university, "personal_rank"), ("department", department, "department_rank")]:
        if unit:
            page = personal_board(scope=scope, unit_id=unit.pk, window=BoardWindow(), viewer_id=user.pk, limit=0, around=0)
            result[key] = page.me.rank if page.me else None
    now = timezone.now()
    history = StudentDepartmentHistory.objects.filter(user=user, department=department, faculty__university=university, effective_from__lte=now).filter(Q(effective_to=None) | Q(effective_to__gt=now))
    if department is None or not history.exists():
        return result
    rule = XPRule.objects.filter(action_code="quest_complete", is_active=True).first()
    if rule is None:
        return result
    start, end = lagos_day_bounds(now)
    if rule.daily_cap is not None:
        earned = XPLedgerEntry.objects.filter(user=user, kind=XPLedgerEntry.KIND_AWARD, reason_code="quest_complete", created_at__gte=start, created_at__lt=end).aggregate(total=Sum("amount"))["total"] or 0
        if earned >= rule.daily_cap:
            return result
    claimed = QuestProgress.objects.filter(user=user, state__in=["claimed", "completed"]).values("quest_id")
    # A bounded preview; the complete feed remains cursor-paginated.
    candidates = available_quests(user).exclude(pk__in=claimed)[:10]
    result["suggested_activities"] = [
        {"quest_id": q.pk, "title": q.title, "target_type": q.target_type,
         "reward_xp": q.reward_xp, "improves": ["personal_rank", "department_rank"], "subject_to_xp_rules": True}
        for q in candidates
    ]
    return result
