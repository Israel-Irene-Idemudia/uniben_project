from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from cbt.past_questions_services import require_active
from common.flags import is_enabled
from common.services import log_audit
from news.services import university_id_for, profile_for
from .models import LearningCourse, CourseSection, SourceMaterial, CourseProgress


def available_courses(user):
    require_active(user)
    if not is_enabled("courses_audio", user):
        return LearningCourse.objects.none()
    profile = profile_for(user)
    if profile is None:
        return LearningCourse.objects.none()
    return LearningCourse.objects.filter(state="published", university_id=university_id_for(user),
        university__is_active=True, faculty__is_active=True, faculty_id=profile.faculty_id).filter(Q(department=None) | Q(department_id=profile.department_id))


def latest_sections(course):
    from django.db.models import OuterRef, Subquery
    newest = CourseSection.objects.filter(course_id=OuterRef("course_id"), position=OuterRef("position")).order_by("-version").values("pk")[:1]
    return course.sections.filter(pk=Subquery(newest)).select_related("source", "course").order_by("position")


def current_sources():
    from django.db.models import Exists, OuterRef
    newer = SourceMaterial.objects.filter(course_id=OuterRef("course_id"), reference=OuterRef("reference"), version__gt=OuterRef("version"))
    return SourceMaterial.objects.annotate(superseded=Exists(newer)).filter(rights="approved", superseded=False)


def section_for(user, pk):
    section = CourseSection.objects.select_related("course", "source").filter(pk=pk, course__in=available_courses(user), source__in=current_sources()).first()
    if section is None or not latest_sections(section.course).filter(pk=pk).exists():
        raise NotFound("Current approved section not found.")
    return section


def require_reviewer(actor, course):
    require_active(actor)
    if not actor.is_staff or not actor.has_perm("course.review_coursecontent") or university_id_for(actor) != course.university_id:
        raise PermissionDenied("A reviewer in the course university is required.")


@transaction.atomic
def review_rights(source_id, actor, state, reason):
    source = SourceMaterial.objects.select_for_update().select_related("course").filter(pk=source_id).first()
    if source is None:
        raise NotFound("Source not found.")
    require_reviewer(actor, source.course)
    if state not in {"approved", "revoked"} or not reason.strip() or not source.rights_basis.strip() or not source.text.strip():
        raise ValidationError("Written rights basis, source text and a review reason are required.")
    source.rights, source.reviewed_by = state, actor
    source.save(update_fields=["rights", "reviewed_by"])
    log_audit(actor=actor, action="course.rights", target_type="SourceMaterial", target_id=source.pk,
              reason=reason, after={"rights": state, "source_hash": source.content_hash})
    return source


@transaction.atomic
def publish_course(course_id, actor, reason):
    course = LearningCourse.objects.select_for_update().filter(pk=course_id).first()
    if course is None:
        raise NotFound("Course not found.")
    require_reviewer(actor, course)
    course.full_clean()
    sections = list(latest_sections(course))
    current = set(current_sources().filter(course=course).values_list("pk", flat=True))
    if not reason.strip() or not sections or any(row.source_id not in current for row in sections):
        raise ValidationError("Publication requires current approved sources and a reason.")
    course.state = "published"
    course.save(update_fields=["state"])
    log_audit(actor=actor, action="course.publish", target_type="LearningCourse", target_id=course.pk, reason=reason)
    from common.jobs import enqueue
    if is_enabled("courses_audio", actor):
        for section in sections:
            enqueue("course_pipeline", f"course-index:{section.pk}", {"section_id": section.pk, "actor_id": actor.pk,
                "task": "index", "request_key": f"course-generate:{section.pk}"})
    return course


@transaction.atomic
def save_progress(user, pk, *, position_seconds=None, answer=None):
    get_user_model().objects.select_for_update().get(pk=user.pk)
    section = section_for(user, pk)
    row, _ = CourseProgress.objects.select_for_update().get_or_create(section=section, user=user)
    if position_seconds is not None:
        if type(position_seconds) is not int or not 0 <= position_seconds <= 86400:
            raise ValidationError("Use a bounded non-negative listening position.")
        row.position_seconds = position_seconds
    if answer is not None and row.completed_at is None:
        if type(answer) is not int or answer != section.checkpoint["answer"]:
            raise ValidationError("The checkpoint answer is not correct.")
        row.completed_at = timezone.now()
        from xp.services import award_xp, UnknownXPAction
        try:
            result = award_xp(user, action_code="course_section_complete", source_feature="course_section",
                              source_record_id=f"{section.course_id}:{section.position}",
                              idempotency_key=f"course-section:{section.course_id}:{section.position}")
            row.ledger_entry = result.entry
        except UnknownXPAction:
            pass  # Learning remains available when the reward rule is disabled.
        log_audit(actor=user, action="course.complete", target_type="CourseSection", target_id=section.pk,
                  reason="Authored checkpoint passed", after={"source_version": section.source.version})
    row.save()
    return row
