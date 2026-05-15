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
    if tag in admin_data_tags:
        return True
    sl = sentence.lower()
    return any(kw in sl for kw in ADMIN_DATA_KEYWORDS)


def is_cancel_input(raw: str, cancel_words: set[str] | frozenset[str]) -> bool:
    return bool(set(raw.lower().split()) & set(cancel_words))


def capture_learning_answer(
    raw: str,
    state: LearningState,
    cancel_words: set[str] | frozenset[str],
    save_fact_func,
) -> tuple[str, LearningState]:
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
    if is_admin_data_query(raw, predicted_tag, admin_data_tags):
        return (
            LearningState(is_learning=False, pending_question=""),
        )

    return (
        LearningState(is_learning=True, pending_question=raw),
    )
