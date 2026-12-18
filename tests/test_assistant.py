"""
Tests for the shared assistant path. No real APIs, microphone or database.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import unittest
from unittest import mock

from brain.assistant import Assistant, extract_memory_command
import test_verification
from test_verification import FakeGroq, page


class AssistantTests(unittest.TestCase):

    # Reuse the fake settings and temporary database from the other tests.
    def setUp(self):
        test_verification.EvidenceTests.setUp(self)
        self.search = mock.Mock()
        self.sam = Assistant(self.engine, self.search)
        self.engine.client = FakeGroq("DIRECT")

    def test_memory_keeps_symbols_and_capitals(self):
        cases = {
            "Remember that my favorite language is C++.":
                "my favorite language is C++",
            "Sam, remember my exam is at 5:30":
                "my exam is at 5:30",
            "Hey Sam, please remember that my email is a.b@example.com.":
                "my email is a.b@example.com",
        }
        for said, saved in cases.items():
            self.assertEqual(extract_memory_command(said), saved)

    def test_questions_are_not_saved_as_memories(self):
        for said in (
            "Remember when we talked about Python?",
            "Remember how we fixed it",
            "Do you remember my name?",
        ):
            self.assertIsNone(extract_memory_command(said))

    def test_remember_recall_and_forget(self):
        self.sam.handle("Remember that I like C++.")
        self.assertIn("I like C++", self.sam.handle("What do you remember?"))
        self.assertIn("delete it", self.sam.handle("Forget that I like C++"))
        self.assertIn("say yes", self.sam.handle("maybe"))
        self.assertIn("deleted", self.sam.handle("Yes."))
        self.assertIn("any saved", self.sam.handle("What do you remember?"))

    def test_recall_does_not_double_the_full_stops(self):
        self.sam.handle("Remember that I like tea.")
        self.engine.memory.save_memory("I own a bike.")
        reply = self.sam.handle("What do you remember?")
        self.assertNotIn("..", reply)
        self.assertTrue(reply.endswith("."))

    def test_keywords_match_whole_words_only(self):
        with mock.patch.object(self.engine, "client", FakeGroq("DIRECT")):
            for said in (
                "How does food delivery work?",
                "What is electric current?",
                "Explain a newsletter",
            ):
                self.assertFalse(self.engine.should_search_web(said), said)

    def test_personal_questions_stay_off_the_web(self):
        self.engine.client = FakeGroq("SEARCH")
        for said in ("Where do I live?", "When is my exam tomorrow?"):
            self.assertFalse(self.engine.should_search_web(said), said)
        self.assertEqual(self.engine.client.calls, [])
        self.assertTrue(self.engine.should_search_web("Latest news today"))

    def test_search_failure_gives_no_model_answer(self):
        self.search.search.side_effect = RuntimeError("offline")
        self.assertIn("search failed", self.sam.handle("Latest news?"))
        self.assertEqual(self.engine.client.calls, [])

    def test_follow_up_is_rewritten_before_searching(self):
        self.engine.conversation_history = [
            {"role": "user", "content": "Who is the president of France?"},
            {"role": "assistant", "content": "Example Person."},
        ]
        self.engine.client = FakeGroq("How old is Example Person")
        self.search.search.return_value = []
        self.sam.handle("How old is he?")
        self.search.search.assert_called_once_with("How old is Example Person")

    def test_bad_rewrite_falls_back_to_the_question(self):
        self.engine.conversation_history = [{"role": "user", "content": "x"}]
        for bad in ("", "two\nlines", "x" * 301, RuntimeError("429")):
            self.engine.client = FakeGroq(bad)
            self.assertEqual(
                self.engine.make_search_query("Is it new?"), "Is it new?"
            )

    def test_web_question_returns_quoted_evidence(self):
        self.search.search.return_value = [page("The launch is in May.")]
        self.engine.client = FakeGroq('{"ids": [1]}')
        answer = self.sam.handle("What is the latest launch news?")
        self.assertIn("The launch is in May.", answer)

    def test_api_chat_uses_the_same_path(self):
        import app.main as api
        with mock.patch.object(api.app.state, "assistant", self.sam,
                               create=True):
            reply = api.chat(api.ChatRequest(message="Remember I like tea"))
        self.assertIn("I like tea", reply.reply)

    def test_short_version_is_spoken_and_full_text_printed(self):
        from voice.text_to_speech import TextToSpeech
        with mock.patch("subprocess.run") as run, \
                mock.patch("builtins.print") as printed:
            TextToSpeech().speak("Long answer\nhttps://x.org", spoken="Short.")
        self.assertEqual(run.call_args.args[0], ["say", "Short."])
        self.assertIn("Long answer", str(printed.call_args_list))

    def test_links_are_not_read_aloud(self):
        from voice.text_to_speech import TextToSpeech
        with mock.patch("subprocess.run") as run:
            TextToSpeech().speak("See this.\nhttps://example.com/a")
        self.assertEqual(run.call_args.args[0], ["say", "See this."])


if __name__ == "__main__":
    unittest.main()
