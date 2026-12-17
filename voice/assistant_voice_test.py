
"""
Sam - Continuous Voice Assistant

Listens, understands, searches the web,
responds and speaks.
"""

import re
import time

from voice.microphone import record_audio
from voice.speech_to_text import SpeechToText
from voice.text_to_speech import TextToSpeech

from brain.ai_engine import AIEngine
from brain.web_search import WebSearch


EXIT_COMMANDS = {
    "goodbye",
    "goodbye sam",
    "good bye",
    "good bye sam",
    "good by",
    "good by sam",
    "bye",
    "bye sam",
    "by sam",
    "stop listening",
    "stop listening sam",
    "exit sam",
    "quit sam",
    "shut down sam",
    "thats all sam",
}


def normalize_text(text):
    """Normalize recognized speech for command matching."""

    text = text.lower().strip()
    text = re.sub(r"[^\w\s']", "", text)
    text = re.sub(r"\s+", " ", text)

    return text


def is_exit_command(text):
    """Check whether the user wants Sam to stop."""

    return normalize_text(text) in EXIT_COMMANDS


def extract_memory_command(text):
    """Extract information the user explicitly asks Sam to remember."""

    normalized = normalize_text(text)

    patterns = [
        r"^(?:sam )?remember that (.+)$",
        r"^(?:sam )?remember (.+)$"
    ]

    for pattern in patterns:

        match = re.search(pattern, normalized)

        if match:
            return match.group(1).strip()

    return None


def extract_forget_command(text):
    """Extract information the user wants Sam to forget."""

    normalized = normalize_text(text)

    patterns = [
        r"^(?:sam )?forget that (.+)$",
        r"^(?:sam )?forget (.+)$"
    ]

    for pattern in patterns:

        match = re.search(pattern, normalized)

        if match:
            return match.group(1).strip()

    return None


def is_recall_memory_command(text):
    """Check whether the user wants to recall saved memories."""

    normalized = normalize_text(text)

    recall_commands = {
        "what do you remember about me",
        "sam what do you remember about me",
        "what do you remember",
        "sam what do you remember",
        "tell me what you remember about me",
        "sam tell me what you remember about me"
    }

    return normalized in recall_commands


def main():

    print("\nInitializing Sam...")

    # Initialize all engines once.
    speech_engine = SpeechToText()
    speech_output = TextToSpeech()
    ai_engine = AIEngine()
    search_engine = WebSearch()

    idle_count = 0
    max_idle_attempts = 2

    # Stores a memory waiting for deletion confirmation.
    pending_memory = None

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

        # Check whether the user wants Sam to remember something.
        memory_text = extract_memory_command(user_message)

        if memory_text:

            ai_engine.memory.save_memory(memory_text)

            confirmation = "Okay, I'll remember that."
            speech_output.speak(confirmation)

            continue

        # Check whether the user wants Sam to forget something.
        forget_text = extract_forget_command(user_message)

        if forget_text:

            saved_memories = ai_engine.memory.get_all_memories()

            matching_memories = [
                item for item in saved_memories
                if normalize_text(item[1]) == normalize_text(forget_text)
            ]

            if len(matching_memories) == 1:

                pending_memory = matching_memories[0]

                response = (
                    f"I found this memory: {pending_memory[1]}. "
                    "Do you want me to delete it? Please say yes or no."
                )

            elif len(matching_memories) > 1:

                response = (
                    "I found multiple matching memories. "
                    "Please make your request more specific."
                )

            else:

                response = "I couldn't find that memory."

            speech_output.speak(response)
            continue

        # Handle pending memory deletion confirmation.
        if pending_memory is not None:

            confirmation = normalize_text(user_message)

            if confirmation in {"yes", "yes sam", "confirm", "confirm sam"}:

                ai_engine.memory.delete_memory(pending_memory[0])

                speech_output.speak(
                    "Okay, I have deleted that memory."
                )

            elif confirmation in {"no", "no sam", "cancel", "cancel sam"}:

                speech_output.speak(
                    "Okay, I will keep that memory."
                )

            else:

                speech_output.speak(
                    "Please say yes to delete the memory or no to keep it."
                )

                continue

            pending_memory = None
            continue

        # Check whether the user wants to recall saved memories.
        if is_recall_memory_command(user_message):

            saved_memories = ai_engine.memory.get_all_memories()

            if saved_memories:

                memory_list = [
                    item[1] for item in saved_memories
                ]

                response = (
                    "Here's what I remember about you. "
                    + ". ".join(memory_list)
                )

            else:

                response = "I don't have any saved memories yet."

            speech_output.speak(response)

            continue

        # Decide whether web search is necessary.
        needs_search = ai_engine.should_search_web(user_message)

        web_results = None

        if needs_search:

            print("\nSam is searching the web...")

            try:

                web_results = search_engine.search(user_message)

            except Exception as error:

                print(f"Web search error: {error}")

                # Do not fall back to an unchecked answer from memory.
                speech_output.speak(
                    "The web search failed, so I can't check that "
                    "right now. Please try again."
                )

                continue

        else:

            print("\nSam is answering directly...")

        # Generate an answer.
        print("\nSam is thinking...")

        answer = ai_engine.generate_response(
            user_message,
            web_results=web_results
        )

        # Speak the answer.
        if answer and answer.strip():

            speech_output.speak(answer)

        else:

            speech_output.speak(
                "I'm sorry, I couldn't generate a response."
            )

    print("\nSam has shut down successfully.")


if __name__ == "__main__":

    main()
