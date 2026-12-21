"""
Sam - Assistant

The one path every interface uses (voice, typing and the API):
memory commands, search routing, web search, then the answer.
"""

import re

from brain.drawing import drawing_subject

EXIT_COMMANDS = {
    "goodbye", "goodbye sam", "good bye", "good bye sam", "good by",
    "good by sam", "bye", "bye sam", "by sam", "stop listening",
    "stop listening sam", "exit", "quit", "exit sam", "quit sam",
    "shut down sam", "thats all sam",
}

# Optional "Sam," / "Hey Sam," / "please" before a command.
PREFIX = r"^\s*(?:(?:hey\s+)?sam\b[\s,.:!-]*)?(?:please\s+)?"


def normalize_text(text):
    """Lowercase and remove punctuation, for matching commands."""
    text = re.sub(r"[^\w\s']", "", text.lower().strip())
    return re.sub(r"\s+", " ", text)


def _memory_key(text):
    """Compare memories while keeping symbols such as C++ and 5:30."""
    return " ".join(text.casefold().split()).rstrip(".!?")


def is_exit_command(text):
    return normalize_text(text) in EXIT_COMMANDS


def _command_text(verb, text):
    """Return what follows 'remember' or 'forget', exactly as written."""
    match = re.search(
        PREFIX + verb + r"\b(\s+that\b)?[\s,:]*(.*?)\s*$",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return None

    said_that, rest = match.group(1), match.group(2)

    # "Remember when we talked?" is a question, not a command.
    if rest.endswith("?"):
        return None
    if not said_that and re.match(r"(?i)(when|how)\b", rest):
        return None

    return rest.rstrip(".! ") or None


def extract_memory_command(text):
    return _command_text("remember", text)


def extract_forget_command(text):
    return _command_text("forget", text)


def is_recall_memory_command(text):
    return normalize_text(text).removeprefix("sam ") in {
        "what do you remember about me",
        "what do you remember",
        "tell me what you remember about me",
    }


class Assistant:

    def __init__(self, engine, search):
        self.engine = engine
        self.search = search
        # A memory waiting for the user to confirm its deletion.
        self.pending_memory = None

    def handle(self, message, screen=False):
        """
        Take one message and return Sam's reply.

        screen=True is for typed chat and the phone page, where longer,
        formatted answers make sense. Voice keeps answers short.
        """
        message = (message or "").strip()

        if not message:
            return "I didn't receive a message. Could you repeat that?"

        memory_text = extract_memory_command(message)
        if memory_text:
            known = {
                _memory_key(item[1])
                for item in self.engine.memory.get_all_memories()
            }
            if _memory_key(memory_text) in known:
                return f"I already remember that: {memory_text}"

            self.engine.memory.save_memory(memory_text)
            return f"Okay, I'll remember this: {memory_text}"

        forget_text = extract_forget_command(message)
        if forget_text:
            return self._start_forget(forget_text)

        if self.pending_memory is not None:
            return self._confirm_forget(message)

        if is_recall_memory_command(message):
            memories = self.engine.memory.get_all_memories()
            if not memories:
                return "I don't have any saved memories yet."
            facts = [item[1].strip().rstrip(".!? ") for item in memories]
            return "Here's what I remember about you. " + ". ".join(facts) + "."

        subject = drawing_subject(message)
        if subject is not None:
            if not subject:
                return "What would you like me to draw?"
            return self.engine.draw_sketch(subject, user_message=message)

        return self._answer(message, screen)

    def _start_forget(self, forget_text):
        memories = self.engine.memory.get_all_memories()

        # Exact wording first, then ignore punctuation.
        matches = [
            item for item in memories
            if _memory_key(item[1]) == _memory_key(forget_text)
        ] or [
            item for item in memories
            if normalize_text(item[1]) == normalize_text(forget_text)
        ]

        if not matches:
            return "I couldn't find that memory."

        if len(matches) > 1:
            return (
                "I found multiple matching memories. "
                "Please make your request more specific."
            )

        self.pending_memory = matches[0]
        return (
            f"I found this memory: {matches[0][1]}. "
            "Do you want me to delete it? Please say yes or no."
        )

    def _confirm_forget(self, message):
        reply = normalize_text(message)

        if reply in {"yes", "yes sam", "confirm", "confirm sam"}:
            self.engine.memory.delete_memory(self.pending_memory[0])
            self.pending_memory = None
            return "Okay, I have deleted that memory."

        if reply in {"no", "no sam", "cancel", "cancel sam"}:
            self.pending_memory = None
            return "Okay, I will keep that memory."

        return "Please say yes to delete the memory or no to keep it."

    def _answer(self, message, screen=False):
        web_results = None

        if self.engine.should_search_web(message):
            print("\nSam is searching the web...")

            try:
                query = self.engine.make_search_query(message)
                web_results = self.search.search(query)

            except Exception as error:
                print(f"Web search error: {error}")
                # Do not fall back to an unchecked answer from memory.
                return (
                    "The web search failed, so I can't check that "
                    "right now. Please try again."
                )

        return self.engine.generate_response(
            message,
            web_results=web_results,
            screen=screen
        )
