"""Owned unfinished practice and explicitly department-scoped authored quests."""
from django.db.models import Q
from django.utils import timezone
from cbt.models import PastQuestionsSession
from quests.services import available_quests
from quests.models import QuestProgress
from .services import profile_for


def recommended_items(user, config, cap):
    if config is None:
        return []
    rows = []
    sessions = PastQuestionsSession.objects.filter(student=user, mode="practice", status="in_progress").filter(Q(deadline=None) | Q(deadline__gt=timezone.now())).order_by("-started_at", "pk")[:cap]
    for session in sessions:
        rows.append({"key": f"practice:{session.pk}", "kind": "recommendation", "source_type": "practice", "source_id": str(session.pk), "title": "Resume your practice", "is_recommendation": True, "reason": "unfinished_practice", "deep_link": f"/past-questions/sessions/{session.pk}", **config})
    profile = profile_for(user)
    if profile and profile.department_id:
        for quest in available_quests(user).filter(department_id=profile.department_id).exclude(pk__in=QuestProgress.objects.filter(user=user, state__in=["completed", "claimed"]).values("quest_id")).order_by("pk")[:cap]:
            rows.append({"key": f"recommended_quest:{quest.pk}", "kind": "recommendation", "source_type": "quest", "source_id": str(quest.pk), "title": quest.title, "is_recommendation": True, "reason": "department_quest", "deep_link": f"/quests/{quest.pk}", **config})
    return rows


def recommendation_visible(user, item):
    if item["source_type"] == "practice":
        return PastQuestionsSession.objects.filter(pk=item["source_id"], student=user, mode="practice", status="in_progress").filter(Q(deadline=None) | Q(deadline__gt=timezone.now())).exists()
    profile = profile_for(user)
    return bool(profile and profile.department_id and available_quests(user).filter(pk=item["source_id"], department_id=profile.department_id).exclude(pk__in=QuestProgress.objects.filter(user=user, state__in=["completed", "claimed"]).values("quest_id")).exists())
