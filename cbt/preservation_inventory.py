"""Read-only counts/digests for a quiescent restored copy. Never exports rows."""
import hashlib
import json

from django.apps import apps
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connections, transaction
from django.db.models import Count


# Frozen legacy field sets permit before/after comparison across additive
# metadata/session migrations. Identically numbered rows in two banks remain
# distinct entities; tokens, answers and paths are hashed, never printed.
LEGACY_FIELDS = {
    "core.Course": "id code title semester level_id",
    "api.Course": "id code title description",
    "api.Question": "id course_id text options answer",
    "cbt.Exam": "id title course_id instructions start_time end_time duration_minutes shuffle_questions negative_mark is_published created_by_id created_at",
    "cbt.Question": "id text qtype marks attachment created_by_id created_at",
    "cbt.Option": "id question_id text is_correct order",
    "cbt.ExamQuestion": "id exam_id question_id order",
    "cbt.ExamSession": "id exam_id student_id token started_at submitted_at status score answers_json ip_address device_info",
    "cbt.DebaterQuestion": "id statement answer category difficulty is_active created_at updated_at",
    "quests.QuestProgress": "id user_id quest_id state accepted_at completed_at claimed_at session_id attendance_id ledger_entry_id created_at",
}


def _entity(model, fields: list[str], alias: str, tables: set[str]) -> dict:
    if model._meta.db_table not in tables:
        return {"exists": False, "fields": fields, "count": None, "sha256": None}
    connection = connections[alias]
    with connection.cursor() as cursor:
        columns = {column.name for column in connection.introspection.get_table_description(cursor, model._meta.db_table)}
    by_name = {field.attname: field for field in model._meta.concrete_fields}
    missing = [name for name in fields if by_name[name].column not in columns]
    if missing:
        return {"exists": True, "fields": fields, "missing_fields": missing, "count": model.objects.using(alias).count(), "sha256": None}
    digest = hashlib.sha256()
    digest.update(json.dumps(fields).encode())
    count = 0
    for row in model.objects.using(alias).order_by(model._meta.pk.name).values(*fields).iterator(chunk_size=1000):
        digest.update(b"\n")
        digest.update(json.dumps(row, cls=DjangoJSONEncoder, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        count += 1
    return {"exists": True, "fields": fields, "count": count, "sha256": digest.hexdigest()}


def preservation_inventory(*, database: str = "default") -> dict:
    connection = connections[database]
    with transaction.atomic(using=database):
        tables = set(connection.introspection.table_names())
        entities = {label: _entity(apps.get_model(label), fields.split(), database, tables) for label, fields in LEGACY_FIELDS.items()}
        for label in ("cbt.PastQuestionsSession", "cbt.Answer", "cbt.MarkingTask"):
            model = apps.get_model(label)
            entities[label] = _entity(model, [field.attname for field in model._meta.concrete_fields], database, tables)
        progress = apps.get_model("quests.QuestProgress")
        entities["quests.QuestProgressCurrent"] = _entity(progress, [field.attname for field in progress._meta.concrete_fields], database, tables)
        entities["cbt.QuestionMetadata"] = _entity(apps.get_model("cbt.Question"), "id topic difficulty source_reference rights_status explanation marking_guide".split(), database, tables)
        links = apps.get_model("cbt.ExamQuestion")
        duplicate_pairs = None
        if links._meta.db_table in tables:
            duplicate_pairs = links.objects.using(database).values("exam_id", "question_id").annotate(n=Count("id")).filter(n__gt=1).count()
    return {"inventory_version": 1, "entities": entities, "duplicate_exam_question_pairs": duplicate_pairs, "consistency": "Run on a quiescent restored copy; no live cross-table snapshot guarantee."}
