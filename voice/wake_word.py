"""
Sam - Wake phrase detection

Checks transcribed text for "Hey Sam" at the start of an utterance.
This is a text check on top of Whisper, not a dedicated wake-word engine.
"""

import re

# "Hey Sam" at the start, with common spelling and punctuation variants.
# "Samuel" and "Sam's" do not count.
WAKE_PATTERN = re.compile(
    r"^\W*(?:hey|hay)\W*sam(?![\w'\u2019])[\s,.:;!?-]*",
    flags=re.IGNORECASE,
)


def find_wake_phrase(text):
    """
    Return (found, command).

    command is whatever follows "Hey Sam", or "" if nothing does.
    """
    match = WAKE_PATTERN.match(text or "")

    if not match:
        return False, ""

    return True, text[match.end():].strip()
