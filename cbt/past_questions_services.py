"""Session authority, independent of legacy quiz timing and grading."""
from datetime import datetime, timedelta
import random
import secrets

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from accounts.account_state import ACTIVE, get_account_state
from accounts.models import UserProfile
from common.exceptions import ConflictError
from common.services import log_audit
from .models import Answer, PastQuestionsSession, Question
from .past_questions_serializers import AnswerInput, SessionConfiguration


def require_active(student) -> None:
    if not student or not student.is_active or get_account_state(student) != ACTIVE:
        raise PermissionDenied("An active student account is required.")


def _question_snapshot(question: Question, rng: random.Random) -> dict | None:
    options = list(question.options.all())
    correct = [option.pk for option in options if option.is_correct]
    if not question.text.strip() or question.marks <= 0 or len(options) < 2 or any(not option.text.strip() for option in options):
        return None
    if not correct or (question.qtype == "mcq" and len(correct) != 1):
        return None
    rng.shuffle(options)
    return {
        "text": question.text, "qtype": question.qtype, "marks": str(question.marks),
        "topic": question.topic, "difficulty": question.difficulty,
        "explanation": question.explanation,
        "options": [{"id": option.pk, "text": option.text} for option in options],
        "correct_option_ids": correct,
    }


def published_question_pool(*, student, course_id=None):
    """Shared tenant, rights and publication boundary for discovery and starts."""
    require_active(student)
    profile = UserProfile.objects.select_related("department__faculty", "faculty").filter(user=student).first()
    faculty = (profile.department.faculty if profile.department_id else profile.faculty) if profile else None
    university_id = faculty.university_id if faculty else None
    if university_id is None:
        raise ValidationError({"course_id": ["A university profile is required to select published questions."]})
    return question_pool_for_university(university_id, course_id)


def question_pool_for_university(university_id, course_id=None):
    """Internal admission boundary; callers must establish the university."""
    exam_filters = {
        "examquestion__exam__is_published": True,
        "examquestion__exam__course__level__department__faculty__university_id": university_id,
    }
    if course_id is not None:
        exam_filters["examquestion__exam__course_id"] = course_id
    return Question.objects.filter(rights_status="cleared", qtype__in=["mcq", "multi"], **exam_filters)


def start_session(*, student, config: dict) -> PastQuestionsSession:
    require_active(student)
    serializer = SessionConfiguration(data=config)
    serializer.is_valid(raise_exception=True)
    config = dict(serializer.validated_data)
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=student.pk)
        pool = published_question_pool(student=student, course_id=config.get("course_id"))
        if config.get("topic"):
            pool = pool.filter(topic=config["topic"])
        if config.get("difficulty"):
            pool = pool.filter(difficulty=config["difficulty"])
        seed = secrets.token_hex(32)
        rng = random.Random(seed)
        candidates = list(pool.order_by("pk").distinct().prefetch_related("options"))
        rng.shuffle(candidates)
        issued = []
        for question in candidates:
            snapshot = _question_snapshot(question, rng)
            if snapshot is not None:
                issued.append((question, snapshot))
            if len(issued) == config["question_count"]:
                break
        if len(issued) != config["question_count"]:
            raise ValidationError({"question_count": ["Not enough eligible published objective questions match this configuration."]})
        now = timezone.now()
        from news.services import university_id_for
        return create_issued_session(student=student, university_id=university_id_for(student), config=config,
            issued=issued, seed=seed, now=now)


def create_issued_session(*, student, university_id, config, issued, seed, now):
    """Shared private writer for already validated issued question snapshots."""
    if not issued or len(issued) != config["question_count"]:
        raise ValidationError("Issued question count is invalid.")
    deadline = now + timedelta(seconds=config["time_limit_seconds"]) if "time_limit_seconds" in config else None
    session = PastQuestionsSession.objects.create(student=student, university_id=university_id, config=config,
        mode=config["mode"], seed=seed, started_at=now, deadline=deadline)
    Answer.objects.bulk_create([Answer(session=session, question=question, position=index, snapshot=snapshot)
        for index, (question, snapshot) in enumerate(issued, 1)])
    log_audit(actor=student, action="past_questions.start", target_type="PastQuestionsSession", target_id=session.pk,
        reason="Server issued a question session", after={"mode": session.mode, "question_count": len(issued)})
    return session


def owned_session(*, student, session_id, lock: bool = False) -> PastQuestionsSession:
    require_active(student)
    query = PastQuestionsSession.objects.filter(student=student)
    if lock:
        query = query.select_for_update()
    try:
        return query.get(pk=session_id)
    except PastQuestionsSession.DoesNotExist:
        raise NotFound("Session not found.")


class SessionExpired(ConflictError):
    default_detail = "The competitive session has expired; no official submission was accepted."


def expire_competitive(session: PastQuestionsSession, now: datetime) -> bool:
    """Caller holds the session row lock; do not expire an accepted result."""
    if session.mode == "competitive" and session.status == "in_progress" and session.deadline is not None and now >= session.deadline:
        session.status = "expired"
        session.save(update_fields=["status"])
        log_audit(actor=session.student, action="past_questions.expire", target_type="PastQuestionsSession", target_id=session.pk, reason="Competitive server deadline elapsed", after={"status": "expired"})
    return session.status == "expired"


def read_session(*, student, session_id) -> PastQuestionsSession:
    with transaction.atomic():
        session = owned_session(student=student, session_id=session_id, lock=True)
        expire_competitive(session, timezone.now())
        return session


def require_writable(session: PastQuestionsSession, *, at: datetime | None = None) -> datetime:
    now = at or timezone.now()
    if session.status != "in_progress":
        raise ConflictError("This session is no longer in progress.")
    if session.mode == "competitive" and (session.deadline is None or now < session.started_at):
        raise ConflictError("The competitive session has no valid open time window.")
    if session.deadline is not None and now >= session.deadline:
        raise ConflictError("The server deadline has passed; answers can no longer be changed.")
    return now


def save_answer(*, student, session_id, question_id: int, data: dict) -> Answer:
    serializer = AnswerInput(data=data)
    serializer.is_valid(raise_exception=True)
    selected = serializer.validated_data["selected_option_ids"]
    with transaction.atomic():
        session = owned_session(student=student, session_id=session_id, lock=True)
        now = timezone.now()
        expired = expire_competitive(session, now)
        if not expired:
            answered_at = require_writable(session, at=now)
            answer = session.answers.filter(question_id=question_id).first()
            if answer is None:
                raise NotFound("Issued question not found.")
            if answer.snapshot.get("qtype") == "text":
                raise ConflictError("Use the theory response workflow for text answers.")
            valid = {option["id"] for option in answer.snapshot["options"]}
            if len(selected) != len(set(selected)) or not set(selected) <= valid or (answer.snapshot["qtype"] == "mcq" and len(selected) > 1):
                raise ValidationError({"selected_option_ids": ["Choose distinct options from this issued question only."]})
            answer.selected_option_ids = selected
            answer.answered_at = answered_at
            answer.save(update_fields=["selected_option_ids", "answered_at"])
            log_audit(actor=student, action="past_questions.answer", target_type="PastQuestionsSession", target_id=session.pk, reason="Student saved an answer", after={"question_id": question_id})
    # Raise after the savepoint so the view can return a 409 RESPONSE inside
    # HTTP idempotency's transaction and preserve the audited expiry.
    if expired:
        raise SessionExpired()
    return answer
