"""Objective practice rewards, called only by first authoritative submission.

This adapter reads issued evidence rather than XP amounts or client claims.
Theory practice has a separate proof shape and is not enabled by this adapter.
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from accounts.student_verification import eligibility
from common.flags import is_enabled
from news.services import university_id_for
from .economy import _award_locked


@transaction.atomic
def award_objective_completion(*, user, session_id):
    if not is_enabled("coins_v1", user) or not is_enabled("coin_earnings_v1", user):
        return None
    user = get_user_model().objects.select_for_update().get(pk=user.pk)
    if eligibility(user) != "eligible":
        return None
    from cbt.models import PastQuestionsSession
    from cbt.past_questions_practice import valid_practice_answer
    session = PastQuestionsSession.objects.select_for_update().filter(
        pk=session_id, student=user, university_id=university_id_for(user),
        mode="practice", status="submitted").first()
    if session is None or session.config.get("format") != "objective" or session.submitted_at is None:
        return None
    answers = list(session.answers.all())
    if not answers or len(answers) != session.config.get("question_count") or not all(
            valid_practice_answer(answer, session) for answer in answers):
        return None
    return _award_locked(user=user, code="practice", source_type="objective_practice",
        source_id=session.pk, eligible_at=session.submitted_at,
        metadata={"format": "objective", "submitted_at": session.submitted_at.isoformat()})
