"""
Sam - Wake phrase lab

Records a few short clips of you, then checks how well different Whisper
settings write "Hey Sam". Nothing is sent anywhere and no recordings are kept.

Run from the project folder:
    .venv/bin/python -m voice.wake_lab

The first run downloads the extra Whisper models (about 1 GB in total).
"""

import numpy as np

from voice.microphone import record_audio
from voice.speech_to_text import SpeechToText
from voice.wake_word import find_wake_phrase

MODELS = ["base", "small.en", "small"]
PROMPTS = [None, "Hey Sam."]

POSITIVE_CLIPS = 5
NEGATIVE_PHRASES = [
    "What is two plus two?",
    "The weather is nice today.",
    "Samuel is here.",
]


def evaluate(transcribe, positives, negatives, noise):
    """
    Score one Whisper setting.

    transcribe: function that turns audio into text.
    Returns the texts heard and how many were treated as "Hey Sam".
    """
    heard = [transcribe(audio) or "" for audio in positives]
    wrong = [transcribe(audio) or "" for audio in negatives]
    noise_text = transcribe(noise) or ""

    return {
        "heard": heard,
        "hits": sum(find_wake_phrase(text)[0] for text in heard),
        "false_wakes": sum(find_wake_phrase(text)[0] for text in wrong),
        "noise_false_wake": find_wake_phrase(noise_text)[0],
    }


def record_clip(instruction):
    """Record one clip, retrying once if nothing was heard."""
    for _ in range(2):
        print(f"\n>>> {instruction}")
        audio = record_audio(max_wait=10, verbose=False)
        if len(audio) > 0:
            return audio
        print("Nothing heard. Trying again.")
    return None


def main():
    print("\nThis test records a few short clips. Speak naturally, as you")
    print("would when waking Sam, and wait for each '>>>' line.")

    positives = [
        clip for clip in (
            record_clip(f'Say "Hey Sam" ({number} of {POSITIVE_CLIPS})')
            for number in range(1, POSITIVE_CLIPS + 1)
        ) if clip is not None
    ]
    negatives = [
        clip for clip in (
            record_clip(f'Say: "{phrase}"') for phrase in NEGATIVE_PHRASES
        ) if clip is not None
    ]
    noise = np.random.default_rng(0).normal(0, 0.01, 32000).astype(np.float32)

    print(f"\nRecorded {len(positives)} 'Hey Sam' clips and "
          f"{len(negatives)} other clips. Testing Whisper settings...")

    rows = []

    for model in MODELS:
        speech = SpeechToText(model_size=model)

        for prompt in PROMPTS:
            result = evaluate(
                lambda audio: speech.transcribe(audio, prompt=prompt),
                positives, negatives, noise
            )
            rows.append((model, prompt, result))

    print("\n" + "=" * 60)
    print("RESULTS")
    print("=" * 60)

    for model, prompt, result in rows:
        print(f"\nmodel={model}  hint={'Hey Sam.' if prompt else 'none'}")
        print(f"  'Hey Sam' recognised:  {result['hits']} of {len(positives)}")
        print(f"  wrongly woken by other speech: "
              f"{result['false_wakes']} of {len(negatives)}")
        print(f"  wrongly woken by noise: "
              f"{'YES' if result['noise_false_wake'] else 'no'}")
        print(f"  heard: {result['heard']}")


if __name__ == "__main__":
    main()
