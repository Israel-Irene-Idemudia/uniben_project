from django.db.models.signals import post_save
from django.dispatch import receiver
from cbt.models import PastQuestionsSession
from quests.models import QuestProgress
from events.models import EventRegistration
from common.flags import is_enabled
from common.services import log_audit
from .activity_collective import record_activity
from .services import RuleSetError


def ingest(kind, instance, user):
    if not is_enabled("collective_v1", user):
        return
    try:
        record_activity(kind=kind, source_id=instance.pk)
    except RuleSetError:
        # Learning/results remain available when there is no qualifying proof.
        log_audit(actor=None, action="collective.activity.ineligible", target_type=type(instance).__name__,
            target_id=instance.pk, reason="Source did not satisfy the collective proof validator")


@receiver(post_save, sender=PastQuestionsSession)
def submitted_practice(sender, instance, raw=False, **kwargs):
    if not raw and instance.mode == "practice" and instance.status == "submitted" and instance.university_id:
        ingest("practice", instance, instance.student)


@receiver(post_save, sender=QuestProgress)
def completed_quest(sender, instance, raw=False, **kwargs):
    if not raw and instance.state in ("completed", "claimed"):
        ingest("quest", instance, instance.user)


@receiver(post_save, sender=EventRegistration)
def verified_attendance(sender, instance, raw=False, **kwargs):
    if not raw and instance.attended_at and instance.verified_by_id:
        ingest("participation", instance, instance.user)
