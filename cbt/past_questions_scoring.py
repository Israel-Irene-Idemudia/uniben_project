"""One objective calculation for issued practice and competitive snapshots."""
from decimal import Decimal

from common.exceptions import ConflictError
from .models import Answer


def is_correct(answer: Answer) -> bool:
    if answer.snapshot.get("qtype") not in ("mcq", "multi"):
        raise ConflictError("Theory answers require the disabled D-7 marking workflow; no objective score can be finalised.")
    return set(answer.selected_option_ids) == set(answer.snapshot["correct_option_ids"])


def objective_summary(answers: list[Answer]) -> dict:
    return {
        "correct_count": sum(is_correct(answer) for answer in answers),
        "answered_count": sum(bool(answer.selected_option_ids) for answer in answers),
        "total_questions": len(answers),
        "score": str(sum((Decimal(answer.snapshot["marks"]) for answer in answers if is_correct(answer)), Decimal("0"))),
        "max_score": str(sum((Decimal(answer.snapshot["marks"]) for answer in answers), Decimal("0"))),
    }
