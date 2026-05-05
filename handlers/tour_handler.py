from __future__ import annotations

from difflib import SequenceMatcher

from database.db_queries import (
    all_package_names,
    fetch_itinerary_for_package,
    fetch_limitations_for_package,
    fetch_package_detail,
    fetch_tour_packages,
)

FUZZY_PKG_THRESHOLD = 0.50


def fuzzy_score(a: str, b: str) -> float:
    """Combined Jaccard keyword-overlap + SequenceMatcher similarity (0–1)."""
    al, bl = a.lower(), b.lower()
    wa, wb = set(al.split()), set(bl.split())
    overlap = len(wa & wb) / max(len(wa), len(wb), 1)
    seq = SequenceMatcher(None, al, bl).ratio()
    return 0.55 * overlap + 0.45 * seq


def fuzzy_match_package(user_input: str, threshold: float = FUZZY_PKG_THRESHOLD) -> str | None:
    """
    Match user input to the closest tour_packages.package_name.

    Applies a substring bonus so short keyword queries like "safari",
    "beach", or "cultural" reliably resolve to the correct package.
    Returns None when no match exceeds the threshold.
    """
    names = all_package_names()
    if not names:
        return None

    il = user_input.lower()
    words = [w for w in il.split() if len(w) > 3]
    best_n, best_s = None, 0.0

    for name in names:
        nl = name.lower()
        score = fuzzy_score(il, nl)
        for w in words:
            if w in nl:
                score = min(1.0, score + 0.22)
                break
        if score > best_s:
            best_s, best_n = score, name

    return best_n if best_s >= threshold else None


def prompt_for_package_name() -> str:
    """Return a prompt listing all available packages when none was identified."""
    names = all_package_names()
    if not names:
        return "I'm sorry, there are no packages available at the moment."
    pkg_list = "\n".join(f"  • {n}" for n in names)
    return (
        "Which package are you asking about? Here are the available options:\n"
        f"{pkg_list}"
    )


def handle_inquire_itinerary(user_input: str) -> str:
    """Handle itinerary intent for package-specific queries."""
    matched = fuzzy_match_package(user_input)
    if not matched:
        return prompt_for_package_name()
    return fetch_itinerary_for_package(matched)


def handle_inquire_limitations(user_input: str) -> str:
    """Handle limitations intent for package-specific queries."""
    matched = fuzzy_match_package(user_input)
    if not matched:
        return prompt_for_package_name()
    return fetch_limitations_for_package(matched)


def handle_inquire_packages(user_input: str) -> tuple[dict | str, bool]:
    """
    Route a tour-package query to the correct fetch function.

    Returns (response, should_learn).
    response may be a rich dict (package_list) or a plain string.
    should_learn is always False — package data is admin-managed.
    """
    il = user_input.lower()

    wants_list = any(k in il for k in [
        "list", "all", "show", "available", "options",
        "what tours", "what packages", "what trips", "what do you have",
        "packages do you have", "do you have",
    ])

    if wants_list:
        return fetch_tour_packages(), False

    if any(k in il for k in ["itinerary", "schedule", "day by day", "programme", "plan"]):
        return handle_inquire_itinerary(user_input), False

    if any(k in il for k in [
        "limitation", "limit", "min", "max", "pax", "group",
        "solo", "couple", "family", "people", "person", "travel type",
        "maximum", "minimum",
    ]):
        return handle_inquire_limitations(user_input), False

    matched = fuzzy_match_package(il)
    if matched:
        return fetch_package_detail(matched, user_input), False

    return (
        "I'm not sure which package you mean. "
        "Try asking me to 'list all packages', or use a keyword like "
        "'safari', 'beach', 'cultural', or 'hill'.",
        False,
    )
