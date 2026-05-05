"""
utils/validator.py
------------------
Pre-processing input validation layer for the Nexus chatbot.

is_valid_input(text) returns True only when the string looks like a
legitimate natural-language query.  All checks are deliberately
conservative so that real travel questions with numbers / symbols
(e.g. "tour for 2 people", "LKR 500?") still pass through.
"""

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

# Matches a run of the SAME character repeated more than MAX_CONSECUTIVE_REPEAT times.
_RE_CONSECUTIVE = re.compile(r"(.)\1{" + str(MAX_CONSECUTIVE_REPEAT) + r",}", re.IGNORECASE)

# Matches a repeated sub-sequence of 2–8 chars (e.g. "ab" in "ababababab").
_RE_REPETITIVE = re.compile(r"(.{2,8})\1{2,}", re.IGNORECASE)

# Vowels used for the pronounceability check.
_VOWELS = frozenset("aeiouAEIOU")

# If the alphabetic portion of the string contains fewer than this fraction of
# vowels it is almost certainly random keyboard-mashing (e.g. "ysdvywq2r24").
# English text averages ~38 % vowels; we allow down to 10 % to be safe.
MIN_VOWEL_RATIO = 0.10


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_valid_input(text: str) -> bool:
    """
    Return True if *text* looks like a legitimate user query.

    Rejects:
    - Empty / whitespace-only strings
    - Strings with fewer than MIN_ALPHA_CHARS alphabetic characters
      (blocks: "00000", "#####", "......", "12345")
    - Strings with excessive consecutive identical characters
      (blocks: "yyyyyyyy", "zzzzzzzzzzz")
    - Strings dominated by a repeating sub-sequence
      (blocks: "asdfasdfasdf", "hahahahaha")
    - Strings where non-alpha characters make up more than MAX_NON_ALPHA_RATIO
      of the total length (blocks: "!0u245402", "###abc!!")

    Allows:
    - "I want a tour for 2 people"   → plenty of alpha, low non-alpha ratio
    - "Is it LKR 500?"               → 8 alpha chars, ratio ≈ 0.47
    - "Can I book the Sigiriya tour?" → clearly valid
    - "hi"                            → 2 alpha chars — borderline, kept valid
      (MIN_ALPHA_CHARS is 3 by default; "hi" has 2 → adjust if needed)
    """

    # --- 1. Empty / whitespace check -----------------------------------------
    stripped = text.strip()
    if len(stripped) < MIN_LENGTH:
        return False

    # --- 2. Minimum alphabetic-character count --------------------------------
    alpha_count = sum(ch.isalpha() for ch in stripped)
    if alpha_count < MIN_ALPHA_CHARS:
        return False

    # --- 3. Consecutive identical character check -----------------------------
    if _RE_CONSECUTIVE.search(stripped):
        return False

    # --- 4. Repetitive sub-sequence check -------------------------------------
    match = _RE_REPETITIVE.search(stripped)
    if match:
        repeated_span = len(match.group(0))
        if repeated_span / len(stripped) > MAX_REPEAT_RATIO:
            return False

    # --- 5. Non-alpha ratio check ---------------------------------------------
    non_alpha_count = sum(not ch.isalpha() for ch in stripped)
    if non_alpha_count / len(stripped) > MAX_NON_ALPHA_RATIO:
        return False

    # --- 6. Vowel-ratio (pronounceability) check ------------------------------
    # Only applied when the alphabetic portion is long enough (≥ 5 chars) to
    # avoid false-positives on short words like "hi", "ok", "pls".
    if alpha_count >= 5:
        vowel_count = sum(ch in _VOWELS for ch in stripped)
        if vowel_count / alpha_count < MIN_VOWEL_RATIO:
            return False

    return True


# ---------------------------------------------------------------------------
# Booking-specific validators
# ---------------------------------------------------------------------------

def validate_booking_date(date_text: str) -> tuple[bool, str | None]:
    """
    Validate a date string for booking context.

    Checks:
    1. Format must be YYYY-MM-DD
    2. Date must be today or in the future (not in the past)

    Returns:
        (is_valid, error_message)
        - (True, None) if the date is valid
        - (False, error_msg) if invalid

    Example:
        >>> is_valid, msg = validate_booking_date("2025-11-05")
        >>> if not is_valid:
        ...     print(msg)  # "The date provided is in the past. Please provide a valid future date."
    """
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
        # Shouldn't reach here given the regex, but defensive programming
        return (False, "The date format is invalid. Please use YYYY-MM-DD (e.g. 2025-11-05).")
