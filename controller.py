from __future__ import annotations

import json
import os
import random
import re
import sys

import eel
import nltk
import torch
from nltk.stem import WordNetLemmatizer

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
    insert_unresolved_query,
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
from nlp_utils import normalize_entities
from handlers.tour_handler import (
    fuzzy_match_package,
    fuzzy_score,
    handle_inquire_itinerary,
    handle_inquire_limitations,
    handle_inquire_packages,
)
from semantic_handler import get_semantic_match, validate_context

from handlers.auth_handler import get_current_user, login_user, register_user
from utils.validator import is_valid_input, validate_booking_date

for _res in ("punkt", "wordnet", "omw-1.4", "punkt_tab"):
    try:
        nltk.data.find(
            f"tokenizers/{_res}" if _res.startswith("punkt") else f"corpora/{_res}"
        )
    except LookupError:
        nltk.download(_res, quiet=True)

try:
    from model import NeuralNet
    from nltk_utils import bag_of_words, tokenize
except ImportError as _ie:
    sys.exit(
        f"[main.py] ERROR: Could not import local modules — {_ie}\n"
        "Ensure model.py and nltk_utils.py are in the same directory as main.py."
    )

_HERE = os.path.dirname(os.path.abspath(__file__))
INTENTS_PATH = os.path.join(_HERE, "intents.json")
MODEL_PATH = os.path.join(_HERE, "data.pth")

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
    BOOKING_TAG, MY_BOOKINGS_TAG, WHO_AM_I_TAG, TOURISM_TAG
})

CONFIDENCE_HIGH = 0.85
CONFIDENCE_MEDIUM = 0.60
SEMANTIC_ACTIVATION_CONFIDENCE = 0.80
FUZZY_FACT_THRESHOLD = 0.72
BOT_NAME = "Nexus"
CANCEL_WORDS = frozenset(
    {"cancel", "stop", "exit", "nevermind", "never mind", "abort", "quit"}
)

_lemmatizer = WordNetLemmatizer()


def _lemmatize_tokens(tokens: list[str]) -> list[str]:
    return [_lemmatizer.lemmatize(t.lower()) for t in tokens]


def lemmatized_bag_of_words(sentence: str, all_words: list[str]):
    tokens = _lemmatize_tokens(tokenize(sentence))
    return bag_of_words(tokens, all_words)


device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

try:
    with open(INTENTS_PATH, "r", encoding="utf-8") as _f:
        intents_data = json.load(_f)
except FileNotFoundError:
    sys.exit(f"[main.py] ERROR: intents.json not found at {INTENTS_PATH}")

try:
    _ckpt = torch.load(MODEL_PATH, weights_only=False, map_location=device)
except FileNotFoundError:
    sys.exit(
        f"[main.py] ERROR: data.pth not found at {MODEL_PATH}.\n"
        "Run train.py first to generate the model."
    )

input_size = _ckpt["input_size"]
hidden_size = _ckpt["hidden_size"]
output_size = _ckpt["output_size"]
all_words = _ckpt["all_words"]
tags = _ckpt["tags"]

model = NeuralNet(input_size, hidden_size, output_size).to(device)
model.load_state_dict(_ckpt["model_state"])
model.eval()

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
    "email": "What is your email address?",
    "phone_number": "What is your phone number? (type 'skip' to leave blank)",
    "travel_date": "What is your preferred travel date? (format: YYYY-MM-DD, e.g. 2025-08-15)",
    "pax_count": "How many people will be travelling (including yourself)?",
    "travel_type": None,
    "remarks": "Any special requests or remarks? (type 'skip' to leave blank)",
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------

def _wrap_text(msg: str) -> dict:
    """Wrap a plain string into the standard {type, message} envelope."""
    return {"type": "text", "message": msg}


def _booking_summary(data: dict) -> dict:
    """Return a booking summary as a structured dict for rich UI rendering."""
    return {
        "type": "booking_summary",
        "message": "Please review your booking details:",
        "data": {
            "package_name": data["package_name"],
            "customer_name": data["customer_name"],
            "email": data["email"],
            "phone": data.get("phone_number") or "N/A",
            "travel_date": data["travel_date"],
            "pax_count": data["pax_count"],
            "travel_type": data["travel_type"],
            "remarks": data.get("remarks") or "None",
        },
    }


def handle_booking_step(state: dict, user_input: str) -> tuple[str, dict]:
    il = user_input.strip()

    if il.lower() in CANCEL_WORDS:
        return ("Booking cancelled. Feel free to ask me anything else!", {"active": False})

    if state.get("awaiting_confirm"):
        yes = any(w in il.lower() for w in ["yes", "yeah", "yep", "confirm", "ok", "sure"])
        no = any(w in il.lower() for w in ["no", "nope", "cancel", "wrong"])

        if yes:
            if save_booking(state["data"]):
                return (
                    _wrap_text(
                        "✅ Your booking has been submitted and is awaiting admin approval.\n"
                        "We'll contact you at the email address you provided. Thank you for choosing Nexus! 🌴"
                    ),
                    {"active": False},
                )
            return (_wrap_text("❌ There was a problem saving your booking. Please try again or contact us directly."), {"active": False})
        if no:
            return (_wrap_text("Booking not confirmed. Would you like to start over?"), {"active": False})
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
        # Validate the date format and ensure it's not in the past
        is_valid, error_msg = validate_booking_date(il)
        if not is_valid:
            return _wrap_text(error_msg), state

        # Check for duplicate bookings
        user_id = data.get("user_id")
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
        tt = data.get("travel_type")
        if tt:
            mn, mx = get_pax_limits(data["package_name"], tt)
            if pax < mn:
                return (_wrap_text(f"This option requires at least {mn} person(s). Please enter a higher number."), state)
            if mx and pax > mx:
                return (_wrap_text(f"This option allows a maximum of {mx} person(s). Please enter a lower number."), state)
        data["pax_count"] = pax

    elif step == "travel_type":
        valid = get_travel_types(data["package_name"])
        matched_tt = next((t for t in valid if t.lower() == il.lower()), None)
        if not matched_tt:
            types_str = ", ".join(valid) if valid else "N/A"
            return (_wrap_text(f"Please choose one of the available travel types: {types_str}"), state)
        data["travel_type"] = matched_tt
        if "pax_count" in data:
            mn, mx = get_pax_limits(data["package_name"], matched_tt)
            if data["pax_count"] < mn or (mx and data["pax_count"] > mx):
                mx_str = "unlimited" if not mx else str(mx)
                return (
                    _wrap_text(
                        f"The '{matched_tt}' option requires {mn}–{mx_str} persons, but you entered {data['pax_count']}.\n"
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
        state["data"] = data
        return _wrap_text(prompt), state

    state["data"] = data
    state["awaiting_confirm"] = True
    return _booking_summary(data), state


def start_booking_flow(user_input: str, user_payload: dict) -> tuple[str, dict]:
    """Initialise a booking flow from a booking-intent trigger using authenticated user data."""
    matched = fuzzy_match_package(user_input)

    user_id = user_payload.get("user_id")
    first_name = user_payload.get("first_name", "")
    last_name = user_payload.get("last_name", "")
    email = user_payload.get("email", "")
    customer_name = f"{first_name} {last_name}".strip()

    base_data = {
        "user_id": user_id,
        "customer_name": customer_name,
        "email": email
    }

    if not matched:
        names = all_package_names()
        pkg_list = "\n".join(f"  • {n}" for n in names) if names else "  (none available)"
        return (
            _wrap_text(f"I'd love to help you book, {first_name}! Which package are you interested in?\n{pkg_list}"),
            {"active": True, "awaiting_package": True, "data": base_data},
        )

    travel_types = get_travel_types(matched)
    tt_info = ", ".join(travel_types) if travel_types else "standard"

    base_data["package_name"] = matched

    state = {
        "active": True,
        "awaiting_package": False,
        "package_name": matched,
        "current_step": "phone_number",
        "awaiting_confirm": False,
        "data": base_data,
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


def run_model(sentence: str) -> tuple[str, float]:
    x = lemmatized_bag_of_words(sentence, all_words)
    x = torch.from_numpy(x.reshape(1, -1)).float().to(device)
    with torch.no_grad():
        out = model(x)
        probs = torch.softmax(out, dim=1)
        conf, pred = torch.max(probs, dim=1)
    return tags[pred.item()], conf.item()


def dispatch_tag(tag: str, sentence: str, booking_state: dict, user_payload: dict | None) -> tuple[dict | None, dict]:
    if tag == PACKAGES_TAG:
        reply, _ = handle_inquire_packages(sentence)
        # reply may be a rich dict (package_list) or a plain string fallback
        return (reply if isinstance(reply, dict) else _wrap_text(reply)), booking_state

    if tag == ITINERARY_TAG:
        return _wrap_text(handle_inquire_itinerary(sentence)), booking_state

    if tag == LIMITS_TAG:
        return _wrap_text(handle_inquire_limitations(sentence)), booking_state

    if tag == COMPANY_TAG:
        # fetch_company_info returns a structured dict; pass it through directly.
        # Fall back to _wrap_text only if a plain string is returned.
        raw = fetch_company_info(sentence)
        return (raw if isinstance(raw, dict) else _wrap_text(raw)), booking_state

    if tag == BOOKING_TAG:
        if not user_payload:
            return _wrap_text("I would love to help you book that! But first, please click 'Sign In' in the top left corner to secure your booking."), booking_state

        reply, new_state = start_booking_flow(sentence, user_payload)
        return reply, new_state

    if tag == MY_BOOKINGS_TAG:
        if not user_payload:
            return _wrap_text("You need to be logged in to view your bookings. Please sign in first!"), booking_state
        bookings = get_user_bookings(user_payload["user_id"])
        if not bookings:
            return _wrap_text("You haven't made any bookings yet! Ask me about our tour packages to get started. 🌴"), booking_state
        return {
            "type": "booking_list",
            "message": "Here are your current bookings:",
            "data": bookings,
        }, booking_state

    if tag == WHO_AM_I_TAG:
        if not user_payload:
            return _wrap_text("You are currently browsing as a Guest. Please log in to view your profile! 👤"), booking_state
        profile = get_user_profile(user_payload["user_id"])
        if not profile:
            return _wrap_text("I couldn't retrieve your profile. Please try again."), booking_state
        return {"type": "user_profile", "data": profile}, booking_state

    if tag == TOURISM_TAG:
        places = get_all_place_names()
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
        reply = f"Sri Lanka has many beautiful places! Some of our attractive destinations include:\n\n{places_list}\n\nLet me know if you want details about any of them!"
        return _wrap_text(reply), booking_state

    return _wrap_text(get_standard_response(tag, intents_data)), booking_state


# ---------------------------------------------------------------------------
# Suggestion Engine
# ---------------------------------------------------------------------------
SUGGESTION_TEMPLATES = {
    PACKAGES_TAG: [
        "I want to know about ${Place}",
        "How much tour for ${Place}?",
        "Tell me about your company",
        "How do I book a tour?",
        "Show my bookings"
    ],
    ITINERARY_TAG: [
        "What are the limitations for ${Place}?",
        "How much is ${Place}?",
        "Tell me about your company"
    ],
    LIMITS_TAG: [
        "Can I see the itinerary for ${Place}?",
        "List all tour packages",
        "Tell me about your company"
    ],
    COMPANY_TAG: [
        "List all tour packages",
        "How do I book a tour?",
        "Who am I?"
    ],
    BOOKING_TAG: [
        "List all tour packages",
        "My bookings",
        "Tell me about your company"
    ],
    MY_BOOKINGS_TAG: [
        "List all tour packages",
        "Who am I?",
        "Tell me about your company"
    ],
    WHO_AM_I_TAG: [
        "My bookings",
        "List all tour packages",
        "Tell me about your company"
    ]
}

def build_suggestions(intent_tag: str) -> list[str]:
    """Return 2-3 random suggestions for the given intent_tag."""
    templates = SUGGESTION_TEMPLATES.get(intent_tag, [])
    if not templates:
        return []
    
    num_suggestions = min(len(templates), random.choice([2, 3]))
    chosen_templates = random.sample(templates, num_suggestions)
    
    needs_place = any("${Place}" in t for t in chosen_templates)
    places = get_random_package_names(count=len(chosen_templates)) if needs_place else []
    
    suggestions = []
    for t in chosen_templates:
        if "${Place}" in t:
            place = places.pop(0) if places else "a package"
            suggestions.append(t.replace("${Place}", place))
        else:
            suggestions.append(t)
            
    return suggestions


# ---------------------------------------------------------------------------
# Global state
# ---------------------------------------------------------------------------
learning_state = LearningState()
is_clarifying = False
clarify_tag = ""
clarify_sentence = ""
booking_state: dict = {}


def get_bot_response(raw: str, token: str | None = None) -> dict:
    global learning_state, is_clarifying, clarify_tag, clarify_sentence, booking_state

    raw = raw.strip()
    if not raw:
        return _wrap_text("")

    if raw.lower() in {"quit", "exit"}:
        return _wrap_text("Goodbye! Hope to see you again soon. 🌴")

    # ------------------------------------------------------------------
    # Input validation gate — must come before model inference AND before
    # the self-learning threshold check so gibberish never pollutes the DB.
    #
    # EXCEPTION: If booking_state is active and waiting for a date input,
    # bypass the alphabetic character check to allow dates like "2025-11-05".
    # ------------------------------------------------------------------
    is_booking_date_step = (
        booking_state.get("active")
        and not booking_state.get("awaiting_package")
        and booking_state.get("current_step") == "phone_number" or booking_state.get("current_step") == "travel_date" or booking_state.get("current_step") == "pax_count"
    )

    if not is_booking_date_step and not is_valid_input(raw):
        _invalid_intent = next(
            (i for i in intents_data["intents"] if i["tag"] == "invalid_input"), None
        )
        if _invalid_intent and _invalid_intent.get("responses"):
            return _wrap_text(random.choice(_invalid_intent["responses"]))
        return _wrap_text("I'm sorry, that input seems invalid. Please try again with a valid question.")

    user_payload = None
    if token:
        user_payload = get_current_user(token)

    if booking_state.get("active"):
        if booking_state.get("awaiting_package"):
            matched = fuzzy_match_package(raw)
            if matched:
                travel_types = get_travel_types(matched)
                tt_info = ", ".join(travel_types) if travel_types else "standard"

                user_data = booking_state.get("data", {})
                user_data["package_name"] = matched

                booking_state = {
                    "active": True,
                    "awaiting_package": False,
                    "package_name": matched,
                    "current_step": "phone_number",
                    "awaiting_confirm": False,
                    "data": user_data,
                }
                return _wrap_text(
                    f"Perfect — the **{matched}** package! 🎉\n"
                    f"Available travel types: {tt_info}\n\n"
                    "Type 'cancel' at any time to stop.\n\n"
                    f"{_BOOKING_PROMPTS['phone_number']}"
                )
            elif raw.lower() in CANCEL_WORDS:
                booking_state = {}
                return _wrap_text("Booking cancelled. Feel free to ask me anything else!")
            else:
                names = all_package_names()
                pkg_list = "\n".join(f"  • {n}" for n in names)
                return _wrap_text(f"I didn't recognise that package. Please choose from:\n{pkg_list}")
        else:
            reply, booking_state = handle_booking_step(booking_state, raw)
            return reply if isinstance(reply, dict) else _wrap_text(reply)

    if is_clarifying:
        yes = any(w in raw.lower() for w in ["yes", "yeah", "yep", "correct", "right", "sure", "ok"])
        no = any(w in raw.lower() for w in ["no", "nope", "wrong", "not", "incorrect"])

        if yes:
            is_clarifying = False
            reply, booking_state = dispatch_tag(clarify_tag, clarify_sentence, booking_state, user_payload)
            if not reply:
                reply = _wrap_text("I understand your question but I'm not sure how to respond.")
            suggestions = build_suggestions(clarify_tag)
            if suggestions and isinstance(reply, dict):
                reply["suggestions"] = suggestions
            return reply

        elif no:
            is_clarifying = False
            clarify_tag = ""
            clarify_sentence = ""
            return _wrap_text("Sorry about that! Could you rephrase your question?")

        else:
            friendly = clarify_tag.replace("_", " ")
            return _wrap_text(f"I'm not sure — did you mean something about '{friendly}'? (yes / no)")

    if learning_state.is_learning:
        reply, learning_state = capture_learning_answer(
            raw,
            learning_state,
            CANCEL_WORDS,
            save_learned_fact,
        )
        return _wrap_text(reply)

    learned = lookup_learned_fact(raw, fuzzy_score, FUZZY_FACT_THRESHOLD)
    if learned:
        return _wrap_text(learned)

    normalized_raw = normalize_entities(raw)
    tag, prob = run_model(normalized_raw)
    print("prob => ", prob)
    print("tag => ", tag)
    print("raw => ", raw)

    if prob >= CONFIDENCE_HIGH:
        reply, booking_state = dispatch_tag(tag, raw, booking_state, user_payload)
        if not reply:
            reply = _wrap_text("I understand your question but I'm not sure how to respond. Could you rephrase?")
        suggestions = build_suggestions(tag)
        if suggestions and isinstance(reply, dict):
            reply["suggestions"] = suggestions
        return reply

    semantic_answer = None
    if prob < SEMANTIC_ACTIVATION_CONFIDENCE:
        semantic_answer = get_semantic_match(normalized_raw)
    if semantic_answer:
        return _wrap_text(semantic_answer)

    elif prob >= CONFIDENCE_MEDIUM:
        friendly = tag.replace("_", " ")
        is_clarifying = True
        clarify_tag = tag
        clarify_sentence = raw
        return _wrap_text(f"I think you're asking about '{friendly}' — is that correct? (yes / no)")

    else:
        try:
            insert_unresolved_query(raw, prob)
        except Exception:
            pass

        if not validate_context(raw):
            return _wrap_text(
                "I specialize in Sri Lankan tourism and tour bookings. "
                "I'm afraid I can't help with that specific topic."
            )

        reply, learning_state = handle_low_confidence(raw, tag, ADMIN_DATA_TAGS)
        return _wrap_text(reply)


# ---------------------------------------------------------------------------
# Eel-exposed functions (JS → Python bridge)
# ---------------------------------------------------------------------------

@eel.expose
def get_bot_response_js(
    raw: str,
    token: str | None = None,
    conversation_id: int | None = None,
) -> dict:
    """
    Eel wrapper around get_bot_response with persistent chat history.

    For authenticated users:
      - Auto-creates a conversation on the first message if conversation_id is None.
      - Saves the user's input and the bot's response to the messages table.
      - Serialises the active booking_state to the conversations table.

    Returns:
      {"response": <bot response dict>, "conversation_id": <int or null>}
    """
    response = get_bot_response(raw, token)

    user_payload = get_current_user(token) if token else None
    active_conv_id = conversation_id  # may be updated below

    if user_payload:
        uid = user_payload["user_id"]

        # 1. Create a new conversation on the first message
        if not active_conv_id:
            title = raw.strip()[:60] or "New Chat"
            active_conv_id = create_conversation(uid, title)

        if active_conv_id:
            # 2. Persist user message
            save_message(active_conv_id, "user", raw, "text")

            # 3. Persist bot response
            rtype = response.get("type", "text") if isinstance(response, dict) else "text"
            if rtype == "text":
                content = response.get("message", "") if isinstance(response, dict) else str(response)
            else:
                # Rich response (booking_summary etc.) — serialise the whole dict
                content = json.dumps(response)
            save_message(active_conv_id, "bot", content, rtype)

            # 4. Persist booking_state so the flow can be resumed
            try:
                state_json = json.dumps(booking_state)
            except (TypeError, ValueError):
                state_json = "{}"
            update_conversation_state(active_conv_id, state_json)

    return {"response": response, "conversation_id": active_conv_id}


@eel.expose
def login_user_js(email: str, password: str) -> dict:
    """Expose login_user to JavaScript. Returns {ok, data} dict including theme_id."""
    ok, result = login_user(email, password)
    if ok:
        # Fetch the user's saved theme so the frontend can apply it immediately
        user_payload = get_current_user(result["token"])
        theme_id = "theme-dark"
        if user_payload:
            prefs = get_user_preferences(user_payload["user_id"])
            theme_id = prefs.get("theme_id", "theme-dark")
        result["theme_id"] = theme_id
        return {"ok": True, "data": result}
    return {"ok": False, "error": result}


@eel.expose
def register_user_js(first_name: str, last_name: str, email: str, password: str) -> dict:
    """Expose register_user to JavaScript. Returns {ok, message} dict."""
    ok, message = register_user(first_name, last_name, email, password)
    return {"ok": ok, "message": message}


@eel.expose
def get_preferences_js(token: str) -> dict:
    """Return the current user's preferences dict. Requires a valid JWT token."""
    user_payload = get_current_user(token)
    if not user_payload:
        return {"ok": False, "error": "Invalid or expired token."}
    prefs = get_user_preferences(user_payload["user_id"])
    return {"ok": True, "data": prefs}


@eel.expose
def update_theme_js(token: str, theme_id: str) -> dict:
    """Persist a new theme_id for the authenticated user."""
    user_payload = get_current_user(token)
    if not user_payload:
        return {"ok": False, "error": "Invalid or expired token."}
    ok = update_user_theme(user_payload["user_id"], theme_id)
    return {"ok": ok}


@eel.expose
def get_history_list_js(token: str) -> dict:
    """Return a list of the user's past conversations."""
    user_payload = get_current_user(token)
    if not user_payload:
        return {"ok": False, "error": "Invalid or expired token."}
    convs = get_user_conversations(user_payload["user_id"])
    return {"ok": True, "data": convs}


@eel.expose
def load_conversation_js(token: str, conversation_id: int) -> dict:
    """
    Load a past conversation: restore its booking_state on the backend
    and return all messages so the frontend can re-render them.
    """
    global booking_state
    user_payload = get_current_user(token)
    if not user_payload:
        return {"ok": False, "error": "Invalid or expired token."}

    messages = get_conversation_messages(conversation_id)
    state_json = get_conversation_booking_state(conversation_id)
    try:
        booking_state = json.loads(state_json)
    except (ValueError, TypeError):
        booking_state = {}

    return {"ok": True, "messages": messages, "conversation_id": conversation_id}


@eel.expose
def export_conversation_js(token: str, conversation_id: int) -> dict:
    """Format a conversation as a plain-text string suitable for download."""
    user_payload = get_current_user(token)
    if not user_payload:
        return {"ok": False, "error": "Invalid or expired token."}

    messages = get_conversation_messages(conversation_id)
    lines = ["Nexus — Sri Lanka Travel Chat Export", "=" * 40, ""]
    for m in messages:
        label = "You" if m["sender"] == "user" else "Nexus"
        rtype = m.get("response_type", "text")
        if rtype != "text":
            try:
                parsed = json.loads(m["content"])
                content = json.dumps(parsed, indent=2)
            except (ValueError, TypeError):
                content = m["content"]
        else:
            content = m["content"]
        lines.append(f"[{label}]")
        lines.append(content)
        lines.append("")

    return {"ok": True, "text": "\n".join(lines)}


@eel.expose
def new_conversation_js(token: str) -> dict:
    """
    Reset the backend booking_state for a fresh conversation.
    Returns ok so the frontend knows the server state was cleared.
    """
    global booking_state, learning_state, is_clarifying, clarify_tag, clarify_sentence
    booking_state  = {}
    learning_state = LearningState()
    is_clarifying  = False
    clarify_tag    = ""
    clarify_sentence = ""
    return {"ok": True}


@eel.expose
def finalize_booking_js(token: str, conversation_id: int | None = None) -> dict:
    """
    Finalize and save a booking from the current booking_state.
    
    This function is called when a user clicks the "Confirm" button on the
    booking summary card. It:
    1. Validates that booking_state is in the awaiting_confirm stage
    2. Saves the booking to the database
    3. Clears the booking_state for future bookings
    4. Returns success/failure status
    """
    global booking_state

    # Validate that we have a current booking in awaiting_confirm state
    if not booking_state.get("awaiting_confirm"):
        return {
            "ok": False,
            "error": "No booking to confirm at this time. Please start a new booking."
        }

    # Validate user is authenticated
    user_payload = get_current_user(token)
    if not user_payload:
        return {"ok": False, "error": "Invalid or expired token. Please sign in again."}

    # Attempt to save the booking
    try:
        if save_booking(booking_state["data"]):
            # Clear the booking state on success
            booking_state = {}
            return {
                "ok": True,
                "message": "✅ Your booking has been confirmed and is awaiting admin approval. We'll contact you soon!"
            }
        else:
            return {
                "ok": False,
                "error": "Failed to save booking. Please try again or contact us directly."
            }
    except Exception as e:
        print(f"[controller.py] finalize_booking_js error: {e}")
        return {
            "ok": False,
            "error": f"An error occurred: {str(e)}"
        }




if __name__ == "__main__":
    eel.init("web")
    eel.start("index.html", size=(500, 750))