
"""
Sam - Text-to-Speech Module

Converts text into spoken audio using
the native macOS speech engine.
"""

import re
import subprocess


class TextToSpeech:

    def __init__(self):
        print("Initializing Sam's speech engine...")

    def speak(self, text, spoken=None):
        """
        Print the text, then speak it.

        If a shorter spoken version is supplied, that is what is read
        aloud while the screen still shows the full text.
        """

        if not text or not text.strip():
            print("No text provided to speak.")
            return

        print(f"\nSam: {text}")

        # Links stay on screen but are not read aloud.
        spoken = re.sub(r"https?://\S+", "", spoken or text).strip()

        subprocess.run(
            ["say", spoken],
            check=True
        )


if __name__ == "__main__":

    speech_engine = TextToSpeech()

    speech_engine.speak(
        "Hello Rohit! I am Sam, your personal AI assistant. "
        "I can now speak to you."
    )
