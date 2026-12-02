"""Locked official submissions. Competitive reward eligibility is unapproved."""
from django.db import transaction
from django.utils import timezone

from common.exceptions import ConflictError
from common.services import log_audit
from .models import PastQuestionsSession
from .past_questions_serializers import EmptyInput
from .past_questions_services import expire_competitive, owned_session, require_writable
from .past_questions_scoring import objective_summary


def _submit_timed_competitive(*, student, session_id, data: dict) -> PastQuestionsSession:
    serializer = EmptyInput(data=data)
    serializer.is_valid(raise_exception=True)
    with transaction.atomic():
        session = owned_session(student=student, session_id=session_id, lock=True)
        if session.mode != "competitive":
            raise ConflictError("This operation requires a competitive session.")
        if session.status == "submitted":
            return session
        now = timezone.now()
        if expire_competitive(session, now):
            return session
        accepted_at = require_writable(session, at=now)
        answers = list(session.answers.all())
        # Issued responses must be valid saved records, not client-submitted
        # scores or answers appended to finalisation after the clock stopped.
        if len(answers) != session.config["question_count"]:
            raise ConflictError("The issued question set is incomplete.")
        for answer in answers:
            selected = answer.selected_option_ids
            valid = {option["id"] for option in answer.snapshot["options"]}
            if not isinstance(selected, list) or any(type(value) is not int for value in selected) or len(selected) != len(set(selected)) or not set(selected) <= valid or (answer.snapshot["qtype"] == "mcq" and len(selected) > 1):
                raise ConflictError("An issued response is invalid.")
            if selected and (answer.answered_at is None or not session.started_at <= answer.answered_at <= accepted_at or answer.answered_at >= session.deadline):
                raise ConflictError("A response falls outside the server answer window.")
        session.result = {
            **objective_summary(answers), "is_official": True,
            "xp": {"status": "eligibility_pending", "entry_id": None, "amount": 0},
        }
        session.status = "submitted"
        session.submitted_at = accepted_at
        session.save(update_fields=["status", "submitted_at", "result"])
        log_audit(actor=student, action="past_questions.competitive_submit", target_type="PastQuestionsSession", target_id=session.pk, reason="Server accepted a timed competitive submission", after={"status": session.status, "score": session.result["score"], "max_score": session.result["max_score"]})
        return session


def submit_competitive(*, student, session_id, data: dict):
    from .models import TournamentEntry
    entry = TournamentEntry.objects.filter(session_id=session_id, user=student).first()
    if entry:
        from .tournaments import submit_entry
        return submit_entry(student=student, tournament_id=entry.tournament_id, data=data)
    return _submit_timed_competitive(student=student, session_id=session_id, data=data)
