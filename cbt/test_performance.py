"""Owned learning metrics; fixture timings/marks are not product policy."""
from urllib.parse import urlencode

from accounts.account_state import SUSPENDED, set_account_state
from .models import Answer, PastQuestionsSession, Question
from .test_past_questions_sessions import SessionFixture


class LearningFixture(SessionFixture):
    def finished(self, *, key="learning", correct=True, count=8, answered=None, mode="practice"):
        response = self.start({"question_count": count, "mode": mode, **({"time_limit_seconds": 300} if mode == "competitive" else {})}, key=key)
        self.assertEqual(response.status_code, 201, response.data)
        rows = list(Answer.objects.filter(session_id=response.data["id"]))
        for index, answer in enumerate(rows if answered is None else rows[:answered]):
            ids = answer.snapshot["correct_option_ids"] if correct else [next(o["id"] for o in answer.snapshot["options"] if o["id"] not in answer.snapshot["correct_option_ids"])]
            self.assertEqual(self.answer(response, ids, question=answer.question_id, key=f"save-{index}").status_code, 200)
        submitted = self.client.post(self.detail_url(response)+"/submit", {}, format="json", HTTP_IDEMPOTENCY_KEY="finish")
        self.assertEqual(submitted.status_code, 200, submitted.data)
        return PastQuestionsSession.objects.get(pk=response.data["id"])


class PerformanceTests(LearningFixture):
    endpoint = "/api/v1/past-questions/performance"

    def test_empty_and_unfinished_attempts_do_not_publish_metrics(self):
        self.assertEqual(self.client.get(self.endpoint).data["results"], [])
        self.start()
        self.assertEqual(self.client.get(self.endpoint).data["results"], [])

    def test_per_topic_totals_and_first_latest_show_learning_without_thresholds(self):
        Question.objects.filter(pk__in=[q.pk for q in self.questions[4:]]).update(topic="Second topic")
        self.config.pop("topic")
        first = self.finished(correct=False)
        latest = self.finished(key="later", correct=True)
        results = self.client.get(self.endpoint).data["results"]
        self.assertEqual({row["topic"] for row in results}, {"Synthetic topic", "Second topic"})
        for row in results:
            self.assertEqual(row["question_count"], 8)
            self.assertEqual(row["correct_count"], 4)
            self.assertEqual(row["answered_count"], 8)
            self.assertEqual(row["score"], "8.00")
            self.assertEqual(row["session_count"], 2)
            self.assertEqual(row["first"]["session_id"], str(first.pk))
            self.assertEqual(row["first"]["correct_count"], 0)
            self.assertEqual(row["latest"]["session_id"], str(latest.pk))
            self.assertEqual(row["latest"]["correct_count"], 4)
        self.assert_private(results)

    def test_bank_edits_do_not_relabel_historical_metrics(self):
        self.finished()
        Question.objects.update(topic="Edited topic", marks="99.00")
        row = self.client.get(self.endpoint).data["results"][0]
        self.assertEqual(row["topic"], "Synthetic topic")
        self.assertEqual(row["score"], "16.00")

    def test_cursor_pages_include_blank_and_unicode_topics_without_duplicates(self):
        names = ["", "A", "B", "C", "D", "E", "F", "Ọ̀rọ̀"]
        for question, name in zip(self.questions, names):
            Question.objects.filter(pk=question.pk).update(topic=name)
        self.config.pop("topic")
        self.finished()
        cursor, observed = None, []
        for _ in range(9):
            params = {"page_size": 1, **({"cursor": cursor} if cursor else {})}
            response = self.client.get(self.endpoint+"?"+urlencode(params))
            self.assertEqual(response.status_code, 200, response.data)
            observed += [row["topic"] for row in response.data["results"]]
            cursor = response.data["next_cursor"]
            if cursor is None:
                break
        self.assertCountEqual(observed, names)

    def test_filters_and_ineligible_practice_results_remain_descriptive(self):
        self.finished(answered=1)
        self.finished(mode="competitive", key="official")
        practice = self.client.get(self.endpoint+"?mode=practice").data["results"][0]
        self.assertEqual(practice["answered_count"], 1)
        self.assertEqual(practice["question_count"], 8)
        self.assertEqual(self.client.get(self.endpoint+"?mode=competitive").data["results"][0]["session_count"], 1)
        self.assertEqual(self.client.get(self.endpoint+f"?course_id={self.course.pk}").data["results"][0]["session_count"], 2)
        self.assertEqual(self.client.get(self.endpoint+"?course_id=999999").data["results"], [])
        self.assertEqual(self.client.get(self.endpoint+"?topic=missing").data["results"], [])

    def test_ownership_auth_suspension_and_unknown_query_fields(self):
        self.finished()
        self.client.force_authenticate(self.peer)
        self.assertEqual(self.client.get(self.endpoint).data["results"], [])
        self.assertEqual(self.client.get(self.endpoint+f"?user_id={self.student.pk}").status_code, 400)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(self.endpoint).status_code, 401)
        self.client.force_authenticate(self.student)
        set_account_state(self.student, SUSPENDED, actor=self.admin, reason="Synthetic restriction")
        self.assertEqual(self.client.get(self.endpoint).status_code, 403)

    def test_invalid_filter_cursor_and_page_values_are_v1_errors(self):
        for query in ["mode=unknown", "course_id=-1", "page_size=0", "cursor=invalid"]:
            self.assertEqual(self.client.get(self.endpoint+"?"+query).status_code, 400)
