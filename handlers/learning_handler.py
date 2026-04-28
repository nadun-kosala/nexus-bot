from __future__ import annotations

from dataclasses import dataclass


@dataclass
class LearningState:
    is_learning: bool = False
    pending_question: str = ""


ADMIN_DATA_KEYWORDS = [
    "price", "cost", "how much", "duration", "how long", "days", "nights",
    "package", "tour", "safari", "beach", "hill", "cultural", "wildlife",
    "itinerary", "schedule", "day by day", "plan", "programme", "logistics",
    "limitation", "limit", "min", "max", "pax", "group", "solo", "couple",
    "family", "people", "person", "travel type", "maximum", "minimum",
    "company", "certif", "facebook", "whatsapp", "contact", "about us",
    "who are you", "vehicle", "transport", "guide",
]


def is_admin_data_query(sentence: str, tag: str, admin_data_tags: set[str] | frozenset[str]) -> bool:
    """
    Return True when a low-confidence query targets admin-managed DB data.
    Used to suppress the learning loop for topics the admin controls.
    """
    if tag in admin_data_tags:
        return True
    sl = sentence.lower()
    return any(kw in sl for kw in ADMIN_DATA_KEYWORDS)


def is_cancel_input(raw: str, cancel_words: set[str] | frozenset[str]) -> bool:
    """Check whether input contains cancellation words."""
    return bool(set(raw.lower().split()) & set(cancel_words))


def capture_learning_answer(
    raw: str,
    state: LearningState,
    cancel_words: set[str] | frozenset[str],
    save_fact_func,
) -> tuple[str, LearningState]:
    """
    Capture answer while learning mode is active.

    Returns (bot_reply, updated_state).
    """
    if is_cancel_input(raw, cancel_words):
        return (
            "No problem! Feel free to ask me anything else.",
            LearningState(is_learning=False, pending_question=""),
        )

    save_fact_func(state.pending_question, raw)
    return (
        "Got it! I've learned:\n"
        f"  Q: {state.pending_question}\n"
        f"  A: {raw}\n"
        "I'll remember that for next time. 😊",
        LearningState(is_learning=False, pending_question=""),
    )


def handle_low_confidence(
    raw: str,
    predicted_tag: str,
    admin_data_tags: set[str] | frozenset[str],
) -> tuple[str, LearningState]:
    """
    Handle low-confidence prediction branch.

    Returns response and next learning state.
    """
    if is_admin_data_query(raw, predicted_tag, admin_data_tags):
        return (
            "I'm not sure about that specific detail. "
            "You can ask me to list packages, check pricing, view an itinerary, "
            "check group limitations, or contact us directly for more help!",
            LearningState(is_learning=False, pending_question=""),
        )

    return (
        "I'm not sure how to answer that yet. "
        "Could you tell me the correct answer so I can learn?",
        LearningState(is_learning=True, pending_question=raw),
    )
