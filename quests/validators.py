"""Server-owned validator registry. Deferred targets fail closed."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Callable

from cbt.models import Exam, ExamSession, PastQuestionsSession
from cbt.past_questions_practice import valid_practice_answer
from cbt.past_questions_scoring import objective_summary
from core.models import Course
from events.models import EventSchedule, EventRegistration


class CompletionRejected(Exception):
    pass


@dataclass(frozen=True)
class Proof:
    kind: str
    record: object


@dataclass(frozen=True)
class Validator:
    configuration: Callable
    completion: Callable


REGISTRY = {}


def register(target_type: str, *, configuration: Callable, completion: Callable) -> None:
    if target_type in REGISTRY:
        raise ValueError("A validator is already registered for this target.")
    REGISTRY[target_type] = Validator(configuration, completion)


def validator_for(target_type: str) -> Validator:
    if target_type not in REGISTRY:
        raise CompletionRejected("This target does not yet have a server validator.")
    return REGISTRY[target_type]


def _past_configuration(quest) -> None:
    rule = quest.completion_rule
    if not isinstance(rule, dict) or set(rule) != {"minimum_score"}:
        raise CompletionRejected("Past Questions requires an explicit minimum_score rule.")
    try:
        value = Decimal(str(rule["minimum_score"]))
        if not value.is_finite() or value < 0:
            raise ValueError
    except (ValueError, InvalidOperation):
        raise CompletionRejected("minimum_score must be a non-negative finite number.")
    if not Exam.objects.filter(pk=quest.target_id, is_published=True, course__level__department__faculty__university_id=quest.university_id).exists():
        raise CompletionRejected("Past Questions target is not in the quest university.")


def _past_completion(quest, user, source_id: int) -> Proof:
    _past_configuration(quest)
    row = ExamSession.objects.select_for_update().filter(
        pk=source_id, student=user, exam_id=quest.target_id,
        status__in=[ExamSession.STATUS_SUBMITTED, ExamSession.STATUS_GRADED],
        submitted_at__gte=quest.starts_at, submitted_at__lt=quest.ends_at,
        started_at__isnull=False, score__isnull=False,
    ).first()
    if row is None or row.started_at > row.submitted_at or row.score < Decimal(str(quest.completion_rule["minimum_score"])):
        raise CompletionRejected("No qualifying completed Past Questions session was found.")
    return Proof("session", row)


def _event_configuration(quest, *, historical=False) -> None:
    if quest.completion_rule != {}:
        raise CompletionRejected("Event attendance uses an empty rule; attendance is verified by staff.")
    if not EventSchedule.objects.filter(pk=quest.target_id, university_id=quest.university_id, state__in=["published", "retired"] if historical else ["published"]).exists():
        raise CompletionRejected("The target event is not published in the quest university.")


def _event_completion(quest, user, source_id: int) -> Proof:
    _event_configuration(quest, historical=True)
    row = EventRegistration.objects.select_for_update().filter(
        pk=source_id, user=user, event_id=quest.target_id,
        attended_at__gte=quest.starts_at, attended_at__lt=quest.ends_at,
        verified_by__isnull=False,
    ).first()
    if row is None:
        raise CompletionRejected("No verified event attendance was found.")
    return Proof("attendance", row)


register("past_questions", configuration=_past_configuration, completion=_past_completion)
register("event", configuration=_event_configuration, completion=_event_completion)


def _practice_configuration(quest) -> None:
    rule = quest.completion_rule
    if not isinstance(rule, dict) or set(rule) != {"minimum_score"}:
        raise CompletionRejected("An explicit minimum_score is required for this practice quest.")
    try:
        score = Decimal(str(rule["minimum_score"]))
        if not score.is_finite() or score < 0:
            raise ValueError
    except (ValueError, InvalidOperation):
        raise CompletionRejected("minimum_score must be non-negative and finite.")
    if not Course.objects.filter(pk=quest.target_id, level__department__faculty__university_id=quest.university_id).exists() or not Exam.objects.filter(course_id=quest.target_id, is_published=True).exists():
        raise CompletionRejected("The practice target requires a published course bank in this university.")


def _practice_completion(quest, user, source_id) -> Proof:
    _practice_configuration(quest)
    row = PastQuestionsSession.objects.select_for_update().filter(
        pk=source_id, student=user, mode="practice", status="submitted",
        config__course_id=quest.target_id,
        submitted_at__gte=quest.starts_at, submitted_at__lt=quest.ends_at,
    ).first()
    if row is None or row.submitted_at < row.started_at:
        raise CompletionRejected("No qualifying completed practice session was found.")
    answers = list(row.answers.all())
    if not answers or len(answers) != row.config.get("question_count") or not all(valid_practice_answer(answer, row) for answer in answers) or any(answer.snapshot.get("qtype") not in {"mcq", "multi"} for answer in answers):
        raise CompletionRejected("Every issued practice question must have a valid saved answer.")
    result = objective_summary(answers)
    if result != {key: row.result.get(key) for key in result} or Decimal(result["score"]) < Decimal(str(quest.completion_rule["minimum_score"])):
        raise CompletionRejected("The frozen practice result does not satisfy this authored quest.")
    return Proof("past_questions_session", row)


register("past_questions_practice", configuration=_practice_configuration, completion=_practice_completion)


def _section_configuration(quest):
    from course.models import CourseSection
    if quest.completion_rule != {} or not CourseSection.objects.filter(pk=quest.target_id, course__university_id=quest.university_id,
            course__state="published", source__rights="approved").exists():
        raise CompletionRejected("Course-section quests require an approved section and an empty rule.")


def _section_completion(quest, user, source_id):
    from course.learning import section_for
    from course.models import CourseProgress
    from rest_framework.exceptions import APIException
    _section_configuration(quest)
    try:
        section_for(user, quest.target_id)
    except APIException:
        raise CompletionRejected("Current section access is required.")
    row = CourseProgress.objects.select_for_update().filter(pk=source_id, user=user, section_id=quest.target_id,
        completed_at__gte=quest.starts_at, completed_at__lt=quest.ends_at).first()
    if row is None:
        raise CompletionRejected("No owned checkpoint completion satisfies this quest.")
    return Proof("course_progress", row)


register("course_section", configuration=_section_configuration, completion=_section_completion)
