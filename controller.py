from __future__ import annotations

import json
import os
import re
import sys

import nltk
import torch
from nltk.stem import WordNetLemmatizer

from database.db_queries import (
    all_package_names,
    fetch_company_info,
    get_pax_limits,
    get_travel_types,
    lookup_learned_fact,
    save_booking,
    save_learned_fact,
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

# NLTK resource bootstrap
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

PACKAGES_TAG = "tour_packages"
ITINERARY_TAG = "inquire_itinerary"
LIMITS_TAG = "inquire_limitations"
COMPANY_TAG = "company_info"
BOOKING_TAG = "book_package"

ADMIN_DATA_TAGS = frozenset({
    PACKAGES_TAG, ITINERARY_TAG, LIMITS_TAG, COMPANY_TAG, BOOKING_TAG
})

CONFIDENCE_HIGH = 0.85
CONFIDENCE_MEDIUM = 0.60
FUZZY_FACT_THRESHOLD = 0.72
BOT_NAME = "Nexus"
CANCEL_WORDS = frozenset(
    {"cancel", "stop", "exit", "nevermind", "never mind", "abort", "quit"}
)

_lemmatizer = WordNetLemmatizer()


def _lemmatize_tokens(tokens: list[str]) -> list[str]:
    return [_lemmatizer.lemmatize(t.lower()) for t in tokens]


def lemmatized_bag_of_words(sentence: str, all_words: list[str]):
    """Build a lemmatized bag-of-words vector for the neural net."""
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


def _booking_summary(data: dict) -> str:
    return (
        f"\n━━━ Booking Summary ━━━\n"
        f"  Package     : {data['package_name']}\n"
        f"  Name        : {data['customer_name']}\n"
        f"  Email       : {data['email']}\n"
        f"  Phone       : {data.get('phone_number') or 'N/A'}\n"
        f"  Travel Date : {data['travel_date']}\n"
        f"  Pax Count   : {data['pax_count']}\n"
        f"  Travel Type : {data['travel_type']}\n"
        f"  Remarks     : {data.get('remarks') or 'None'}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Shall I confirm this booking? (yes / no)"
    )


def handle_booking_step(state: dict, user_input: str) -> tuple[str, dict]:
    """Advance the booking state machine by one step."""
    il = user_input.strip()

    if il.lower() in CANCEL_WORDS:
        return (
            "Booking cancelled. Feel free to ask me anything else!",
            {"active": False},
        )

    if state.get("awaiting_confirm"):
        yes = any(w in il.lower() for w in ["yes", "yeah", "yep", "confirm", "ok", "sure"])
        no = any(w in il.lower() for w in ["no", "nope", "cancel", "wrong"])

        if yes:
            if save_booking(state["data"]):
                return (
                    "✅ Your booking has been submitted and is awaiting admin approval.\n"
                    "We'll contact you at the email address you provided. "
                    "Thank you for choosing Nexus! 🌴",
                    {"active": False},
                )
            return (
                "❌ There was a problem saving your booking. "
                "Please try again or contact us directly.",
                {"active": False},
            )
        if no:
            return (
                "Booking not confirmed. Would you like to start over?",
                {"active": False},
            )
        return "Please reply 'yes' to confirm or 'no' to cancel.", state

    step = state["current_step"]
    data = state["data"]

    if step == "customer_name":
        if len(il) < 2:
            return "Please enter your full name (at least 2 characters).", state
        data["customer_name"] = il

    elif step == "email":
        if not _EMAIL_RE.match(il):
            return "That doesn't look like a valid email address. Please try again.", state
        data["email"] = il

    elif step == "phone_number":
        data["phone_number"] = "" if il.lower() == "skip" else il

    elif step == "travel_date":
        if not _DATE_RE.match(il):
            return (
                "Please use the format YYYY-MM-DD (e.g. 2025-08-15).",
                state,
            )
        data["travel_date"] = il

    elif step == "pax_count":
        if not il.isdigit() or int(il) < 1:
            return "Please enter a valid number of travellers (e.g. 2).", state
        pax = int(il)
        tt = data.get("travel_type")
        if tt:
            mn, mx = get_pax_limits(data["package_name"], tt)
            if pax < mn:
                return (
                    f"This option requires at least {mn} person(s). "
                    "Please enter a higher number.",
                    state,
                )
            if mx and pax > mx:
                return (
                    f"This option allows a maximum of {mx} person(s). "
                    "Please enter a lower number.",
                    state,
                )
        data["pax_count"] = pax

    elif step == "travel_type":
        valid = get_travel_types(data["package_name"])
        matched_tt = next((t for t in valid if t.lower() == il.lower()), None)
        if not matched_tt:
            types_str = ", ".join(valid) if valid else "N/A"
            return (
                f"Please choose one of the available travel types: {types_str}",
                state,
            )
        data["travel_type"] = matched_tt
        if "pax_count" in data:
            mn, mx = get_pax_limits(data["package_name"], matched_tt)
            if data["pax_count"] < mn or (mx and data["pax_count"] > mx):
                mx_str = "unlimited" if not mx else str(mx)
                return (
                    f"The '{matched_tt}' option requires {mn}–{mx_str} persons, "
                    f"but you entered {data['pax_count']}.\n"
                    "Please restart the booking with the correct group size.",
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
        return prompt, state

    state["data"] = data
    state["awaiting_confirm"] = True
    return _booking_summary(data), state


def start_booking_flow(user_input: str) -> tuple[str, dict]:
    """Initialise a booking flow from a booking-intent trigger."""
    matched = fuzzy_match_package(user_input)

    if not matched:
        names = all_package_names()
        pkg_list = "\n".join(f"  • {n}" for n in names) if names else "  (none available)"
        return (
            f"I'd love to help you book! Which package are you interested in?\n{pkg_list}",
            {"active": True, "awaiting_package": True, "data": {}},
        )

    travel_types = get_travel_types(matched)
    tt_info = ", ".join(travel_types) if travel_types else "standard"

    state = {
        "active": True,
        "awaiting_package": False,
        "package_name": matched,
        "current_step": "customer_name",
        "awaiting_confirm": False,
        "data": {"package_name": matched},
    }
    return (
        f"Great choice! Let's book the **{matched}** package. 🎉\n"
        f"Available travel types: {tt_info}\n\n"
        "I'll need a few details from you. Type 'cancel' at any time to stop.\n\n"
        f"{_BOOKING_PROMPTS['customer_name']}",
        state,
    )


def run_model(sentence: str) -> tuple[str, float]:
    """Tokenise, vectorise (lemmatized BoW), run model; return (tag, confidence)."""
    x = lemmatized_bag_of_words(sentence, all_words)
    x = torch.from_numpy(x.reshape(1, -1)).float().to(device)
    with torch.no_grad():
        out = model(x)
        probs = torch.softmax(out, dim=1)
        conf, pred = torch.max(probs, dim=1)
    return tags[pred.item()], conf.item()


def dispatch_tag(tag: str, sentence: str, booking_state: dict) -> tuple[str | None, dict]:
    """Execute the correct handler for a confirmed intent tag."""
    if tag == PACKAGES_TAG:
        reply, _ = handle_inquire_packages(sentence)
        return reply, booking_state

    if tag == ITINERARY_TAG:
        return handle_inquire_itinerary(sentence), booking_state

    if tag == LIMITS_TAG:
        return handle_inquire_limitations(sentence), booking_state

    if tag == COMPANY_TAG:
        return fetch_company_info(sentence), booking_state

    if tag == BOOKING_TAG:
        reply, new_state = start_booking_flow(sentence)
        return reply, new_state

    return get_standard_response(tag, intents_data), booking_state


# --- ඉහතින් ඇති ඔබගේ පැරණි කේතය (imports, model loading, booking functions, dispatch_tag) කිසිවක් වෙනස් නොකර එලෙසම තබන්න ---

# ==========================================
# STATE MANAGEMENT (GUI එක සඳහා මතකය තබා ගැනීම)
# ==========================================
# GUI එකෙන් එක් එක් පණිවිඩය එවන විට, Chatbot එකට පෙර සිදුවූ දේ මතක තබා ගැනීමට මෙම variables උපකාරී වේ.

learning_state = LearningState()
is_clarifying = False
clarify_tag = ""
clarify_sentence = ""
booking_state: dict = {}


def get_bot_response(raw: str) -> str:
    """
    GUI එක මඟින් පරිශීලකයාගේ පණිවිඩය (raw) මෙම function එකට එවනු ලබයි.
    මෙය අදාළ තර්කනයන් හරහා ගොස් අවසාන පිළිතුර String එකක් ලෙස ආපසු (return) ලබා දෙයි.
    """
    global learning_state, is_clarifying, clarify_tag, clarify_sentence, booking_state

    raw = raw.strip()
    if not raw:
        return ""

    if raw.lower() in {"quit", "exit"}:
        return "Goodbye! Hope to see you again soon. 🌴"

    # 1. BOOKING STATE: පරිශීලකයා දැනටමත් Tour එකක් වෙන්කරමින් සිටී නම්
    if booking_state.get("active"):
        if booking_state.get("awaiting_package"):
            matched = fuzzy_match_package(raw)
            if matched:
                travel_types = get_travel_types(matched)
                tt_info = ", ".join(travel_types) if travel_types else "standard"
                booking_state = {
                    "active": True,
                    "awaiting_package": False,
                    "package_name": matched,
                    "current_step": "customer_name",
                    "awaiting_confirm": False,
                    "data": {"package_name": matched},
                }
                return (
                    f"Perfect — the **{matched}** package! 🎉\n"
                    f"Available travel types: {tt_info}\n\n"
                    "Type 'cancel' at any time to stop.\n\n"
                    f"{_BOOKING_PROMPTS['customer_name']}"
                )
            elif raw.lower() in CANCEL_WORDS:
                booking_state = {}
                return "Booking cancelled. Feel free to ask me anything else!"
            else:
                names = all_package_names()
                pkg_list = "\n".join(f"  • {n}" for n in names)
                return f"I didn't recognise that package. Please choose from:\n{pkg_list}"
        else:
            reply, booking_state = handle_booking_step(booking_state, raw)
            return reply

    # 2. CLARIFYING STATE: Bot ට හරියටම තේරුණේ නැති වෙලාවට අහන ප්‍රශ්නයට පිළිතුර
    if is_clarifying:
        yes = any(w in raw.lower() for w in ["yes", "yeah", "yep", "correct", "right", "sure", "ok"])
        no = any(w in raw.lower() for w in ["no", "nope", "wrong", "not", "incorrect"])

        if yes:
            is_clarifying = False
            reply, booking_state = dispatch_tag(clarify_tag, clarify_sentence, booking_state)
            return reply if reply else "I understand your question but I'm not sure how to respond."

        elif no:
            is_clarifying = False
            clarify_tag = ""
            clarify_sentence = ""
            return "Sorry about that! Could you rephrase your question?"

        else:
            friendly = clarify_tag.replace("_", " ")
            return f"I'm not sure — did you mean something about '{friendly}'? (yes / no)"

    # 3. LEARNING STATE: අලුත් දෙයක් ඉගෙන ගන්නා අවස්ථාව
    if learning_state.is_learning:
        reply, learning_state = capture_learning_answer(
            raw,
            learning_state,
            CANCEL_WORDS,
            save_learned_fact,
        )
        return reply

    # 4. LEARNED FACTS LOOKUP: කලින් ඉගෙනගත් දේවල් වලින් පිළිතුරක් තිබේදැයි බැලීම
    learned = lookup_learned_fact(raw, fuzzy_score, FUZZY_FACT_THRESHOLD)
    if learned:
        return learned

    # 5. NORMAL INFERENCE: PyTorch Model එක හරහා ප්‍රශ්නය යැවීම
    tag, prob = run_model(raw)

    if prob >= CONFIDENCE_HIGH:
        reply, booking_state = dispatch_tag(tag, raw, booking_state)
        return reply if reply else "I understand your question but I'm not sure how to respond. Could you rephrase?"

    elif prob >= CONFIDENCE_MEDIUM:
        friendly = tag.replace("_", " ")
        is_clarifying = True
        clarify_tag = tag
        clarify_sentence = raw
        return f"I think you're asking about '{friendly}' — is that correct? (yes / no)"

    else:
        reply, learning_state = handle_low_confidence(raw, tag, ADMIN_DATA_TAGS)
        return reply


# ==========================================
# CLI TESTING (Terminal එකෙන් පරීක්ෂා කිරීම සඳහා පමණි)
# ==========================================
if __name__ == "__main__":
    print(f"\n{'='*58}")
    print(f"  {BOT_NAME} — Sri Lanka Tourism Assistant")
    print("  Type 'quit' to exit at any time.")
    print(f"{'='*58}\n")

    while True:
        try:
            user_input = input("You: ").strip()
            if user_input.lower() in {"quit", "exit"}:
                print(f"{BOT_NAME}: Goodbye! Have a wonderful trip. 🌴")
                break
            
            # Function එක Call කිරීම
            response = get_bot_response(user_input)
            print(f"{BOT_NAME}: {response}")
            
        except (EOFError, KeyboardInterrupt):
            print(f"\n{BOT_NAME}: Goodbye! Have a wonderful trip. 🌴")
            break