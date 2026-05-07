"""
main.py  –  Terminal REPL for Nexus Tourism Chatbot
=====================================================
Drop this file into the project root (same folder as model.py, nltk_utils.py,
intents.json, data.pth, database/, handlers/, utils/).

Run:
    python main.py

Optional flags:
    --token <jwt>   Start as an authenticated user (skip the login prompt).
    --login         Force an interactive login at startup.
    --register      Register a new account before chatting.

All chatbot features work identically to the GUI version:
  • NLP intent classification (PyTorch model)
  • Tour-package enquiries & itinerary look-ups
  • Booking flow (step-by-step prompts)
  • Self-learning (low-confidence → bot asks for answer, saves to DB)
  • Clarification round-trips
  • Company info, user profile, booking history
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import textwrap

import nltk
import torch
from nltk.stem import WordNetLemmatizer

# ---------------------------------------------------------------------------
# NLTK resource bootstrap
# ---------------------------------------------------------------------------
for _res in ("punkt", "wordnet", "omw-1.4", "punkt_tab"):
    try:
        nltk.data.find(
            f"tokenizers/{_res}" if _res.startswith("punkt") else f"corpora/{_res}"
        )
    except LookupError:
        nltk.download(_res, quiet=True)

# ---------------------------------------------------------------------------
# Local imports  (same as GUI version)
# ---------------------------------------------------------------------------
try:
    from model import NeuralNet
    from nltk_utils import bag_of_words, tokenize
except ImportError as _ie:
    sys.exit(
        f"[main.py] ERROR: Could not import local modules — {_ie}\n"
        "Ensure model.py and nltk_utils.py are in the same directory as main.py."
    )

from database.db_queries import (
    all_package_names,
    create_conversation,
    fetch_company_info,
    get_conversation_booking_state,
    get_conversation_messages,
    get_pax_limits,
    get_travel_types,
    get_user_bookings,
    get_user_conversations,
    get_user_preferences,
    get_user_profile,
    is_duplicate_booking,
    lookup_learned_fact,
    save_booking,
    save_learned_fact,
    save_message,
    update_conversation_state,
    update_user_theme,
    get_random_package_names,
    get_tourism_info,
    get_all_place_names,
)
from handlers.general_handler import get_standard_response
from handlers.learning_handler import (
    LearningState,
    capture_learning_answer,
    handle_low_confidence,
)
from handlers.tour_handler import (
    fuzzy_match_package,
    fuzzy_score,
    handle_inquire_itinerary,
    handle_inquire_limitations,
    handle_inquire_packages,
)
from handlers.auth_handler import get_current_user, login_user, register_user
from utils.validator import is_valid_input, validate_booking_date

# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------
from utils.path_resolver import get_base_path, get_db_path
_HERE = get_base_path()
INTENTS_PATH = os.path.join(_HERE, "intents.json")
MODEL_PATH   = os.path.join(_HERE, "data.pth")

PACKAGES_TAG    = "tour_packages"
ITINERARY_TAG   = "inquire_itinerary"
LIMITS_TAG      = "inquire_limitations"
COMPANY_TAG     = "company_info"
BOOKING_TAG     = "book_package"
MY_BOOKINGS_TAG = "my_bookings"
WHO_AM_I_TAG    = "who_am_i"
TOURISM_TAG     = "tourism_inquiry"

ADMIN_DATA_TAGS = frozenset({
    PACKAGES_TAG, ITINERARY_TAG, LIMITS_TAG, COMPANY_TAG,
    BOOKING_TAG, MY_BOOKINGS_TAG, WHO_AM_I_TAG, TOURISM_TAG,
})

CONFIDENCE_HIGH   = 0.85
CONFIDENCE_MEDIUM = 0.60
FUZZY_FACT_THRESHOLD = 0.72
BOT_NAME     = "Nexus"
CANCEL_WORDS = frozenset(
    {"cancel", "stop", "exit", "nevermind", "never mind", "abort", "quit"}
)

_lemmatizer = WordNetLemmatizer()

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE_RE  = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")

# ---------------------------------------------------------------------------
# Model loading
# ---------------------------------------------------------------------------
try:
    with open(INTENTS_PATH, "r", encoding="utf-8") as _f:
        intents_data = json.load(_f)
except FileNotFoundError:
    sys.exit(f"[main.py] ERROR: intents.json not found at {INTENTS_PATH}")

try:
    _ckpt = torch.load(MODEL_PATH, weights_only=False, map_location="cpu")
except FileNotFoundError:
    sys.exit(
        f"[main.py] ERROR: data.pth not found at {MODEL_PATH}.\n"
        "Run train.py first to generate the model."
    )

input_size  = _ckpt["input_size"]
hidden_size = _ckpt["hidden_size"]
output_size = _ckpt["output_size"]
all_words   = _ckpt["all_words"]
tags        = _ckpt["tags"]

model = NeuralNet(input_size, hidden_size, output_size)
model.load_state_dict(_ckpt["model_state"])
model.eval()

# ---------------------------------------------------------------------------
# NLP helpers
# ---------------------------------------------------------------------------

def _lemmatize_tokens(tokens: list[str]) -> list[str]:
    return [_lemmatizer.lemmatize(t.lower()) for t in tokens]


def lemmatized_bag_of_words(sentence: str, words: list[str]):
    tokens = _lemmatize_tokens(tokenize(sentence))
    return bag_of_words(tokens, words)


def run_model(sentence: str) -> tuple[str, float]:
    x = lemmatized_bag_of_words(sentence, all_words)
    x = torch.from_numpy(x.reshape(1, -1)).float()
    with torch.no_grad():
        out   = model(x)
        probs = torch.softmax(out, dim=1)
        conf, pred = torch.max(probs, dim=1)
    return tags[pred.item()], conf.item()

# ---------------------------------------------------------------------------
# Terminal rendering helpers
# ---------------------------------------------------------------------------
_W = 72  # wrap width


def _hr(char: str = "─") -> str:
    return char * _W


def _print_bot(msg: str) -> None:
    """Print a bot message with a prefix and word-wrap."""
    prefix = f"  {BOT_NAME}: "
    indent = " " * len(prefix)
    lines  = msg.splitlines()
    first  = True
    for line in lines:
        if not line.strip():
            print()
            first = False
            continue
        wrapped = textwrap.wrap(line, width=_W - len(prefix)) or [""]
        for i, w in enumerate(wrapped):
            print((prefix if first and i == 0 else indent) + w)
        first = False


def _print_section(title: str, rows: list[tuple[str, str]]) -> None:
    """Print a labelled key-value block."""
    print(f"\n  ┌── {title}")
    for k, v in rows:
        print(f"  │  {k:<20} {v}")
    print(f"  └{'─' * (_W - 3)}")


def render_response(resp: dict | str) -> None:
    """Convert the internal response dict (or plain string) to terminal output."""
    if isinstance(resp, str):
        _print_bot(resp)
        return

    rtype = resp.get("type", "text")
    msg   = resp.get("message", "")

    # ── plain text ──────────────────────────────────────────────────────────
    if rtype == "text":
        _print_bot(msg)

    # ── package list ────────────────────────────────────────────────────────
    elif rtype == "package_list":
        _print_bot(msg or "Here are our available tour packages:")
        packages = resp.get("data", [])
        if not packages:
            _print_bot("(No packages available right now.)")
        else:
            for pkg in packages:
                name     = pkg.get("name", "Unnamed")
                price    = pkg.get("price", "N/A")
                duration = pkg.get("duration", "N/A")
                details  = pkg.get("details", "")
                print(f"\n  ┌── {name}")
                print(f"  │  Price    : {price}")
                print(f"  │  Duration : {duration}")
                if details:
                    wrapped = textwrap.wrap(details, width=_W - 15)
                    for i, line in enumerate(wrapped):
                        print(f"  │  {'Details  :' if i == 0 else '           '} {line}")
                print(f"  └{'─' * (_W - 3)}")

    # ── booking summary (awaiting confirm) ──────────────────────────────────
    elif rtype == "booking_summary":
        _print_bot(msg or "Please review your booking details:")
        d = resp.get("data", {})
        _print_section("Booking Summary", [
            ("Package",     d.get("package_name", "N/A")),
            ("Name",        d.get("customer_name", "N/A")),
            ("Email",       d.get("email", "N/A")),
            ("Phone",       d.get("phone", "N/A")),
            ("Travel Date", d.get("travel_date", "N/A")),
            ("Pax Count",   str(d.get("pax_count", "N/A"))),
            ("Travel Type", d.get("travel_type", "N/A")),
            ("Remarks",     d.get("remarks", "None")),
        ])
        _print_bot("Type 'yes' to confirm or 'no' to cancel.")

    # ── booking list ─────────────────────────────────────────────────────────
    elif rtype == "booking_list":
        _print_bot(msg or "Your bookings:")
        bookings = resp.get("data", [])
        if not bookings:
            _print_bot("(No bookings found.)")
        else:
            for i, b in enumerate(bookings, 1):
                _print_section(f"Booking #{i}", [
                    ("Package",     b.get("package_name", "N/A")),
                    ("Date",        b.get("travel_date", "N/A")),
                    ("Pax",         str(b.get("pax_count", "N/A"))),
                    ("Travel Type", b.get("travel_type", "N/A")),
                    ("Status",      b.get("status", "N/A")),
                ])

    # ── user profile ─────────────────────────────────────────────────────────
    elif rtype == "user_profile":
        d = resp.get("data", {})
        _print_section("Your Profile", [
            ("Name",  f"{d.get('first_name','')} {d.get('last_name','')}".strip()),
            ("Email", d.get("email", "N/A")),
            ("Since", d.get("created_at", "N/A")),
        ])

    # ── company info ─────────────────────────────────────────────────────────
    elif rtype == "company_info":
        d = resp.get("data", {})
        _print_bot(d.get("description", str(d)))

    # ── fallback ─────────────────────────────────────────────────────────────
    else:
        if msg:
            _print_bot(msg)
        else:
            _print_bot(json.dumps(resp, indent=2))

    # ── suggestions ──────────────────────────────────────────────────────────
    suggestions = resp.get("suggestions", [])
    if suggestions:
        print(f"\n  💡 You could also ask:")
        for s in suggestions:
            print(f"     • {s}")


# ---------------------------------------------------------------------------
# Booking flow  (identical logic to GUI version)
# ---------------------------------------------------------------------------
_BOOKING_STEPS = [
    "customer_name",
    "email",
    "phone_number",
    "travel_date",
    "pax_count",
    "travel_type",
    "remarks",
]

_BOOKING_PROMPTS: dict[str, str | None] = {
    "customer_name": "What is your full name?",
    "email":         "What is your email address?",
    "phone_number":  "What is your phone number? (type 'skip' to leave blank)",
    "travel_date":   "What is your preferred travel date? (format: YYYY-MM-DD, e.g. 2025-08-15)",
    "pax_count":     "How many people will be travelling (including yourself)?",
    "travel_type":   None,  # prompt built dynamically
    "remarks":       "Any special requests or remarks? (type 'skip' to leave blank)",
}


def _wrap_text(msg: str) -> dict:
    return {"type": "text", "message": msg}


def _booking_summary(data: dict) -> dict:
    return {
        "type": "booking_summary",
        "message": "Please review your booking details:",
        "data": {
            "package_name":  data["package_name"],
            "customer_name": data["customer_name"],
            "email":         data["email"],
            "phone":         data.get("phone_number") or "N/A",
            "travel_date":   data["travel_date"],
            "pax_count":     data["pax_count"],
            "travel_type":   data["travel_type"],
            "remarks":       data.get("remarks") or "None",
        },
    }


def handle_booking_step(state: dict, user_input: str) -> tuple[dict, dict]:
    il = user_input.strip()

    if il.lower() in CANCEL_WORDS:
        return _wrap_text("Booking cancelled. Feel free to ask me anything else!"), {"active": False}

    if state.get("awaiting_confirm"):
        yes = any(w in il.lower() for w in ["yes", "yeah", "yep", "confirm", "ok", "sure"])
        no  = any(w in il.lower() for w in ["no", "nope", "cancel", "wrong"])
        if yes:
            if save_booking(state["data"]):
                return (
                    _wrap_text(
                        "✅ Your booking has been submitted and is awaiting admin approval.\n"
                        "We'll contact you at the email address you provided. Thank you for choosing Nexus! 🌴"
                    ),
                    {"active": False},
                )
            return _wrap_text("❌ There was a problem saving your booking. Please try again or contact us directly."), {"active": False}
        if no:
            return _wrap_text("Booking cancelled. How else can I help?"), {"active": False}
        return _wrap_text("Please reply 'yes' to confirm or 'no' to cancel."), state

    step = state["current_step"]
    data = state["data"]

    if step == "customer_name":
        if len(il) < 2:
            return _wrap_text("Please enter your full name (at least 2 characters)."), state
        data["customer_name"] = il

    elif step == "email":
        if not _EMAIL_RE.match(il):
            return _wrap_text("That doesn't look like a valid email address. Please try again."), state
        data["email"] = il

    elif step == "phone_number":
        data["phone_number"] = "" if il.lower() == "skip" else il

    elif step == "travel_date":
        is_valid, error_msg = validate_booking_date(il)
        if not is_valid:
            return _wrap_text(error_msg), state
        user_id      = data.get("user_id")
        package_name = data.get("package_name")
        if user_id and package_name and is_duplicate_booking(user_id, package_name, il):
            return (
                _wrap_text(
                    "You have already booked this package for this specific date. "
                    "Please choose a different date or package."
                ),
                state,
            )
        data["travel_date"] = il

    elif step == "pax_count":
        if not il.isdigit() or int(il) < 1:
            return _wrap_text("Please enter a valid number of travellers (e.g. 2)."), state
        pax = int(il)
        tt  = data.get("travel_type")
        if tt:
            mn, mx = get_pax_limits(data["package_name"], tt)
            if pax < mn:
                return _wrap_text(f"This option requires at least {mn} person(s). Please enter a higher number."), state
            if mx and pax > mx:
                return _wrap_text(f"This option allows a maximum of {mx} person(s). Please enter a lower number."), state
        data["pax_count"] = pax

    elif step == "travel_type":
        valid       = get_travel_types(data["package_name"])
        matched_tt  = next((t for t in valid if t.lower() == il.lower()), None)
        if not matched_tt:
            types_str = ", ".join(valid) if valid else "N/A"
            return _wrap_text(f"Please choose one of the available travel types: {types_str}"), state
        data["travel_type"] = matched_tt
        if "pax_count" in data:
            mn, mx = get_pax_limits(data["package_name"], matched_tt)
            if data["pax_count"] < mn or (mx and data["pax_count"] > mx):
                mx_str = "unlimited" if not mx else str(mx)
                return (
                    _wrap_text(
                        f"The '{matched_tt}' option requires {mn}–{mx_str} persons, "
                        f"but you entered {data['pax_count']}.\n"
                        "Please restart the booking with the correct group size."
                    ),
                    {"active": False},
                )

    elif step == "remarks":
        data["remarks"] = "" if il.lower() == "skip" else il

    current_idx = _BOOKING_STEPS.index(step)
    for next_step in _BOOKING_STEPS[current_idx + 1:]:
        if next_step == "travel_type":
            valid = get_travel_types(data["package_name"])
            if not valid:
                data["travel_type"] = "standard"
                continue
            types_str = " / ".join(valid)
            prompt = f"What travel type would you prefer? Options: {types_str}"
        else:
            prompt = _BOOKING_PROMPTS[next_step]
        state["current_step"] = next_step
        state["data"]         = data
        return _wrap_text(prompt), state

    state["data"]            = data
    state["awaiting_confirm"] = True
    return _booking_summary(data), state


def start_booking_flow(user_input: str, user_payload: dict) -> tuple[dict, dict]:
    matched    = fuzzy_match_package(user_input)
    user_id    = user_payload.get("user_id")
    first_name = user_payload.get("first_name", "")
    last_name  = user_payload.get("last_name", "")
    email      = user_payload.get("email", "")
    cname      = f"{first_name} {last_name}".strip()

    base_data = {"user_id": user_id, "customer_name": cname, "email": email}

    if not matched:
        names    = all_package_names()
        pkg_list = "\n".join(f"  • {n}" for n in names) if names else "  (none available)"
        return (
            _wrap_text(f"I'd love to help you book, {first_name}! Which package are you interested in?\n{pkg_list}"),
            {"active": True, "awaiting_package": True, "data": base_data},
        )

    travel_types  = get_travel_types(matched)
    tt_info       = ", ".join(travel_types) if travel_types else "standard"
    base_data["package_name"] = matched

    state = {
        "active":           True,
        "awaiting_package": False,
        "package_name":     matched,
        "current_step":     "phone_number",
        "awaiting_confirm": False,
        "data":             base_data,
    }
    return (
        _wrap_text(
            f"Great choice! Let's book the **{matched}** package, {first_name}. 🎉\n"
            f"Available travel types: {tt_info}\n\n"
            "I'll need a few details from you. Type 'cancel' at any time to stop.\n\n"
            f"{_BOOKING_PROMPTS['phone_number']}"
        ),
        state,
    )

# ---------------------------------------------------------------------------
# Suggestion engine  (identical to GUI version)
# ---------------------------------------------------------------------------
SUGGESTION_TEMPLATES = {
    PACKAGES_TAG:    ["I want to know about ${Place}", "How much tour for ${Place}?",
                      "Tell me about your company", "How do I book a tour?", "Show my bookings"],
    ITINERARY_TAG:   ["What are the limitations for ${Place}?", "How much is ${Place}?",
                      "Tell me about your company"],
    LIMITS_TAG:      ["Can I see the itinerary for ${Place}?", "List all tour packages",
                      "Tell me about your company"],
    COMPANY_TAG:     ["List all tour packages", "How do I book a tour?", "Who am I?"],
    BOOKING_TAG:     ["List all tour packages", "My bookings", "Tell me about your company"],
    MY_BOOKINGS_TAG: ["List all tour packages", "Who am I?", "Tell me about your company"],
    WHO_AM_I_TAG:    ["My bookings", "List all tour packages", "Tell me about your company"],
}


def build_suggestions(intent_tag: str) -> list[str]:
    templates = SUGGESTION_TEMPLATES.get(intent_tag, [])
    if not templates:
        return []
    num    = min(len(templates), random.choice([2, 3]))
    chosen = random.sample(templates, num)
    needs  = any("${Place}" in t for t in chosen)
    places = get_random_package_names(count=len(chosen)) if needs else []
    out    = []
    for t in chosen:
        if "${Place}" in t:
            place = places.pop(0) if places else "a package"
            out.append(t.replace("${Place}", place))
        else:
            out.append(t)
    return out

# ---------------------------------------------------------------------------
# Tag dispatcher  (same logic as GUI dispatch_tag)
# ---------------------------------------------------------------------------

def dispatch_tag(tag: str, sentence: str, booking_state: dict, user_payload: dict | None) -> tuple[dict, dict]:
    if tag == PACKAGES_TAG:
        reply, _ = handle_inquire_packages(sentence)
        return (reply if isinstance(reply, dict) else _wrap_text(reply)), booking_state

    if tag == ITINERARY_TAG:
        return _wrap_text(handle_inquire_itinerary(sentence)), booking_state

    if tag == LIMITS_TAG:
        return _wrap_text(handle_inquire_limitations(sentence)), booking_state

    if tag == COMPANY_TAG:
        raw = fetch_company_info(sentence)
        return (raw if isinstance(raw, dict) else _wrap_text(raw)), booking_state

    if tag == BOOKING_TAG:
        if not user_payload:
            return _wrap_text(
                "I would love to help you book that! "
                "But first, please sign in. Use the --login flag when starting the bot, "
                "or type 'login' at the prompt."
            ), booking_state
        reply, new_state = start_booking_flow(sentence, user_payload)
        return reply, new_state

    if tag == MY_BOOKINGS_TAG:
        if not user_payload:
            return _wrap_text("You need to be logged in to view your bookings. Type 'login' to sign in."), booking_state
        bookings = get_user_bookings(user_payload["user_id"])
        if not bookings:
            return _wrap_text("You haven't made any bookings yet! Ask me about our tour packages to get started. 🌴"), booking_state
        return {"type": "booking_list", "message": "Here are your current bookings:", "data": bookings}, booking_state

    if tag == WHO_AM_I_TAG:
        if not user_payload:
            return _wrap_text("You are currently browsing as a Guest. Type 'login' to view your profile. 👤"), booking_state
        profile = get_user_profile(user_payload["user_id"])
        if not profile:
            return _wrap_text("I couldn't retrieve your profile. Please try again."), booking_state
        return {"type": "user_profile", "data": profile}, booking_state

    if tag == TOURISM_TAG:
        places           = get_all_place_names()
        identified_place = None
        for place in places:
            if place.lower() in sentence.lower():
                identified_place = place
                break
        if identified_place:
            info = get_tourism_info(identified_place)
            if info:
                reply = (
                    f"**{info['name']}** is a {info['location_type']} destination.\n\n"
                    f"{info['description']}\n\n"
                    f"**Best time to visit:** {info['best_time_to_visit']}"
                )
                return _wrap_text(reply), booking_state
        places_list = "\n".join([f"• {p}" for p in places]) if places else "(None available right now)"
        return _wrap_text(
            f"Sri Lanka has many beautiful places! Some of our attractive destinations include:\n\n"
            f"{places_list}\n\nLet me know if you want details about any of them!"
        ), booking_state

    return _wrap_text(get_standard_response(tag, intents_data)), booking_state

# ---------------------------------------------------------------------------
# Core get_bot_response  (mirrors GUI version — no eel dependency)
# ---------------------------------------------------------------------------

def get_bot_response(
    raw: str,
    token:           str | None  = None,
    booking_state:   dict        = None,
    learning_state:  LearningState = None,
    is_clarifying:   bool        = False,
    clarify_tag:     str         = "",
    clarify_sentence: str        = "",
) -> tuple[dict, dict, LearningState, bool, str, str]:
    """
    Process one user turn.

    Returns:
        (response_dict,
         updated_booking_state,
         updated_learning_state,
         updated_is_clarifying,
         updated_clarify_tag,
         updated_clarify_sentence)
    """
    if booking_state   is None: booking_state   = {}
    if learning_state  is None: learning_state  = LearningState()

    raw = raw.strip()
    if not raw:
        return _wrap_text(""), booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence

    # ── input validation ────────────────────────────────────────────────────
    is_booking_date_step = (
        booking_state.get("active")
        and not booking_state.get("awaiting_package")
        and booking_state.get("current_step") in ("phone_number", "travel_date", "pax_count")
    )
    if not is_booking_date_step and not is_valid_input(raw):
        _invalid_intent = next(
            (i for i in intents_data["intents"] if i["tag"] == "invalid_input"), None
        )
        if _invalid_intent and _invalid_intent.get("responses"):
            return _wrap_text(random.choice(_invalid_intent["responses"])), booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence
        return _wrap_text("I'm sorry, that input seems invalid. Please try again with a valid question."), booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence

    user_payload = get_current_user(token) if token else None

    # ── active booking flow ─────────────────────────────────────────────────
    if booking_state.get("active"):
        if booking_state.get("awaiting_package"):
            matched = fuzzy_match_package(raw)
            if matched:
                travel_types  = get_travel_types(matched)
                tt_info       = ", ".join(travel_types) if travel_types else "standard"
                user_data     = booking_state.get("data", {})
                user_data["package_name"] = matched
                booking_state = {
                    "active": True, "awaiting_package": False,
                    "package_name": matched, "current_step": "phone_number",
                    "awaiting_confirm": False, "data": user_data,
                }
                return (
                    _wrap_text(
                        f"Perfect — the **{matched}** package! 🎉\n"
                        f"Available travel types: {tt_info}\n\n"
                        f"Type 'cancel' at any time to stop.\n\n"
                        f"{_BOOKING_PROMPTS['phone_number']}"
                    ),
                    booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence,
                )
            elif raw.lower() in CANCEL_WORDS:
                return (
                    _wrap_text("Booking cancelled. Feel free to ask me anything else!"),
                    {}, learning_state, False, "", "",
                )
            else:
                names    = all_package_names()
                pkg_list = "\n".join(f"  • {n}" for n in names)
                return (
                    _wrap_text(f"I didn't recognise that package. Please choose from:\n{pkg_list}"),
                    booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence,
                )
        else:
            reply, booking_state = handle_booking_step(booking_state, raw)
            if not booking_state.get("active"):
                booking_state = {}
            return reply, booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence

    # ── clarification round-trip ────────────────────────────────────────────
    if is_clarifying:
        yes = any(w in raw.lower() for w in ["yes","yeah","yep","correct","right","sure","ok"])
        no  = any(w in raw.lower() for w in ["no","nope","wrong","not","incorrect"])
        if yes:
            is_clarifying = False
            reply, booking_state = dispatch_tag(clarify_tag, clarify_sentence, booking_state, user_payload)
            if not reply:
                reply = _wrap_text("I understand your question but I'm not sure how to respond.")
            suggestions = build_suggestions(clarify_tag)
            if suggestions and isinstance(reply, dict):
                reply["suggestions"] = suggestions
            return reply, booking_state, learning_state, False, "", ""
        elif no:
            return (
                _wrap_text("Sorry about that! Could you rephrase your question?"),
                booking_state, learning_state, False, "", "",
            )
        else:
            friendly = clarify_tag.replace("_", " ")
            return (
                _wrap_text(f"I'm not sure — did you mean something about '{friendly}'? (yes / no)"),
                booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence,
            )

    # ── self-learning capture ────────────────────────────────────────────────
    if learning_state.is_learning:
        reply, learning_state = capture_learning_answer(raw, learning_state, CANCEL_WORDS, save_learned_fact)
        return _wrap_text(reply), booking_state, learning_state, False, "", ""

    # ── learned-fact look-up ─────────────────────────────────────────────────
    learned = lookup_learned_fact(raw, fuzzy_score, FUZZY_FACT_THRESHOLD)
    if learned:
        return _wrap_text(learned), booking_state, learning_state, False, "", ""

    # ── model inference ──────────────────────────────────────────────────────
    tag, prob = run_model(raw)
    print(f"  [debug] tag={tag!r}  prob={prob:.3f}")

    if prob >= CONFIDENCE_HIGH:
        reply, booking_state = dispatch_tag(tag, raw, booking_state, user_payload)
        if not reply:
            reply = _wrap_text("I understand your question but I'm not sure how to respond. Could you rephrase?")
        suggestions = build_suggestions(tag)
        if suggestions and isinstance(reply, dict):
            reply["suggestions"] = suggestions
        return reply, booking_state, learning_state, False, "", ""

    elif prob >= CONFIDENCE_MEDIUM:
        friendly      = tag.replace("_", " ")
        is_clarifying = True
        clarify_tag   = tag
        clarify_sentence = raw
        return (
            _wrap_text(f"I think you're asking about '{friendly}' — is that correct? (yes / no)"),
            booking_state, learning_state, True, tag, raw,
        )

    else:
        reply, learning_state = handle_low_confidence(raw, tag, ADMIN_DATA_TAGS)
        return _wrap_text(reply), booking_state, learning_state, False, "", ""

# ---------------------------------------------------------------------------
# Interactive auth helpers
# ---------------------------------------------------------------------------

def _interactive_login() -> str | None:
    """Prompt for credentials; return JWT token or None on failure."""
    print(f"\n  {'─'*40}")
    print("  Sign In")
    print(f"  {'─'*40}")
    email    = input("  Email   : ").strip()
    password = input("  Password: ").strip()
    ok, result = login_user(email, password)
    if ok:
        print(f"\n  ✅ Welcome back, {result.get('first_name', '')}!\n")
        return result["token"]
    print(f"\n  ❌ Login failed: {result}\n")
    return None


def _interactive_register() -> str | None:
    """Prompt for registration details; return JWT token or None on failure."""
    print(f"\n  {'─'*40}")
    print("  Register New Account")
    print(f"  {'─'*40}")
    first    = input("  First name : ").strip()
    last     = input("  Last name  : ").strip()
    email    = input("  Email      : ").strip()
    password = input("  Password   : ").strip()
    ok, msg  = register_user(first, last, email, password)
    print(f"\n  {'✅' if ok else '❌'} {msg}\n")
    if ok:
        ok2, result = login_user(email, password)
        if ok2:
            return result["token"]
    return None

# ---------------------------------------------------------------------------
# Terminal REPL
# ---------------------------------------------------------------------------

def _print_banner(token: str | None) -> None:
    print()
    print(_hr("═"))
    print(f"  {BOT_NAME}  –  Sri Lanka Travel & Tourism Assistant")
    print(_hr("═"))
    if token:
        payload = get_current_user(token)
        if payload:
            print(f"  Signed in as: {payload.get('first_name','')} {payload.get('last_name','')} <{payload.get('email','')}>")
    else:
        print("  Browsing as Guest  (type 'login' or 'register' to sign in)")
    print()
    print("  Commands: login · register · history · load <id> · new · quit")
    print(_hr())
    print()


def _print_history(token: str) -> None:
    payload = get_current_user(token)
    if not payload:
        print("  Not signed in.\n")
        return
    convs = get_user_conversations(payload["user_id"])
    if not convs:
        print("  No conversation history found.\n")
        return
    print(f"\n  {'ID':<6}  {'Title'}")
    print(f"  {'─'*6}  {'─'*50}")
    for c in convs:
        print(f"  {c['id']:<6}  {c.get('title','(untitled)')}")
    print()


def _load_and_print_conversation(token: str, conv_id: int) -> dict:
    """Restore and display a past conversation; return restored booking_state."""
    payload = get_current_user(token)
    if not payload:
        print("  Not signed in.\n")
        return {}
    msgs = get_conversation_messages(conv_id)
    state_json = get_conversation_booking_state(conv_id)
    try:
        restored_state = json.loads(state_json)
    except (ValueError, TypeError):
        restored_state = {}

    print(f"\n  {'─'*40}  Conversation #{conv_id}  {'─'*40}")
    for m in msgs:
        label = "You" if m["sender"] == "user" else BOT_NAME
        rtype = m.get("response_type", "text")
        if rtype != "text":
            try:
                parsed = json.loads(m["content"])
                render_response(parsed)
                continue
            except (ValueError, TypeError):
                pass
        print(f"\n  [{label}]  {m['content']}")
    print()
    return restored_state


def main() -> None:
    parser = argparse.ArgumentParser(description="Nexus Tourism Bot — Terminal Mode")
    parser.add_argument("--token",    help="Start with an existing JWT token")
    parser.add_argument("--login",    action="store_true", help="Prompt for login at startup")
    parser.add_argument("--register", action="store_true", help="Register a new account at startup")
    args = parser.parse_args()

    token: str | None = args.token

    if args.register:
        token = _interactive_register() or token
    elif args.login:
        token = _interactive_login() or token

    _print_banner(token)

    # Mutable session state
    booking_state:    dict          = {}
    learning_state:   LearningState = LearningState()
    is_clarifying:    bool          = False
    clarify_tag:      str           = ""
    clarify_sentence: str           = ""
    active_conv_id:   int | None    = None

    while True:
        try:
            raw = input("  You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n\n  Goodbye! 🌴\n")
            break

        if not raw:
            continue

        lower = raw.lower()

        # ── meta-commands ───────────────────────────────────────────────────
        if lower in ("quit", "exit", "bye"):
            print(f"\n  {BOT_NAME}: Goodbye! Hope to see you again soon. 🌴\n")
            break

        if lower == "login":
            new_token = _interactive_login()
            if new_token:
                token = new_token
                _print_banner(token)
            continue

        if lower == "register":
            new_token = _interactive_register()
            if new_token:
                token = new_token
                _print_banner(token)
            continue

        if lower == "history":
            if not token:
                print("  Not signed in. Type 'login' first.\n")
            else:
                _print_history(token)
            continue

        if lower.startswith("load "):
            if not token:
                print("  Not signed in. Type 'login' first.\n")
            else:
                try:
                    cid = int(lower.split()[1])
                    booking_state = _load_and_print_conversation(token, cid)
                    active_conv_id = cid
                    # reset clarify / learning
                    is_clarifying = False
                    clarify_tag = clarify_sentence = ""
                    learning_state = LearningState()
                except (IndexError, ValueError):
                    print("  Usage: load <conversation_id>\n")
            continue

        if lower == "new":
            booking_state  = {}
            learning_state = LearningState()
            is_clarifying  = False
            clarify_tag    = clarify_sentence = ""
            active_conv_id = None
            print(f"  {BOT_NAME}: Starting a fresh conversation. How can I help you? 🌴\n")
            continue

        # ── normal bot turn ─────────────────────────────────────────────────
        (
            response,
            booking_state,
            learning_state,
            is_clarifying,
            clarify_tag,
            clarify_sentence,
        ) = get_bot_response(
            raw,
            token           = token,
            booking_state   = booking_state,
            learning_state  = learning_state,
            is_clarifying   = is_clarifying,
            clarify_tag     = clarify_tag,
            clarify_sentence= clarify_sentence,
        )

        print()
        render_response(response)
        print()

        # ── persist to DB for authenticated users ───────────────────────────
        if token:
            user_payload = get_current_user(token)
            if user_payload:
                uid = user_payload["user_id"]
                if not active_conv_id:
                    title = raw[:60] or "New Chat"
                    active_conv_id = create_conversation(uid, title)
                if active_conv_id:
                    save_message(active_conv_id, "user", raw, "text")
                    rtype   = response.get("type", "text") if isinstance(response, dict) else "text"
                    content = (
                        response.get("message", "")
                        if rtype == "text"
                        else json.dumps(response)
                    )
                    save_message(active_conv_id, "bot", content, rtype)
                    try:
                        update_conversation_state(active_conv_id, json.dumps(booking_state))
                    except (TypeError, ValueError):
                        update_conversation_state(active_conv_id, "{}")


if __name__ == "__main__":
    main()