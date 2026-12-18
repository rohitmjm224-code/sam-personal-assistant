"""
Tests for the wake phrase, the microphone loop and the wake-mode app.
No real microphone, speech model or API is used.

Run from the project folder:
    python -m unittest discover -s tests -v
"""

import contextlib
import io
import unittest
from unittest import mock

import numpy as np

from voice import microphone
from voice.wake_word import find_wake_phrase


class WakePhraseTests(unittest.TestCase):

    def test_wake_phrase_with_a_command(self):
        for said, command in (
            ("Hey Sam, what is the latest news?", "what is the latest news?"),
            ("hey sam what time is it", "what time is it"),
            ("Hey, Sam. Remember that I like C++.", "Remember that I like C++."),
            ("  HEY SAM!  Goodbye", "Goodbye"),
            ("Hay Sam, hello", "hello"),
        ):
            self.assertEqual(find_wake_phrase(said), (True, command), said)

    def test_wake_phrase_alone(self):
        for said in ("Hey Sam", "Hey Sam.", "hey, sam!"):
            self.assertEqual(find_wake_phrase(said), (True, ""), said)

    def test_other_speech_is_not_a_wake_phrase(self):
        for said in (
            "Hey Samuel, come here", "Hey Sam's car is red",
            "I told him hey Sam", "Sam, what time is it", "Hello there",
            "Hey some friends", "", None,
        ):
            self.assertEqual(find_wake_phrase(said)[0], False, said)


class FakeStream:
    """Plays back chunks of audio: 'q' is quiet, 'l' is loud."""

    def __init__(self, pattern):
        self.pattern = iter(pattern)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size):
        level = 0.0 if next(self.pattern, "q") == "q" else 0.5
        return np.full((size, 1), level, dtype=np.float32), False


class MicrophoneTests(unittest.TestCase):

    def record(self, pattern, **options):
        with mock.patch.object(
            microphone.sd, "InputStream",
            side_effect=lambda **kw: FakeStream(pattern)
        ), contextlib.redirect_stdout(io.StringIO()):
            return microphone.record_audio(**options)

    def test_gives_up_when_nobody_speaks(self):
        audio = self.record("q" * 100, max_wait=2)
        self.assertEqual(len(audio), 0)

    def test_stops_after_silence_once_speech_has_started(self):
        audio = self.record("q" * 5 + "l" * 10 + "q" * 40, max_wait=2)
        self.assertGreater(len(audio), 0)
        self.assertLess(len(audio), 16000 * 4)

    def test_late_speech_still_gets_the_full_length(self):
        # Speech starts after 5 seconds and never stops. It is cut at
        # max_duration seconds of speech, not at max_duration overall.
        audio = self.record("q" * 50 + "l" * 500, max_wait=10, max_duration=3)
        self.assertGreater(len(audio), 16000 * 2.8)
        self.assertLess(len(audio), 16000 * 3.5)

    def test_default_settings_still_give_up_after_max_duration(self):
        audio = self.record("q" * 400, max_duration=2)
        self.assertEqual(len(audio), 0)

    def test_quiet_mode_prints_nothing(self):
        with mock.patch.object(
            microphone.sd, "InputStream",
            side_effect=lambda **kw: FakeStream("q" * 30)
        ), contextlib.redirect_stdout(io.StringIO()) as printed:
            microphone.record_audio(max_wait=1, verbose=False)
        self.assertEqual(printed.getvalue(), "")


class WakeModeAppTests(unittest.TestCase):

    def run_app(self, wake_word, heard, debug=False):
        """heard: list of transcripts; None means silence."""
        try:
            import voice.assistant_voice_test as assistant
        except (ImportError, OSError) as error:
            self.skipTest(f"Voice libraries unavailable: {error}")

        audio = [
            np.array([], dtype=np.float32) if text is None
            else np.array([0.1], dtype=np.float32)
            for text in heard
        ]

        with mock.patch.multiple(
            assistant,
            record_audio=mock.Mock(side_effect=audio),
            SpeechToText=mock.DEFAULT,
            TextToSpeech=mock.DEFAULT,
            AIEngine=mock.DEFAULT,
            WebSearch=mock.DEFAULT,
            Assistant=mock.DEFAULT,
        ) as fakes, mock.patch("time.sleep"), \
                contextlib.redirect_stdout(io.StringIO()):
            fakes["SpeechToText"].return_value.transcribe.side_effect = [
                text for text in heard if text is not None
            ]
            sam = fakes["Assistant"].return_value
            sam.handle.side_effect = lambda message: f"ANSWER:{message}"

            assistant.main(wake_word=wake_word, debug=debug)

            self.fakes = fakes

            speak = fakes["TextToSpeech"].return_value.speak
            return sam.handle.call_args_list, speak.call_args_list, \
                assistant.record_audio.call_args_list

    def test_speech_without_the_wake_phrase_is_ignored(self):
        handled, spoken, _ = self.run_app(True, [
            "what a nice day", "my password is hunter2", "Hey Sam goodbye",
        ])
        self.assertEqual(handled, [])
        self.assertEqual(spoken[0].args[0], "Goodbye! It was nice talking to you.")

    def test_command_after_wake_phrase_is_answered(self):
        handled, spoken, _ = self.run_app(True, [
            "Hey Sam, what is two plus two?", "Hey Sam goodbye",
        ])
        self.assertEqual([c.args[0] for c in handled],
                         ["what is two plus two?"])
        self.assertIn("ANSWER:what is two plus two?", spoken[0].args[0])

    def test_wake_phrase_alone_prompts_then_takes_the_command(self):
        handled, spoken, _ = self.run_app(True, [
            "Hey Sam", "what is two plus two?", "goodbye sam",
        ])
        self.assertEqual(spoken[0].args[0], "Yes?")
        self.assertEqual([c.args[0] for c in handled],
                         ["what is two plus two?"])

    def test_follow_up_works_without_wake_phrase_then_standby(self):
        handled, _, _ = self.run_app(True, [
            "Hey Sam, hello", "and one more thing",   # follow-up
            None,                                     # silence: standby
            "now ignored", "Hey Sam goodbye",
        ])
        self.assertEqual([c.args[0] for c in handled],
                         ["hello", "and one more thing"])

    def test_standby_listens_quietly_and_follow_up_has_a_time_limit(self):
        _, _, mic_calls = self.run_app(True, [
            "Hey Sam, hello", None, "Hey Sam goodbye",
        ])
        self.assertEqual(mic_calls[0].kwargs, {"max_wait": 60, "verbose": False})
        self.assertEqual(mic_calls[1].kwargs, {"max_wait": 6})
        self.assertEqual(mic_calls[2].kwargs, {"max_wait": 60, "verbose": False})

    def test_debug_mode_shows_what_standby_heard(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            # run_app redirects output itself, so capture through print.
            with mock.patch("builtins.print", wraps=lambda *a, **k: printed.write(" ".join(map(str, a)) + "\n")):
                _, _, mic_calls = self.run_app(True, [
                    "Hey Sem what time is it", "Hey Sam goodbye",
                ], debug=True)
        self.assertIn("[debug] Heard: 'Hey Sem what time is it' -> no wake phrase",
                      printed.getvalue())
        self.assertEqual(mic_calls[0].kwargs, {"max_wait": 60, "verbose": True})

    def test_debug_mode_is_silent_when_off(self):
        printed = io.StringIO()
        with mock.patch("builtins.print", wraps=lambda *a, **k: printed.write(" ".join(map(str, a)) + "\n")):
            self.run_app(True, ["private talk", "Hey Sam goodbye"])
        self.assertNotIn("private talk", printed.getvalue())

    def test_wake_mode_uses_the_larger_model_and_hints_only_on_standby(self):
        self.run_app(True, [
            "Hey Sam, hello",       # heard on standby: hint
            "and another thing",    # follow-up: no hint
            None,                   # silence: back to standby
            "Hey Sam goodbye",      # standby again: hint
        ])
        model = self.fakes["SpeechToText"].call_args.kwargs["model_size"]
        self.assertEqual(model, "small.en")
        calls = self.fakes["SpeechToText"].return_value.transcribe.call_args_list
        self.assertEqual([c.kwargs["prompt"] for c in calls],
                         ["Hey Sam.", None, "Hey Sam."])

    def test_normal_mode_keeps_the_base_model_and_no_hint(self):
        self.run_app(False, ["hello there", "goodbye"])
        model = self.fakes["SpeechToText"].call_args.kwargs["model_size"]
        self.assertEqual(model, "base")
        calls = self.fakes["SpeechToText"].return_value.transcribe.call_args_list
        self.assertEqual({c.kwargs["prompt"] for c in calls}, {None})

    def test_normal_mode_is_unchanged(self):
        handled, _, mic_calls = self.run_app(False, ["hello there", "goodbye"])
        self.assertEqual([c.args[0] for c in handled], ["hello there"])
        self.assertEqual(mic_calls[0].kwargs, {})


if __name__ == "__main__":
    unittest.main()
