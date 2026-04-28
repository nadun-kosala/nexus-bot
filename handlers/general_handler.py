from __future__ import annotations

import random


def get_standard_response(tag: str, intents_data: dict) -> str | None:
    """Return a standard intents.json response for a tag."""
    for intent in intents_data["intents"]:
        if intent["tag"] == tag:
            return random.choice(intent["responses"])
    return None
