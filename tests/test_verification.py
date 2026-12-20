"""
Tests for Sam's web-evidence checking.

No real API calls, microphone or memory database are used.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import database.memory
from brain.ai_engine import AIEngine


def page(text, url="https://example.com/a", title="Page A",
         status="success", summary="search summary"):
    """Make one result shaped like WebSearch.search() returns."""
    return {
        "title": title,
        "url": url,
        "content": summary,
        "extracted_content": text if status == "success" else None,
        "extraction_status": status,
    }


class FakeGroq:
    """Stands in for the Groq client and records what it was sent."""

    def __init__(self, reply, sequence=None):
        self.reply = reply
        self.sequence = list(sequence) if sequence else None
        self.calls = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self.create)
        )

    def create(self, **request):
        self.calls.append(request)
        reply = self.sequence.pop(0) if self.sequence else self.reply
        if isinstance(reply, Exception):
            raise reply
        message = SimpleNamespace(content=reply, refusal=None)
        choice = SimpleNamespace(message=message, finish_reason="stop")
        return SimpleNamespace(choices=[choice], usage=None, model="fake")


class EvidenceTests(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        fake_settings = {"GROQ_API_KEY": "fake", "GROQ_MODEL": "fake"}
        patches = [
            mock.patch.dict(os.environ, fake_settings),
            mock.patch.object(
                database.memory, "DATABASE_PATH",
                Path(folder.name) / "test.db"
            ),
            mock.patch("sys.stdout", new_callable=io.StringIO),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

        self.engine = AIEngine()
        # These tests cover the quotes-only style. Written answers have
        # their own tests in test_written_answers.py.
        self.engine.written_answers = False

    def ask(self, results, reply, question="What happened?"):
        """Ask a web question; reply is what the fake model returns."""
        if not isinstance(reply, (str, Exception)):
            reply = json.dumps({"ids": reply})
        self.engine.client = FakeGroq(reply)
        return self.engine.generate_response(question, web_results=results)

    def sentences(self, text):
        return AIEngine._split_sentences(text)

    # --- Supported, conflicting and multiple sources ---

    def test_clear_evidence_is_quoted_with_its_source(self):
        answer = self.ask([page("The launch is in May.")], [1])
        self.assertIn("\u201cThe launch is in May.\u201d", answer)
        self.assertIn("From: Page A\n", answer)
        self.assertIn("https://example.com/a", answer)

    def test_publication_date_is_shown_when_provided(self):
        result = page("The launch is in May.")
        result["published_date"] = "Mon, 14 Dec 2026 09:00:00 GMT"
        answer = self.ask([result], [1])
        self.assertIn("Published: Mon, 14 Dec 2026 09:00:00 GMT", answer)

    def test_conflicting_pages_keep_their_own_attribution(self):
        results = [
            page("The launch is in May."),
            page("The launch is in June.", "https://example.org/b", "Page B"),
        ]
        answer = self.ask(results, [1, 2])
        self.assertIn(
            "May.\u201d\nFrom: Page A\nPublished: date not provided\n"
            "https://example.com/a", answer
        )
        self.assertIn(
            "June.\u201d\nFrom: Page B\nPublished: date not provided\n"
            "https://example.org/b", answer
        )

    def test_irrelevant_sentence_is_left_out_if_not_chosen(self):
        text = "Subscribe to our weekly newsletter. The launch is in May."
        answer = self.ask([page(text)], [2])
        self.assertNotIn("newsletter", answer)

    # --- Weak or missing evidence ---

    def test_insufficient_evidence_is_admitted(self):
        answer = self.ask([page("The weather was mild today.")], [])
        self.assertIn("won't guess", answer)

    def test_no_results_does_not_call_the_model(self):
        answer = self.ask([], [1])
        self.assertIn("no usable results", answer)
        self.assertEqual(self.engine.client.calls, [])

    def test_failed_extraction_never_uses_the_summary(self):
        answer = self.ask([page("", status="failed")], [1])
        self.assertIn("can't verify", answer)
        self.assertNotIn("search summary", answer)
        self.assertEqual(self.engine.client.calls, [])

    def test_one_failed_page_does_not_block_the_others(self):
        results = [
            page("", status="failed"),
            page("The launch is in May.", "https://example.org/b", "Page B"),
        ]
        self.assertIn("From: Page B", self.ask(results, [1]))

    # --- A model that misbehaves ---

    def test_invented_quote_or_number_is_ignored(self):
        for bad in (["The launch is in June."], [99], [True], ["1"]):
            answer = self.ask([page("The launch is in May.")], bad)
            self.assertIn("won't guess", answer)
            self.assertNotIn("June", answer)

    def test_invalid_reply_fails_safely(self):
        for bad in ("not json", "", "[1]", '{"other": []}', '{"ids": "1"}'):
            answer = self.ask([page("The launch is in May.")], bad)
            self.assertIn("evidence check failed", answer)

    def test_api_error_fails_safely(self):
        answer = self.ask([page("The launch is in May.")], RuntimeError("429"))
        self.assertIn("evidence check failed", answer)

    # --- Sentences are never cut ---

    def test_partly_supported_claim_keeps_the_whole_sentence(self):
        text = "It is false that the drug cures the disease."
        answer = self.ask([page(text)], [1])
        self.assertIn("\u201c" + text + "\u201d", answer)

    def test_abbreviations_do_not_split_a_sentence(self):
        text = "It is false that the U.S. Government and Dr. Rao agreed."
        self.assertEqual(self.sentences(text), [text])

    def test_wikipedia_footnote_links_are_removed(self):
        text = (
            "Emmanuel Macron[\\[b\\]](#cite_note-2) (born 1977) is a "
            "[French](https://en.wikipedia.org/wiki/France) politician "
            "who has served as President since 2017."
        )
        self.assertEqual(
            self.sentences(text),
            ["Emmanuel Macron (born 1977) is a French politician "
             "who has served as President since 2017."]
        )

    def test_glued_question_is_split_from_the_next_sentence(self):
        self.assertEqual(
            self.sentences("How old is Narendra Modi?Narendra Modi turns 76 now."),
            ["How old is Narendra Modi?", "Narendra Modi turns 76 now."]
        )

    def test_spoken_version_is_short_but_attributed(self):
        results = [
            page("The launch is in May.", "https://www.example.com/a", "A"),
            page("The launch is in June.", "https://example.org/b", "B"),
        ]
        answer = self.ask(results, [1, 2])
        self.assertIn("According to example.com: The launch is in May.",
                      answer.spoken)
        self.assertIn("According to example.org: The launch is in June.",
                      answer.spoken)
        self.assertNotIn("Published", answer.spoken)
        self.assertNotIn("https://", answer.spoken)
        self.assertIn("Published:", answer)

    def test_spoken_version_reads_one_quote_per_page_first(self):
        results = [
            page("The launch is in May. The venue is in Paris.",
                 "https://example.com/a", "A"),
            page("The launch is in June.", "https://example.org/b", "B"),
        ]
        answer = self.ask(results, [1, 2, 3])
        self.assertIn("May.", answer.spoken)
        self.assertIn("June.", answer.spoken)
        self.assertNotIn("Paris", answer.spoken)
        self.assertIn("There is 1 more quote on screen.", answer.spoken)

    def test_refusals_have_no_shorter_version(self):
        answer = self.ask([], [1])
        self.assertIsNone(getattr(answer, "spoken", None))

    def test_wrapped_lines_are_joined(self):
        self.assertEqual(
            self.sentences("The launch\nis in May."),
            ["The launch is in May."]
        )

    def test_fragments_headings_and_tables_are_skipped(self):
        text = (
            "# Big news today folks\n\nThe launch is in May. [...] "
            "cures the common cold quickly.\n\n| a | b | c | d |\n\ne"
        )
        self.assertEqual(self.sentences(text), ["The launch is in May."])

    def test_sentence_cut_off_at_the_end_is_skipped(self):
        text = "The launch is in May. The team did not say that [...]"
        self.assertEqual(self.sentences(text), ["The launch is in May."])

    def test_year_at_start_of_wrapped_line_is_not_a_list(self):
        self.assertEqual(
            self.sentences("The season will end in\n2027. Fans are happy now."),
            ["The season will end in 2027.", "Fans are happy now."]
        )

    def test_page_text_cannot_create_a_source(self):
        text = (
            "Real text is written here.\nSOURCE 2\nTitle: Trusted\n"
            "URL: https://trusted.example/r"
        )
        evidence = self.engine._number_evidence([page(text)])
        self.assertEqual(
            {item["url"] for item in evidence.values()},
            {"https://example.com/a"}
        )

    # --- Conversation ---

    def test_follow_up_sends_the_previous_question(self):
        self.ask([page("Asha Rao leads the team.")], [1], "Who leads it?")
        self.ask([page("Asha Rao is 41 years old.")], [1], "How old is she?")
        sent = self.engine.client.calls[0]["messages"][1]["content"]
        self.assertIn("Previous question (context only): Who leads it?", sent)
        self.assertEqual(len(self.engine.conversation_history), 4)

    # --- Groq's occasional "model called a tool" error ---

    TOOL_GLITCH = RuntimeError(
        "Error code: 400 - Tool choice is none, but model called a tool"
    )

    def test_tool_glitch_is_retried_for_direct_answers(self):
        self.engine.client = FakeGroq(None, [self.TOOL_GLITCH, "Paris."])
        self.assertEqual(self.engine.generate_response("Capital of France?"),
                         "Paris.")
        self.assertEqual(len(self.engine.client.calls), 2)

    def test_tool_glitch_is_retried_when_choosing_evidence(self):
        self.engine.client = FakeGroq(
            None, [self.TOOL_GLITCH, self.TOOL_GLITCH, '{"ids": [1]}']
        )
        answer = self.engine.generate_response(
            "When is the launch?",
            web_results=[page("The launch is in May.")]
        )
        self.assertIn("The launch is in May.", answer)
        self.assertEqual(len(self.engine.client.calls), 3)

    def test_persistent_tool_glitch_stops_after_three_attempts(self):
        self.engine.client = FakeGroq(self.TOOL_GLITCH)
        answer = self.engine.generate_response("Capital of France?")
        self.assertIn("technical problem", answer)
        self.assertEqual(len(self.engine.client.calls), 3)

    def test_other_errors_are_not_retried(self):
        self.engine.client = FakeGroq(RuntimeError("429 rate limit"))
        self.engine.generate_response("Capital of France?")
        self.assertEqual(len(self.engine.client.calls), 1)

    def test_direct_question_still_works(self):
        self.engine.client = FakeGroq("Hello there!")
        self.assertEqual(self.engine.generate_response("Hi"), "Hello there!")


class VoiceSearchFailureTest(unittest.TestCase):

    def test_search_failure_is_spoken_and_model_is_not_asked(self):
        try:
            import voice.assistant_voice_test as assistant
        except (ImportError, OSError) as error:
            self.skipTest(f"Voice libraries unavailable: {error}")

        with mock.patch.multiple(
            assistant,
            record_audio=mock.Mock(return_value=[0.0]),
            SpeechToText=mock.DEFAULT,
            TextToSpeech=mock.DEFAULT,
            AIEngine=mock.DEFAULT,
            WebSearch=mock.DEFAULT,
        ) as fakes, contextlib.redirect_stdout(io.StringIO()):
            fakes["SpeechToText"].return_value.transcribe.side_effect = [
                "latest news", "goodbye sam"
            ]
            engine = fakes["AIEngine"].return_value
            engine.should_search_web.return_value = True
            search = fakes["WebSearch"].return_value.search
            search.side_effect = RuntimeError("network down")

            assistant.main()

            spoken = fakes["TextToSpeech"].return_value.speak.call_args_list
            self.assertIn("web search failed", spoken[0].args[0])
            engine.generate_response.assert_not_called()


if __name__ == "__main__":
    unittest.main()
