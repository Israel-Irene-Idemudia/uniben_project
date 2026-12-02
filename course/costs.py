"""Measured course usage; unknown prices are explicit and never zero-filled."""
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from common.models import AuditLog
from common.services import get_setting, log_audit
from .models import Explanation, AudioAsset, CourseProgress, LearningCourse


def report(course, days=7):
    from aiassistant.models import AIUsage
    since = timezone.now()-timedelta(days=days)
    ids = Explanation.objects.filter(section__course=course, created_at__gte=since, usage__isnull=False).values("usage_id")
    inference = AIUsage.objects.filter(pk__in=ids)
    audio = AudioAsset.objects.filter(section__course=course, created_at__gte=since)
    known = (inference.aggregate(total=Sum("cost"))["total"] or Decimal(0))+(audio.aggregate(total=Sum("cost"))["total"] or Decimal(0))
    unknown = inference.filter(cost=None).count()+audio.filter(cost=None).count()
    learners = CourseProgress.objects.filter(section__course=course, started_at__gte=since).values("user_id").distinct().count()
    return {"course_id": course.pk, "days": days, "known_generation_cost": str(known), "unknown_cost_records": unknown,
            "generation_records": inference.count()+audio.count(), "active_learners": learners,
            "known_generation_cost_per_learner": str(known/learners) if learners else None,
            "complete_operating_cost": False}


@transaction.atomic
def scan_alerts():
    config = get_setting("course.cost_alert")
    try:
        days, ceiling = config["days"], Decimal(str(config["ceiling"]))
        if type(days) is not int or not 1 <= days <= 366 or not ceiling.is_finite() or ceiling < 0:
            raise ValueError
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return {"status": "configuration_required", "alerts": 0}
    count = 0
    for course in LearningCourse.objects.select_for_update().filter(state="published").order_by("pk"):
        result = report(course, days)
        if Decimal(result["known_generation_cost"]) <= ceiling:
            continue
        if AuditLog.objects.filter(action="course.cost_alert", target_type="LearningCourse", target_id=str(course.pk),
                                   created_at__gte=timezone.now()-timedelta(days=days)).exists():
            continue
        log_audit(actor=None, action="course.cost_alert", target_type="LearningCourse", target_id=course.pk,
                  reason="Configured measured generation-cost ceiling exceeded; operator review required", after=result)
        count += 1
    return {"status": "ready", "alerts": count}
