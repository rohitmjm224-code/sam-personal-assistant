"""
Sam - Voice Engine Test

Tests microphone recording and speech recognition.

Run from the project folder:
    .venv/bin/python -m voice.test_voice
"""

from voice.microphone import record_audio
from voice.speech_to_text import SpeechToText


def main():

    print("\nInitializing Sam's Voice Engine...")

    speech_engine = SpeechToText()

    print("\nSam is ready!")

    audio = record_audio()

    if len(audio) == 0:
        print("\nNo speech detected.")
        return

    print("\nSam is processing your voice...")

    text = speech_engine.transcribe(audio)

    print("\n" + "=" * 45)
    print("SAM UNDERSTOOD:")
    print("=" * 45)

    print(text if text else "No speech detected.")

    print("=" * 45)


if __name__ == "__main__":
    main()
