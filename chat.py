"""
Sam - type to Sam in the Terminal (no microphone needed).

Run from the project folder:
    .venv/bin/python chat.py
"""

from brain.ai_engine import AIEngine
from brain.assistant import Assistant, is_exit_command
from brain.web_search import WebSearch


def main():
    sam = Assistant(AIEngine(), WebSearch())

    print("\nType a message. Type 'exit' to stop.")

    while True:
        try:
            message = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if is_exit_command(message):
            break

        if message:
            print(f"\nSam: {sam.handle(message)}")

    print("\nGoodbye!")


if __name__ == "__main__":
    main()
