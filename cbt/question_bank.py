"""Append-only objective-bank imports. No source records are merged or published."""
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import re

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from common.models import IdempotencyKey
from common.services import log_audit
from .models import Question, Option


class BankImportError(Exception):
    pass


@dataclass(frozen=True)
class ImportResult:
    question_ids: list
    replayed: bool = False


REQUIRED = {"text", "qtype", "marks", "options", "correct_indices"}
OPTIONAL = {"topic", "difficulty", "source_reference", "explanation"}
ENDPOINT = "admin:past-questions-bank-import"


def import_questions_csv(payload: bytes, *, actor, reason: str, key: str) -> ImportResult:
    if not actor or not actor.is_active or not actor.is_staff or not actor.has_perm("cbt.add_question") or not actor.has_perm("cbt.add_option"):
        raise BankImportError("Question and option authoring permissions are required.")
    if not reason or not reason.strip() or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", key or ""):
        raise BankImportError("An audit reason and valid import idempotency key are required.")
    if len(payload) > 2 * 1024 * 1024:
        raise BankImportError("Split imports into files no larger than 2 MiB.")
    try:
        reader = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not REQUIRED <= set(fields) or set(fields) - REQUIRED - OPTIONAL:
            raise BankImportError("CSV requires text,qtype,marks,options,correct_indices; optional topic,difficulty,source_reference,explanation.")
        parsed = []
        for number, row in enumerate(reader, 2):
            if number > 1001:
                raise BankImportError("Split imports into batches of at most 1000 questions.")
            if None in row or any(row.get(name) is None for name in REQUIRED):
                raise BankImportError(f"Row {number}: malformed CSV fields.")
            try:
                options = json.loads(row["options"])
                correct = json.loads(row["correct_indices"])
                marks = Decimal(row["marks"])
                if not marks.is_finite() or marks <= 0:
                    raise ValueError
                if not row["text"].strip() or row["qtype"] not in ("mcq", "multi"):
                    raise ValueError
                if not isinstance(options, list) or len(options) < 2 or any(not isinstance(text, str) or not text.strip() for text in options):
                    raise ValueError
                if not isinstance(correct, list) or not correct or len(correct) != len(set(correct)) or any(isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(options) for index in correct):
                    raise ValueError
                if row["qtype"] == "mcq" and len(correct) != 1:
                    raise ValueError
                question = Question(text=row["text"], qtype=row["qtype"], marks=marks, created_by=actor, rights_status="unreviewed", **{name: row.get(name, "") or "" for name in OPTIONAL})
                question.full_clean()
                choices = [Option(text=text, is_correct=index in correct, order=index) for index, text in enumerate(options)]
                for choice in choices:
                    choice.full_clean(exclude=["question"])
            except (ValueError, TypeError, InvalidOperation, ValidationError):
                raise BankImportError(f"Row {number}: invalid objective question, marks or correct-option indices.")
            parsed.append((question, choices))
    except (UnicodeError, csv.Error):
        raise BankImportError("Upload a valid UTF-8 CSV file.")
    if not parsed:
        raise BankImportError("The import has no questions.")
    digest = hashlib.sha256(payload).hexdigest()
    with transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=actor.pk)
        previous = IdempotencyKey.objects.filter(user=actor, endpoint=ENDPOINT, key=key).first()
        if previous:
            if previous.request_hash != digest:
                raise BankImportError("This import key was already used for a different file.")
            return ImportResult(previous.response_body["question_ids"], replayed=True)
        ids = []
        for question, choices in parsed:
            question.save()
            for choice in choices:
                choice.question = question
            Option.objects.bulk_create(choices)
            ids.append(question.pk)
        log_audit(actor=actor, action="question_bank.import", target_type="QuestionImport", target_id=key, reason=reason, after={"sha256": digest, "created_count": len(ids)})
        IdempotencyKey.objects.create(user=actor, endpoint=ENDPOINT, key=key, request_hash=digest, response_status=201, response_body={"question_ids": ids})
        return ImportResult(ids)
