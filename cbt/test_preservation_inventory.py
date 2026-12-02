import io
import json
from unittest import mock

from django.core.management import call_command
from django.db import connection
from django.test.utils import CaptureQueriesContext

from api.models import Course as OtherCourse, Question as OtherQuestion
from .models import ExamQuestion, ExamSession
from .preservation_inventory import preservation_inventory
from .test_performance import LearningFixture


class PreservationInventoryTests(LearningFixture):
    def setUp(self):
        super().setUp()
        self.other_course = OtherCourse.objects.create(code=self.course.code, title="Separate synthetic bank")
        self.other_question = OtherQuestion.objects.create(course=self.other_course, text="Synthetic private question", options=["A", "B"], answer="DO_NOT_EXPORT_SYNTHETIC_ANSWER")
        self.legacy = ExamSession.objects.create(exam=self.exam, student=self.student, token="DO_NOT_EXPORT_SYNTHETIC_TOKEN", answers_json={"synthetic": "DO_NOT_EXPORT_SYNTHETIC_RESPONSE"})

    def test_banks_and_legacy_history_have_separate_stable_counts_and_digests(self):
        first = preservation_inventory()
        self.assertEqual(preservation_inventory(), first)
        entities = first["entities"]
        self.assertEqual(entities["api.Question"]["count"], 1)
        self.assertEqual(entities["cbt.Question"]["count"], 8)
        self.assertEqual(entities["cbt.ExamSession"]["count"], 1)
        self.assertNotEqual(entities["api.Question"]["sha256"], entities["cbt.Question"]["sha256"])
        self.other_question.answer = "Changed synthetic answer"
        self.other_question.save()
        self.assertNotEqual(preservation_inventory()["entities"]["api.Question"]["sha256"], entities["api.Question"]["sha256"])

    def test_command_is_read_only_and_never_exports_private_source_values(self):
        output = io.StringIO()
        with CaptureQueriesContext(connection) as captured:
            call_command("past_questions_inventory", stdout=output)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["entities"]["cbt.ExamSession"]["count"], 1)
        for query in captured:
            self.assertNotRegex(query["sql"].lstrip().upper(), r"^(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP)\b")
        self.assertNotIn("DO_NOT_EXPORT", output.getvalue())
        self.assertNotIn(self.student.username, output.getvalue())

    def test_new_attempts_and_duplicate_links_are_counted_without_merging(self):
        before = preservation_inventory()
        ExamQuestion.objects.create(exam=self.exam, question=self.questions[0])
        self.finished()
        after = preservation_inventory()
        self.assertEqual(after["duplicate_exam_question_pairs"], 1)
        self.assertEqual(after["entities"]["cbt.PastQuestionsSession"]["count"], 1)
        self.assertEqual(after["entities"]["cbt.Answer"]["count"], 8)
        for label in ("api.Question", "cbt.Question", "cbt.ExamSession"):
            self.assertEqual(after["entities"][label], before["entities"][label])

    def test_absent_pre_migration_tables_are_reported_as_missing_not_zero(self):
        actual = connection.introspection.table_names()
        with mock.patch.object(connection.introspection, "table_names", return_value=[name for name in actual if name != "cbt_pastquestionssession"]):
            entry = preservation_inventory()["entities"]["cbt.PastQuestionsSession"]
        self.assertFalse(entry["exists"])
        self.assertIsNone(entry["count"])
        self.assertIsNone(entry["sha256"])
