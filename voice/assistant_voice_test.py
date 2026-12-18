
"""
Sam - Continuous Voice Assistant

Listens, understands, searches the web,
responds and speaks.
"""

import time

from voice.microphone import record_audio
from voice.speech_to_text import SpeechToText
from voice.text_to_speech import TextToSpeech

from brain.ai_engine import AIEngine
from brain.assistant import Assistant, is_exit_command
from brain.web_search import WebSearch


def main():

    print("\nInitializing Sam...")

    # Initialize all engines once.
    speech_engine = SpeechToText()
    speech_output = TextToSpeech()
    ai_engine = AIEngine()
    search_engine = WebSearch()
    sam = Assistant(ai_engine, search_engine)

    idle_count = 0
    max_idle_attempts = 2

    print("\n" + "=" * 45)
    print("SAM IS READY!")
    print("Ask me anything. I can search the web.")
    print("Say 'Goodbye Sam' or 'Stop listening' to exit.")
    print("=" * 45)

    while True:

        audio = record_audio()

        if len(audio) == 0:

            idle_count += 1

            print("\nSam: I didn't hear anything.")

            if idle_count >= max_idle_attempts:

                speech_output.speak(
                    "I'm still here. Speak whenever you're ready."
                )

                idle_count = 0

            time.sleep(0.5)
            continue

        print("\nSam is processing your voice...")

        user_message = speech_engine.transcribe(audio)

        if not user_message or not user_message.strip():

            print("\nSam: I couldn't understand that.")
            speech_output.speak("Sorry, could you repeat that?")

            continue

        user_message = user_message.strip()
        idle_count = 0

        print(f"\nYou: {user_message}")

        # Check exit commands before searching.
        if is_exit_command(user_message):

            farewell = "Goodbye! It was nice talking to you."
            speech_output.speak(farewell)

            break

        print("\nSam is thinking...")

        answer = sam.handle(user_message)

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

    main()
