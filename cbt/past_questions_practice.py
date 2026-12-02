"""Practice feedback, frozen results and owner-approved completion XP."""
from django.db import transaction
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from common.exceptions import ConflictError
from common.services import log_audit
from xp.services import UnknownXPAction, award_xp
from .models import Answer, PastQuestionsSession
from .past_questions_serializers import EmptyInput, session_payload
from .past_questions_services import owned_session, require_active, require_writable
from .past_questions_scoring import is_correct, objective_summary


def _practice(session: PastQuestionsSession) -> None:
    if session.mode != "practice":
        raise ConflictError("This operation is only available for practice sessions.")


def feedback(answer: Answer) -> dict:
    return {
        "question_id": answer.question_id,
        "selected_option_ids": answer.selected_option_ids,
        "correct_option_ids": answer.snapshot["correct_option_ids"],
        "is_correct": is_correct(answer),
        "explanation": answer.snapshot["explanation"],
    }


def check_answer(*, student, session_id, question_id: int, data: dict) -> dict:
    serializer = EmptyInput(data=data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        session = owned_session(student=student, session_id=session_id, lock=True)
        _practice(session)
        require_writable(session)
        answer = session.answers.filter(question_id=question_id).first()
        if answer is None:
            raise NotFound("Issued question not found.")
        if not answer.selected_option_ids:
            raise ValidationError({"selected_option_ids": ["Save an answer before requesting feedback."]})
        log_audit(actor=student, action="past_questions.feedback", target_type="PastQuestionsSession", target_id=session.pk, reason="Student submitted a practice answer for feedback", after={"question_id": question_id})
        return feedback(answer)


def valid_practice_answer(answer: Answer, session: PastQuestionsSession) -> bool:
    if answer.snapshot.get("qtype") == "text":
        return False  # Theory proofs require their human-verification adapter.
    selected = answer.selected_option_ids
    option_ids = {option["id"] for option in answer.snapshot["options"]}
    return (
        isinstance(selected, list) and bool(selected)
        and all(type(value) is int for value in selected)
        and len(selected) == len(set(selected)) and set(selected) <= option_ids
        and (answer.snapshot["qtype"] != "mcq" or len(selected) == 1)
        and answer.answered_at is not None and answer.answered_at >= session.started_at
        and (session.deadline is None or answer.answered_at < session.deadline)
    )


def submit_practice(*, student, session_id, data: dict) -> PastQuestionsSession:
    serializer = EmptyInput(data=data)
    serializer.is_valid(raise_exception=True)
    require_active(student)
    with transaction.atomic():
        # Quest proofs and ledger writes lock user before session. Match that
        # order so finalisation cannot deadlock with a concurrent quest claim.
        student = get_user_model().objects.select_for_update().get(pk=student.pk)
        session = owned_session(student=student, session_id=session_id, lock=True)
        _practice(session)
        if session.status == "submitted":
            return session
        if session.status != "in_progress":
            raise ConflictError("This session cannot be submitted.")
        answers = list(session.answers.all())
        # A stored answer must still belong to its issued snapshot. Do not
        # reward malformed records or rely on client-supplied completion flags.
        eligible = bool(answers) and len(answers) == session.config["question_count"] and all(valid_practice_answer(answer, session) for answer in answers)
        xp = {"status": "ineligible", "entry_id": None, "amount": 0}
        if eligible:
            try:
                award = award_xp(student, action_code="past_questions_practice", source_feature="past_questions", source_record_id=session.pk, idempotency_key=f"past_questions:practice:{session.pk}")
                xp = {"status": "capped" if award.capped else "awarded", "entry_id": award.entry.pk, "amount": award.entry.amount}
            except UnknownXPAction:
                # Disabled/missing rewards never prevent learning review.
                xp["status"] = "rule_unavailable"
        session.result = {
            **objective_summary(answers),
            "xp": xp,
        }
        session.status = "submitted"
        session.submitted_at = timezone.now()
        session.save(update_fields=["status", "submitted_at", "result"])
        from rewards.practice_coins import award_objective_completion
        coins = award_objective_completion(user=student, session_id=session.pk)
        if coins is not None:
            session.result["coins"] = {"status": "capped" if coins.amount == 0 else "awarded",
                                       "amount": coins.amount, "entry_id": coins.pk}
            session.save(update_fields=["result"])
        log_audit(actor=student, action="past_questions.submit", target_type="PastQuestionsSession", target_id=session.pk, reason="Student finalised practice responses", after={"status": session.status, "correct_count": session.result["correct_count"], "total_questions": len(answers)})
        return session


def review_practice(*, student, session_id) -> dict:
    session = owned_session(student=student, session_id=session_id)
    _practice(session)
    if session.status != "submitted":
        raise ConflictError("Submit this practice session before requesting a full review.")
    # One frozen set supplies both the taking payload and feedback.
    session = PastQuestionsSession.objects.prefetch_related("answers").get(pk=session.pk)
    data = session_payload(session)
    by_question = {answer.question_id: answer for answer in session.answers.all()}
    for question in data["questions"]:
        question["feedback"] = feedback(by_question[question["id"]])
    return data
