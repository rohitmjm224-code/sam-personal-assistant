"""
Tests for written web answers, screen mode and model settings.
No real APIs are used.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import json
import unittest

import test_verification
from brain.ai_engine import AIEngine
from test_verification import FakeGroq, page

QUOTES_REPLY = '{"ids": [1]}'


def written(*items):
    """A fake model reply: each item is (text, cites)."""
    return json.dumps({"answer": [
        {"text": text, "cites": cites} for text, cites in items
    ]})


class WrittenAnswerTests(unittest.TestCase):

    def setUp(self):
        test_verification.EvidenceTests.setUp(self)
        self.engine.written_answers = True

    def ask(self, results, *replies, question="When is the launch?"):
        self.engine.client = FakeGroq(None, replies)
        return self.engine.generate_response(question, web_results=results)

    @property
    def calls(self):
        return len(self.engine.client.calls)

    # --- the good path ---

    def test_answer_cites_evidence_and_shows_it_underneath(self):
        results = [page("The launch is in May. The venue is in Paris.",
                        "https://example.com/a", "Launch News")]
        answer = self.ask(results, written(("The launch is planned for May.", [1])))
        self.assertIn("Sam's answer (written by AI", answer)
        self.assertIn("The launch is planned for May. [1]", answer)
        self.assertIn("[1] \u201cThe launch is in May.\u201d", answer)
        self.assertIn("From: Launch News", answer)
        self.assertIn("https://example.com/a", answer)
        self.assertNotIn("Paris", answer)
        self.assertEqual(self.calls, 1)

    def test_spoken_and_history_versions_have_no_evidence_block(self):
        results = [page("The launch is in May.")]
        answer = self.ask(results, written(("The launch is in May.", [1])))
        self.assertIn("The launch is in May.", answer.spoken)
        self.assertIn("I haven't verified this", answer.spoken)
        self.assertNotIn("[1]", answer.spoken)
        self.assertEqual(self.engine.conversation_history[-1]["content"],
                         "The launch is in May.")

    def test_evidence_is_numbered_in_order_of_first_use(self):
        results = [page("The launch is in May. The venue is in Paris.")]
        answer = self.ask(results, written(
            ("The venue is in Paris.", [2]), ("The launch is in May.", [1])))
        self.assertIn("The venue is in Paris. [1] The launch is in May. [2]", answer)
        self.assertIn("[1] \u201cThe venue is in Paris.\u201d", answer)
        self.assertIn("[2] \u201cThe launch is in May.\u201d", answer)

    def test_pages_that_disagree_keep_their_own_evidence(self):
        results = [
            page("The launch is in May.", "https://example.com/a", "A"),
            page("The launch is in June.", "https://example.org/b", "B"),
        ]
        answer = self.ask(results, written(
            ("One page says May.", [1]), ("Another page says June.", [2])))
        self.assertIn("From: A", answer)
        self.assertIn("From: B", answer)
        self.assertIn("One page says May. [1] Another page says June. [2]", answer)

    def test_model_written_markers_are_replaced_by_pythons(self):
        results = [page("The launch is in May.")]
        answer = self.ask(results, written(("The launch is in May. [7]", [1])))
        self.assertIn("The launch is in May. [1]", answer)
        self.assertNotIn("[7]", answer)

    def test_at_most_five_items_are_used(self):
        results = [page("The launch is in May.")]
        items = [("The launch is in May.", [1])] * 7
        answer = self.ask(results, written(*items))
        self.assertEqual(answer.count("The launch is in May. [1]"), 5)

    # --- citations are checked ---

    def test_bad_citations_fall_back_to_quotes(self):
        results = [page("The launch is in May.")]
        for bad in ([], [99], ["1"], [True], [1, 99]):
            answer = self.ask(results, written(("The launch is in May.", bad)),
                              QUOTES_REPLY)
            self.assertIn("Here is what the retrieved pages say.", answer)
            self.assertEqual(self.calls, 2)

    def test_items_with_wrong_shape_are_dropped(self):
        results = [page("The launch is in May.")]
        reply = json.dumps({"answer": [
            "just a string", {"text": 5, "cites": [1]},
            {"text": "No cites key."}, {"text": "", "cites": [1]},
            {"text": "x" * 501, "cites": [1]},
        ]})
        answer = self.ask(results, reply, QUOTES_REPLY)
        self.assertIn("Here is what the retrieved pages say.", answer)

    def test_one_bad_item_is_dropped_and_the_good_one_kept(self):
        results = [page("The launch is in May.")]
        answer = self.ask(results, written(
            ("Invented claim.", [42]), ("The launch is in May.", [1])))
        self.assertIn("The launch is in May. [1]", answer)
        self.assertNotIn("Invented", answer)
        self.assertEqual(self.calls, 1)

    # --- numbers and names are checked ---

    def test_invented_numbers_are_rejected(self):
        results = [page("The launch is in May.")]
        answer = self.ask(results, written(("The launch is in June 2027.", [1])),
                          QUOTES_REPLY)
        self.assertIn("Here is what the retrieved pages say.", answer)

    def test_numbers_from_the_sources_or_the_question_are_accepted(self):
        results = [page("It will cost 1,200 dollars on 09 Dec.")]
        answer = self.ask(results, written(
            ("It costs 1200 dollars on December 9.", [1])))
        self.assertIn("1200 dollars", answer)
        answer = self.ask([page("The launch is in May.")],
                          written(("In 2026 the launch is in May.", [1])),
                          question="What happens in 2026?")
        self.assertIn("In 2026 the launch is in May.", answer)

    def test_invented_names_are_rejected(self):
        results = [page("The launch is in May.", title="News")]
        answer = self.ask(results, written(("Acme Corp says the launch is in May.", [1])),
                          QUOTES_REPLY)
        self.assertIn("Here is what the retrieved pages say.", answer)

    def test_names_from_titles_questions_and_sources_are_accepted(self):
        results = [page("The launch is in May.", title="Acme Corp launch news")]
        self.assertIn("Acme says", self.ask(
            results, written(("Acme says the launch is in May.", [1]))))
        self.assertIn("Beta said", self.ask(
            [page("The launch is in May.")],
            written(("Beta said the launch is in May.", [1])),
            question="What did Beta announce?"))
        self.assertIn("Paris", self.ask(
            [page("The venue is in Paris.")],
            written(("The venue is in Paris.", [1]))))

    # --- when it cannot or should not write ---

    def test_empty_answer_means_no_guessing_and_no_second_call(self):
        answer = self.ask([page("The weather was mild.")], written())
        self.assertIn("won't guess", answer)
        self.assertEqual(self.calls, 1)

    def test_unusable_reply_falls_back_to_quotes(self):
        for bad in ("not json", "", "[1]", '{"other": 1}', '{"answer": "x"}'):
            answer = self.ask([page("The launch is in May.")], bad, QUOTES_REPLY)
            self.assertIn("Here is what the retrieved pages say.", answer)

    def test_model_failure_is_reported_safely(self):
        self.engine.client = FakeGroq(RuntimeError("500"))
        answer = self.engine.generate_response(
            "When?", web_results=[page("The launch is in May.")])
        self.assertIn("evidence check failed", answer)

    def test_failed_pages_and_no_results_never_reach_the_model(self):
        self.assertIn("no usable results", self.ask([], written()))
        self.assertEqual(self.calls, 0)
        self.assertIn("can't verify", self.ask([page("", status="failed")], written()))
        self.assertEqual(self.calls, 0)

    def test_quotes_style_can_be_chosen_in_settings(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"SAM_WEB_ANSWER_STYLE": "quotes"}):
            self.assertFalse(AIEngine().written_answers)
        with mock.patch.dict(os.environ, {"SAM_WEB_ANSWER_STYLE": "written"}):
            self.assertTrue(AIEngine().written_answers)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("SAM_WEB_ANSWER_STYLE", None)
            self.assertTrue(AIEngine().written_answers)

    def test_quotes_style_makes_a_single_call(self):
        self.engine.written_answers = False
        answer = self.ask([page("The launch is in May.")], QUOTES_REPLY)
        self.assertIn("Here is what the retrieved pages say.", answer)
        self.assertEqual(self.calls, 1)


class ScreenModeAndModelTests(unittest.TestCase):

    def setUp(self):
        test_verification.EvidenceTests.setUp(self)
        self.engine.model = "openai/gpt-oss-20b"

    def request(self, **options):
        self.engine.client = FakeGroq("Fine.")
        self.engine.generate_response("Solve this problem", **options)
        return self.engine.client.calls[0]

    def test_voice_answers_stay_short_and_fast(self):
        call = self.request()
        self.assertEqual(call["max_tokens"], 1500)
        self.assertEqual(call["reasoning_effort"], "low")
        self.assertIn("spoken aloud", call["messages"][0]["content"])

    def test_screen_answers_get_room_and_more_thinking(self):
        call = self.request(screen=True)
        self.assertEqual(call["max_tokens"], 4000)
        self.assertEqual(call["reasoning_effort"], "medium")
        system = call["messages"][0]["content"]
        self.assertNotIn("spoken aloud", system)
        self.assertIn("fenced code blocks", system)

    def test_other_models_do_not_get_the_gpt_oss_only_setting(self):
        self.engine.model = "llama-3.3-70b-versatile"
        self.assertNotIn("reasoning_effort", self.request())
        self.engine.model = "openai/gpt-oss-120b"
        self.assertIn("reasoning_effort", self.request())


if __name__ == "__main__":
    unittest.main()
