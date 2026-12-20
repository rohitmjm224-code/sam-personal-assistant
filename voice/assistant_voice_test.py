
"""
Sam - Continuous Voice Assistant

Listens, understands, searches the web,
responds and speaks.

Run from the project folder:
    .venv/bin/python -m voice.assistant_voice_test         # always listening
    .venv/bin/python -m voice.assistant_voice_test --wake  # say "Hey Sam" first
    .venv/bin/python -m voice.assistant_voice_test --wake --debug  # also show
        what Sam hears on standby (it prints everything it hears, so use it
        only briefly)
"""

import argparse
import time

from voice.microphone import record_audio
from voice.speech_to_text import SpeechToText
from voice.text_to_speech import TextToSpeech
from voice.wake_word import find_wake_phrase

from brain.ai_engine import AIEngine
from brain.assistant import Assistant, is_exit_command
from brain.drawing import save_sketch
from brain.web_search import WebSearch

# After Sam answers in wake mode, how long Sam waits for a follow-up
# before going back to standby.
FOLLOW_UP_SECONDS = 6

# In standby, how long one listening cycle lasts before starting again.
STANDBY_CYCLE_SECONDS = 60

# Wake mode uses a larger Whisper model and, on standby only, a hint that
# "Hey Sam" may be said. In the voice.wake_lab test, the base model with no
# hint heard "Hey Sam" 0 times out of 5, and this setting heard it 5 of 5.
WAKE_MODEL = "small.en"
WAKE_HINT = "Hey Sam."


def main(wake_word=False, debug=False):

    print("\nInitializing Sam...")

    # Initialize all engines once.
    speech_engine = SpeechToText(
        model_size=WAKE_MODEL if wake_word else "base"
    )
    speech_output = TextToSpeech()
    ai_engine = AIEngine()
    search_engine = WebSearch()
    sam = Assistant(ai_engine, search_engine)

    idle_count = 0
    max_idle_attempts = 2

    # Without wake mode Sam is always listening. With wake mode Sam starts
    # on standby and only acts on speech that begins with "Hey Sam".
    listening = not wake_word

    print("\n" + "=" * 45)
    print("SAM IS READY!")

    if wake_word:
        print("Say 'Hey Sam' to wake me. Press Control+C to quit.")

        if debug:
            print("DEBUG ON: everything Sam hears on standby is printed.")
        else:
            print("Speech without 'Hey Sam' is ignored and not printed or kept.")
    else:
        print("Ask me anything. I can search the web.")
        print("Say 'Goodbye Sam' or 'Stop listening' to exit.")

    print("=" * 45)

    while True:

        if wake_word and listening:

            audio = record_audio(max_wait=FOLLOW_UP_SECONDS)

        elif wake_word:

            audio = record_audio(
                max_wait=STANDBY_CYCLE_SECONDS,
                verbose=debug
            )

        else:

            audio = record_audio()

        if len(audio) == 0:

            if wake_word:

                if listening:

                    listening = False

                    print("\nSam is on standby. Say 'Hey Sam'.")

                continue

            idle_count += 1

            print("\nSam: I didn't hear anything.")

            if idle_count >= max_idle_attempts:

                speech_output.speak(
                    "I'm still here. Speak whenever you're ready."
                )

                idle_count = 0

            time.sleep(0.5)
            continue

        on_standby = wake_word and not listening

        user_message = (
            speech_engine.transcribe(
                audio,
                prompt=WAKE_HINT if on_standby else None
            ) or ""
        ).strip()

        if wake_word:

            found, command = find_wake_phrase(user_message)

            if debug and not listening:
                print(
                    f"[debug] Heard: {user_message!r} -> "
                    f"{'wake phrase found' if found else 'no wake phrase'}"
                )

            # Not meant for Sam: nothing is printed or kept.
            if not listening and not found:
                continue

            listening = True

            if found:

                if not command:

                    speech_output.speak("Yes?")
                    continue

                user_message = command

        if not user_message:

            if wake_word:
                continue

            print("\nSam: I couldn't understand that.")
            speech_output.speak("Sorry, could you repeat that?")

            continue

        idle_count = 0

        print(f"\nYou: {user_message}")

        # Check exit commands before searching.
        if is_exit_command(user_message):

            farewell = "Goodbye! It was nice talking to you."
            speech_output.speak(farewell)

            break

        print("\nSam is thinking...")

        answer = sam.handle(user_message)

        # Sketches are saved and opened on this Mac.
        svg = getattr(answer, "svg", None)

        if svg:
            path = save_sketch(svg, getattr(answer, "title", None))
            print(f"(Sketch saved to {path})")

        # Speak the answer.
        if answer and answer.strip():

            # Web answers carry a shorter version to read aloud.
            speech_output.speak(
                answer,
                spoken=getattr(answer, "spoken", None)
            )

        else:

            speech_output.speak(
                "I'm sorry, I couldn't generate a response."
            )

    print("\nSam has shut down successfully.")


if __name__ == "__main__":

    parser = argparse.ArgumentParser(description="Sam voice assistant")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="in wake mode, print what Sam hears on standby"
    )
    parser.add_argument(
        "--wake",
        action="store_true",
        help='only respond to speech that starts with "Hey Sam"'
    )

    try:
        arguments = parser.parse_args()
        main(wake_word=arguments.wake, debug=arguments.debug)

    except KeyboardInterrupt:
        print("\n\nSam has shut down.")
