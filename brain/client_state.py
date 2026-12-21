"""
Sam - Per-request state for the hosted version

The hosted server keeps nothing about you. Your device sends your recent
chat and your saved memories with each message, and the server sends the
updated copies back. After every request the server forgets them again.
"""

MAX_HISTORY = 8          # messages kept between requests
MAX_CONTENT = 1200       # characters kept per message
MAX_MEMORIES = 200
MAX_MEMORY_TEXT = 500


class ClientMemory:
    """Stands in for the database memory, using a list from the device."""

    def __init__(self, memories=()):
        self.items = [(int(memory_id), str(text)) for memory_id, text in memories]
        self._next_id = max((i for i, _ in self.items), default=0) + 1

    def save_memory(self, text):
        text = (text or "").strip()[:MAX_MEMORY_TEXT]

        if not text:
            return

        # When full, the oldest memory makes room for the new one.
        while len(self.items) >= MAX_MEMORIES:
            self.items.pop(0)

        self.items.append((self._next_id, text))
        self._next_id += 1

    def get_all_memories(self):
        # Same shape as the database version: (id, text, saved-at).
        return [(memory_id, text, "") for memory_id, text in self.items]

    def delete_memory(self, memory_id):
        self.items = [
            (item_id, text) for item_id, text in self.items
            if item_id != memory_id
        ]


def trimmed_history(history):
    """The last few messages, each cut to a safe length."""
    return [
        {"role": item["role"], "content": item["content"][:MAX_CONTENT]}
        for item in history[-MAX_HISTORY:]
    ]


def run_with_state(assistant, message, state):
    """
    Handle one message using the state the device sent.

    Returns (reply, new_state). The assistant's own state is put back
    afterwards, so nothing about this user stays on the server.
    """
    engine = assistant.engine
    saved = (
        engine.conversation_history, engine.memory, assistant.pending_memory
    )

    try:
        engine.conversation_history = trimmed_history(state["history"])
        engine.memory = ClientMemory(
            (item["id"], item["text"]) for item in state["memories"]
        )
        pending = state.get("pending")
        assistant.pending_memory = (
            (pending["id"], pending["text"]) if pending else None
        )

        reply = assistant.handle(message, screen=True)

        pending_now = assistant.pending_memory
        new_state = {
            "history": trimmed_history(engine.conversation_history),
            "memories": [
                {"id": memory_id, "text": text}
                for memory_id, text in engine.memory.items
            ],
            "pending": (
                {"id": pending_now[0], "text": pending_now[1]}
                if pending_now else None
            ),
        }

        return reply, new_state

    finally:
        engine.conversation_history, engine.memory, assistant.pending_memory = saved
