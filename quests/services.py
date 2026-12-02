"""Quest lifecycle and server-validated, idempotent XP claims."""
import re
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.account_state import ACTIVE, get_account_state
from accounts.models import UserProfile
from cbt.models import ExamSession
from common.flags import is_enabled
from common.services import log_audit
from xp.services import award_xp

from .models import Quest, QuestProgress
from .validators import CompletionRejected, validator_for


class QuestError(Exception):
    pass


def _reason(reason: str) -> str:
    if not reason or not reason.strip():
        raise QuestError("A reason is required.")
    return reason.strip()


def check_publishable(quest: Quest) -> None:
    if quest.state != "draft":
        raise QuestError("Only a draft quest can be published.")
    if quest.repeatable or quest.kind == "group":
        raise QuestError("Repeat schedules and group completion policies are not configured.")
    try:
        quest.full_clean()
        validator_for(quest.target_type).configuration(quest)
    except (ValidationError, CompletionRejected) as exc:
        raise QuestError(str(exc))


def publish_quest(quest: Quest, *, actor, reason: str) -> Quest:
    reason = _reason(reason)
    if not actor or not actor.has_perm("quests.change_quest"):
        raise QuestError("Quest authoring permission is required.")
    with transaction.atomic():
        quest = Quest.objects.select_for_update().get(pk=quest.pk)
        check_publishable(quest)
        quest.state = "published"
        quest.save(update_fields=["state"])
        log_audit(actor=actor, action="quest.publish", target_type="Quest", target_id=quest.pk, reason=reason)
        return quest


def retire_quest(quest: Quest, *, actor, reason: str) -> Quest:
    reason = _reason(reason)
    if not actor or not actor.has_perm("quests.change_quest"):
        raise QuestError("Quest authoring permission is required.")
    with transaction.atomic():
        quest = Quest.objects.select_for_update().get(pk=quest.pk)
        if quest.state == "retired":
            return quest
        quest.state, quest.retired_at = "retired", timezone.now()
        quest.save(update_fields=["state", "retired_at"])
        log_audit(actor=actor, action="quest.retire", target_type="Quest", target_id=quest.pk, reason=reason)
        return quest


def available_quests(user):
    from news.models import HiddenContent
    profile = UserProfile.objects.select_related("faculty", "department", "level").filter(user=user).first()
    now = timezone.now()
    qs = Quest.objects.filter(state="published", starts_at__lte=now, ends_at__gt=now).exclude(pk__in=HiddenContent.objects.filter(kind="quest").values("object_id")).filter(Q(season_id=None) | Q(season__state="open"))
    if profile is None or profile.faculty_id is None or profile.faculty.university_id is None:
        return qs.none()
    qs = qs.filter(university_id=profile.faculty.university_id)
    qs = qs.filter(Q(faculty_id=None) | Q(faculty_id=profile.faculty_id))
    qs = qs.filter(Q(department_id=None) | Q(department_id=profile.department_id))
    match = re.fullmatch(r"([0-9]+)L?", profile.level.name.strip(), re.IGNORECASE) if profile.level_id else None
    if match:
        level = int(match[1])
        qs = qs.filter(Q(min_academic_level=None) | Q(min_academic_level__lte=level)).filter(Q(max_academic_level=None) | Q(max_academic_level__gte=level))
    else:
        qs = qs.filter(min_academic_level=None, max_academic_level=None)
    if not is_enabled("quests.group", user):
        qs = qs.exclude(kind="group")
    # Repeatable schedules are deliberately not guessed; authoring refuses them.
    return qs.filter(repeatable=False).select_related("season")


def activities_for(user):
    from news.models import HiddenContent
    """Available quests plus the caller's own accepted/expired history."""
    eligible = available_quests(user)
    university_id = UserProfile.objects.filter(user=user).values_list("faculty__university_id", flat=True).first()
    if university_id is None:
        return Quest.objects.none()
    return Quest.objects.filter(university_id=university_id).exclude(pk__in=HiddenContent.objects.filter(kind="quest").values("object_id")).filter(
        Q(pk__in=eligible.values("pk")) | Q(progress__user=user)
    ).distinct()


def _eligible(quest: Quest, user) -> None:
    if not user.is_active or get_account_state(user) != ACTIVE:
        raise QuestError("This account cannot participate.")
    if not available_quests(user).filter(pk=quest.pk).exists():
        raise QuestError("This quest is not available to you.")


def accept_quest(quest: Quest, user) -> QuestProgress:
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        quest = Quest.objects.select_for_update().get(pk=quest.pk)
        _eligible(quest, user)
        progress, created = QuestProgress.objects.get_or_create(user=user, quest=quest, defaults={"accepted_at": timezone.now()})
        if created:
            log_audit(actor=user, action="quest.accept", target_type="Quest", target_id=quest.pk, reason="Student accepted an available quest.")
        return progress


def complete_quest(quest: Quest, user, *, source_id=None, source_token=None, past_questions_session_id=None) -> QuestProgress:
    with transaction.atomic():
        # Match XP's lock ordering: user before quest/progress/source rows.
        get_user_model().objects.select_for_update().get(pk=user.pk)
        quest = Quest.objects.select_for_update().get(pk=quest.pk)
        _eligible(quest, user)
        if sum(value is not None for value in (source_id, source_token, past_questions_session_id)) != 1:
            raise QuestError("Provide one completion source.")
        if past_questions_session_id is not None:
            if quest.target_type != "past_questions_practice":
                raise QuestError("This target does not accept a new practice-session UUID.")
            try:
                source_id = UUID(str(past_questions_session_id))
            except (ValueError, TypeError, AttributeError):
                raise QuestError("A valid practice-session UUID is required.")
        elif quest.target_type == "past_questions_practice":
            raise QuestError("Use past_questions_session_id for this target.")
        if source_token is not None:
            if quest.target_type != "past_questions":
                raise QuestError("Only Past Questions accepts a session token.")
            source_id = ExamSession.objects.filter(token=source_token, student=user).values_list("pk", flat=True).first()
            if source_id is None:
                raise QuestError("No qualifying completed Past Questions session was found.")
        if quest.target_type != "past_questions_practice" and (isinstance(source_id, bool) or not isinstance(source_id, int) or source_id <= 0):
            raise QuestError("A positive source ID is required.")
        progress = QuestProgress.objects.select_for_update().filter(user=user, quest=quest).first()
        if progress is None:
            raise QuestError("Accept the quest before completing it.")
        if progress.state == "claimed":
            if source_id != (progress.session_id or progress.attendance_id or progress.past_questions_session_id or progress.course_progress_id):
                raise QuestError("This quest was already completed with a different source.")
            return progress
        if progress.state != "in_progress":
            raise QuestError("This quest cannot be completed in its current state.")
        try:
            proof = validator_for(quest.target_type).completion(quest, user, source_id)
        except CompletionRejected as exc:
            raise QuestError(str(exc))
        progress.state, progress.completed_at = "completed", timezone.now()
        setattr(progress, proof.kind, proof.record)
        progress.save(update_fields=["state", "completed_at", proof.kind])
        log_audit(actor=user, action="quest.complete", target_type="Quest", target_id=quest.pk, reason="Server validated the completion record.")
        result = award_xp(
            user, action_code="quest_complete", amount=quest.reward_xp,
            source_feature="quests", source_record_id=str(quest.pk),
            idempotency_key=f"quest:{quest.pk}:user:{user.pk}",
            metadata={"source_type": proof.kind, "source_id": proof.record.pk if isinstance(proof.record.pk, int) else str(proof.record.pk)},
        )
        progress.state, progress.ledger_entry, progress.claimed_at = "claimed", result.entry, timezone.now()
        progress.save(update_fields=["state", "ledger_entry", "claimed_at"])
        from rewards.earning import quest_reward
        quest_reward(progress)
        log_audit(actor=user, action="quest.claim", target_type="Quest", target_id=quest.pk, reason="Quest reward recorded in XP ledger.")
        return progress
