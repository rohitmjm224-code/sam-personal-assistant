"""
Tests for the wake phrase lab and the speech-to-text hint option.
No microphone, real model or download is used.
"""

import unittest
from unittest import mock

import numpy as np

from voice import wake_lab


class EvaluateTests(unittest.TestCase):

    def test_counts_hits_and_false_wakes(self):
        texts = {
            "p1": "Hey Sam.", "p2": "He is him!", "p3": "hey sam",
            "n1": "What is two plus two?", "n2": "Hey Sam, I am here.",
            "n3": "", "noise": "Hey Sam.",
        }
        result = wake_lab.evaluate(
            lambda audio: texts[audio], ["p1", "p2", "p3"],
            ["n1", "n2", "n3"], "noise"
        )
        self.assertEqual(result["hits"], 2)
        self.assertEqual(result["false_wakes"], 1)
        self.assertTrue(result["noise_false_wake"])
        self.assertEqual(result["heard"], ["Hey Sam.", "He is him!", "hey sam"])

    def test_missing_text_counts_as_not_heard(self):
        result = wake_lab.evaluate(lambda audio: None, ["a"], ["b"], "c")
        self.assertEqual(result["hits"], 0)
        self.assertEqual(result["heard"], [""])


class SpeechToTextOptionTests(unittest.TestCase):

    def make(self, **options):
        with mock.patch("voice.speech_to_text.WhisperModel") as model_class, \
                mock.patch("builtins.print"):
            from voice.speech_to_text import SpeechToText
            speech = SpeechToText(**options)
        model_class.return_value.transcribe.return_value = ([], None)
        return speech, model_class

    def test_default_model_is_still_base(self):
        _, model_class = self.make()
        self.assertEqual(model_class.call_args.args[0], "base")

    def test_model_size_can_be_chosen(self):
        _, model_class = self.make(model_size="small.en")
        self.assertEqual(model_class.call_args.args[0], "small.en")

    def test_prompt_is_passed_to_whisper_and_defaults_to_none(self):
        speech, model_class = self.make()
        audio = np.zeros(1600, dtype=np.float32)
        speech.transcribe(audio)
        self.assertIsNone(model_class.return_value.transcribe.call_args.kwargs["initial_prompt"])
        speech.transcribe(audio, prompt="Hey Sam.")
        self.assertEqual(model_class.return_value.transcribe.call_args.kwargs["initial_prompt"], "Hey Sam.")


if __name__ == "__main__":
    unittest.main()
