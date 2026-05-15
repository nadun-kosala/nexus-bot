from __future__ import annotations

import re
from datetime import datetime

# ---------------------------------------------------------------------------
# Tuneable thresholds
# ---------------------------------------------------------------------------

# Minimum number of distinct alphabetic characters the input must contain.
# Keeps "2 pax" valid (has 3 alpha chars: p-a-x) but kills "00000" / "#####".
# Set to 2 so short words like "hi" / "ok" also pass.
MIN_ALPHA_CHARS = 2

# Maximum fraction of non-alpha characters (digits + punctuation + spaces)
# relative to the *total* string length.  0.75 means ≤75 % non-alpha.
# "Is it LKR 500?" → ~46 % non-alpha → passes.
# "!0u245402"       → ~78 % non-alpha → fails.
MAX_NON_ALPHA_RATIO = 0.75

# Consecutive identical characters allowed (e.g. "..." = 3 dots is fine,
# "........." = 9 dots is gibberish).
MAX_CONSECUTIVE_REPEAT = 5

# Maximum fraction of the string that a single repeated sub-sequence may
# occupy.  Catches "asdfasdfasdf" style repeats.
MAX_REPEAT_RATIO = 0.60

# Minimum number of characters in total (after stripping whitespace).
MIN_LENGTH = 2


# ---------------------------------------------------------------------------
# Helper patterns compiled once at import time
# ---------------------------------------------------------------------------

_RE_CONSECUTIVE = re.compile(r"(.)\1{" + str(MAX_CONSECUTIVE_REPEAT) + r",}", re.IGNORECASE)

_RE_REPETITIVE = re.compile(r"(.{2,8})\1{2,}", re.IGNORECASE)

_VOWELS = frozenset("aeiouAEIOU")

# If the alphabetic portion of the string contains fewer than this fraction of
# vowels it is almost certainly random keyboard-mashing (e.g. "ysdvywq2r24").
# English text averages ~38 % vowels; we allow down to 10 % to be safe.
MIN_VOWEL_RATIO = 0.10


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_valid_input(text: str) -> bool:
    stripped = text.strip()
    if len(stripped) < MIN_LENGTH:
        return False

    alpha_count = sum(ch.isalpha() for ch in stripped)
    if alpha_count < MIN_ALPHA_CHARS:
        return False

    if _RE_CONSECUTIVE.search(stripped):
        return False

    match = _RE_REPETITIVE.search(stripped)
    if match:
        repeated_span = len(match.group(0))
        if repeated_span / len(stripped) > MAX_REPEAT_RATIO:
            return False

    non_alpha_count = sum(not ch.isalpha() for ch in stripped)
    if non_alpha_count / len(stripped) > MAX_NON_ALPHA_RATIO:
        return False

    if alpha_count >= 5:
        vowel_count = sum(ch in _VOWELS for ch in stripped)
        if vowel_count / alpha_count < MIN_VOWEL_RATIO:
            return False

    return True


# ---------------------------------------------------------------------------
# Booking-specific validators
# ---------------------------------------------------------------------------

def validate_booking_date(date_text: str) -> tuple[bool, str | None]:
    date_text = date_text.strip()
    date_pattern = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")

    # Check format
    if not date_pattern.match(date_text):
        return (False, "The date format is invalid. Please use YYYY-MM-DD (e.g. 2025-11-05).")

    try:
        provided_date = datetime.strptime(date_text, "%Y-%m-%d").date()
        today = datetime.now().date()

        if provided_date < today:
            return (False, "The date provided is in the past. Please provide a valid future date.")

        return (True, None)

    except ValueError:
        return (False, "The date format is invalid. Please use YYYY-MM-DD (e.g. 2025-11-05).")
