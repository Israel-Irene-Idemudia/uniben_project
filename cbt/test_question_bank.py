"""Synthetic objective CSVs only; imports never publish content or set policy values."""
import csv
import io
import json
from unittest import mock

from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from cbt.models import ExamQuestion, Option, Question
from cbt.question_bank import BankImportError, import_questions_csv
from cbt.serializers import QuestionSerializer
from common.models import AuditLog, IdempotencyKey
from xp.tests.helpers import make_admin, make_student


def synthetic_csv(**changes):
    row = {"text": "Synthetic question?", "qtype": "mcq", "marks": "2.00", "options": json.dumps(["Synthetic A", "Synthetic B"]), "correct_indices": "[1]", "topic": "Synthetic topic", "difficulty": "Synthetic difficulty", "source_reference": "Synthetic fixture", "explanation": "Synthetic review explanation"}
    row.update(changes)
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=list(row))
    writer.writeheader()
    writer.writerow(row)
    return output.getvalue().encode()


class QuestionBankTests(TestCase):
    def setUp(self):
        self.admin = make_admin("bank-admin")
        self.user = make_student("bank-student")
        self.payload = synthetic_csv()

    def run_import(self, payload=None, key="synthetic-import", actor=None, reason="Synthetic import fixture"):
        return import_questions_csv(payload if payload is not None else self.payload, actor=actor or self.admin, reason=reason, key=key)

    def test_import_is_unlinked_unreviewed_and_replays_without_duplicates(self):
        first = self.run_import()
        second = self.run_import()
        self.assertEqual(first.question_ids, second.question_ids)
        self.assertTrue(second.replayed)
        self.assertEqual(Question.objects.count(), 1)
        self.assertEqual(Option.objects.count(), 2)
        self.assertEqual(ExamQuestion.objects.count(), 0)
        question = Question.objects.get()
        self.assertEqual(question.rights_status, "unreviewed")
        self.assertEqual(question.topic, "Synthetic topic")
        self.assertEqual(question.created_by_id, self.admin.pk)
        self.assertEqual(list(question.options.order_by("order").values_list("is_correct", flat=True)), [False, True])
        self.assertEqual(AuditLog.objects.filter(action="question_bank.import").count(), 1)
        self.assertEqual(IdempotencyKey.objects.filter(endpoint="admin:past-questions-bank-import").count(), 1)

    def test_same_key_with_different_content_is_a_conflict(self):
        self.run_import()
        with self.assertRaises(BankImportError):
            self.run_import(synthetic_csv(text="Different synthetic question"))
        self.assertEqual(Question.objects.count(), 1)

    def test_new_key_does_not_silently_merge_or_overwrite_existing_questions(self):
        original = self.run_import().question_ids[0]
        another = self.run_import(key="second-explicit-batch").question_ids[0]
        self.assertNotEqual(original, another)
        self.assertEqual(Question.objects.count(), 2)

    def test_invalid_rows_marks_and_theory_are_rejected_before_any_write(self):
        cases = [synthetic_csv(text="   "), synthetic_csv(marks="NaN"), synthetic_csv(marks="0"), synthetic_csv(marks="-1"), synthetic_csv(marks="1.001"), synthetic_csv(qtype="text"), synthetic_csv(options='["only"]'), synthetic_csv(correct_indices="[5]"), synthetic_csv(correct_indices="[true]"), synthetic_csv(correct_indices="[0,1]"), synthetic_csv(rights_status="cleared")]
        for number, payload in enumerate(cases):
            with self.assertRaises(BankImportError):
                self.run_import(payload, key=f"invalid-{number}")
        self.assertFalse(Question.objects.exists())
        self.assertFalse(AuditLog.objects.filter(action="question_bank.import").exists())

    def test_partial_database_failure_rolls_back_questions_options_and_key(self):
        with mock.patch("cbt.question_bank.Option.objects.bulk_create", side_effect=RuntimeError("synthetic failure")):
            with self.assertRaises(RuntimeError):
                self.run_import()
        self.assertFalse(Question.objects.exists())
        self.assertFalse(IdempotencyKey.objects.filter(endpoint="admin:past-questions-bank-import").exists())
        self.assertFalse(AuditLog.objects.filter(action="question_bank.import").exists())

    def test_actor_permissions_reason_and_key_are_required(self):
        for kwargs in [{"actor": self.user}, {"reason": ""}, {"key": "invalid key"}]:
            with self.assertRaises(BankImportError):
                self.run_import(**kwargs)
        self.user.is_staff = True
        self.user.save()
        self.user.user_permissions.add(Permission.objects.get(content_type__app_label="cbt", codename="add_question"))
        with self.assertRaises(BankImportError):
            self.run_import(actor=self.user)
        self.assertFalse(Question.objects.exists())

    def test_utf8_bom_is_supported_and_empty_or_bad_csv_is_rejected(self):
        self.run_import(b"\xef\xbb\xbf" + self.payload)
        for payload in [b"", b"not,a,question\n1,2,3\n", b"\xff\xfe"]:
            with self.assertRaises(BankImportError):
                self.run_import(payload, key="bad-encoding")
        self.assertEqual(Question.objects.count(), 1)

    def test_pre_submission_serializer_never_includes_metadata_hints_or_answer_keys(self):
        question = Question.objects.get(pk=self.run_import().question_ids[0])
        data = QuestionSerializer(question).data
        self.assertNotIn("explanation", data)
        self.assertNotIn("marking_guide", data)
        self.assertNotIn("correct_indices", data)
        self.assertEqual(set(data["answers"][0]), {"id", "text"})

    def test_staff_admin_import_validates_without_saving_an_upload(self):
        self.client.force_login(self.admin)
        response = self.client.post("/admin/tps/cbt/question/import/", {"csv_file": SimpleUploadedFile("synthetic.csv", self.payload, content_type="text/csv"), "reason": "Synthetic admin fixture", "import_key": "admin-import"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Question.objects.count(), 1)
        self.assertFalse(Question.objects.exclude(attachment="").exists())

    def test_invalid_admin_import_is_reported_without_partial_data(self):
        self.client.force_login(self.admin)
        response = self.client.post("/admin/tps/cbt/question/import/", {"csv_file": SimpleUploadedFile("synthetic.csv", synthetic_csv(marks="NaN"), content_type="text/csv"), "reason": "Synthetic invalid fixture", "import_key": "bad-admin"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "invalid objective question")
        self.assertFalse(Question.objects.exists())

    def test_per_question_edit_is_audited_and_needs_a_reason(self):
        question = Question.objects.get(pk=self.run_import().question_ids[0])
        self.client.force_login(self.admin)
        url = f"/admin/tps/cbt/question/{question.pk}/change/"
        data = {"text": "Synthetic edited question", "qtype": "mcq", "marks": "2.00", "rights_status": "cleared", "topic": "Edited", "difficulty": "Synthetic", "source_reference": "Synthetic", "explanation": "Review only", "marking_guide": "", "reason": "Reviewed synthetic content", "options-TOTAL_FORMS": "2", "options-INITIAL_FORMS": "2", "options-MIN_NUM_FORMS": "0", "options-MAX_NUM_FORMS": "1000"}
        for i, option in enumerate(question.options.order_by("order")):
            data.update({f"options-{i}-id": option.pk, f"options-{i}-question": question.pk, f"options-{i}-text": option.text, f"options-{i}-order": i})
            if option.is_correct:
                data[f"options-{i}-is_correct"] = "on"
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302, response.context and response.context["adminform"].form.errors)
        question.refresh_from_db()
        self.assertEqual(question.topic, "Edited")
        self.assertEqual(question.rights_status, "cleared")
        self.assertTrue(AuditLog.objects.filter(action="question_bank.update", target_id=str(question.pk)).exists())
        data["reason"] = ""
        self.assertEqual(self.client.post(url, data).status_code, 200)
