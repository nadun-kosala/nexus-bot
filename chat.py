"""
chat.py — Nexus Tourism Chatbot  (v3.1 — Itinerary & Limitations Routing)
==========================================================================
3-Tier Architecture:
  Tier 1 — Natural Language Interface  : Console I/O (this file)
  Tier 2 — Inference Engine            : PyTorch neural net + rule-based NLP
  Tier 3 — Knowledge Base              : SQLite (chatbot_knowledge.db)

Database tables consumed:
  tour_packages         — package catalogue (name, duration, price, category)
  package_limitations   — min/max pax and travel type per package
  package_itineraries   — day-by-day itinerary per package / travel type
  bookings              — pending bookings created by users via the chat
  company_context       — company info, certifications, social links
  learned_facts         — Q&A pairs the bot learns at runtime

Intent tags handled (must match intents.json exactly):
  tour_packages         — list / detail queries about packages
  inquire_itinerary     — itinerary / schedule queries
  inquire_limitations   — group size / travel-type queries
  company_info          — company overview / contact / certifications
  book_package          — booking flow trigger

Booking flow (conversational multi-step):
  1. User expresses intent to book a package
  2. Bot confirms the package and shows available travel types
  3. Bot collects: name, email, phone, travel date, pax count, travel type, remarks
  4. Bot shows a summary and asks for confirmation
  5. On confirm → INSERT into bookings with status 'pending'

Learning-mode guard:
  Active learning is suppressed for questions about existing package data,
  pricing, limitations, itineraries, and company info — those fields are
  managed by admin, not learned via chat.

Dependencies (minimum versions):
  nltk   >= 3.9
  numpy  >= 2.2
  torch  >= 2.7
"""

from __future__ import annotations

import random
import json
import sqlite3
import os
import sys
import re

import torch
import nltk
from difflib import SequenceMatcher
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

# Local project utilities
try:
    from model import NeuralNet
    from nltk_utils import bag_of_words, tokenize
except ImportError as _ie:
    sys.exit(
        f"[chat.py] ERROR: Could not import local modules — {_ie}\n"
        "Ensure model.py and nltk_utils.py are in the same directory as chat.py."
    )

# ---------------------------------------------------------------------------
# Paths & constants
# ---------------------------------------------------------------------------

_HERE = os.path.dirname(os.path.abspath(__file__))

DB_PATH      = os.path.join(_HERE, "database", "chatbot_knowledge.db")
INTENTS_PATH = os.path.join(_HERE, "intents.json")
MODEL_PATH   = os.path.join(_HERE, "data.pth")

# Intent tag constants — must match intents.json tags exactly
PACKAGES_TAG   = "tour_packages"
ITINERARY_TAG  = "inquire_itinerary"
LIMITS_TAG     = "inquire_limitations"
COMPANY_TAG    = "company_info"
BOOKING_TAG    = "book_package"

# All tags that query admin-managed DB content (never trigger learning mode)
ADMIN_DATA_TAGS = frozenset({
    PACKAGES_TAG, ITINERARY_TAG, LIMITS_TAG, COMPANY_TAG, BOOKING_TAG
})

CONFIDENCE_HIGH   = 0.85
CONFIDENCE_MEDIUM = 0.60

FUZZY_PKG_THRESHOLD  = 0.50   # permissive — supports partial name queries
FUZZY_FACT_THRESHOLD = 0.72

BOT_NAME = "Nexus"

CANCEL_WORDS = frozenset(
    {"cancel", "stop", "exit", "nevermind", "never mind", "abort", "quit"}
)

# Keywords whose presence in a low-confidence query should block learning mode
# because the topic maps to admin-managed DB data
ADMIN_DATA_KEYWORDS = [
    "price", "cost", "how much", "duration", "how long", "days", "nights",
    "package", "tour", "safari", "beach", "hill", "cultural", "wildlife",
    "itinerary", "schedule", "day by day", "plan", "programme", "logistics",
    "limitation", "limit", "min", "max", "pax", "group", "solo", "couple",
    "family", "people", "person", "travel type", "maximum", "minimum",
    "company", "certif", "facebook", "whatsapp", "contact", "about us",
    "who are you", "vehicle", "transport", "guide",
]

# ---------------------------------------------------------------------------
# NLP helpers
# ---------------------------------------------------------------------------

_lemmatizer = WordNetLemmatizer()


def _lemmatize_tokens(tokens: list[str]) -> list[str]:
    return [_lemmatizer.lemmatize(t.lower()) for t in tokens]


def lemmatized_bag_of_words(sentence: str, all_words: list[str]):
    """Build a lemmatized bag-of-words vector for the neural net."""
    tokens = _lemmatize_tokens(tokenize(sentence))
    return bag_of_words(tokens, all_words)


def fuzzy_score(a: str, b: str) -> float:
    """Combined Jaccard keyword-overlap + SequenceMatcher similarity (0–1)."""
    al, bl = a.lower(), b.lower()
    wa, wb = set(al.split()), set(bl.split())
    overlap = len(wa & wb) / max(len(wa), len(wb), 1)
    seq     = SequenceMatcher(None, al, bl).ratio()
    return 0.55 * overlap + 0.45 * seq


def is_admin_data_query(sentence: str, tag: str) -> bool:
    """
    Return True when a low-confidence query targets admin-managed DB data.
    Used to suppress the learning loop for topics the admin controls.
    """
    if tag in ADMIN_DATA_TAGS:
        return True
    sl = sentence.lower()
    return any(kw in sl for kw in ADMIN_DATA_KEYWORDS)


# ---------------------------------------------------------------------------
# Model loading
# ---------------------------------------------------------------------------

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

try:
    with open(INTENTS_PATH, "r", encoding="utf-8") as _f:
        intents_data = json.load(_f)
except FileNotFoundError:
    sys.exit(f"[chat.py] ERROR: intents.json not found at {INTENTS_PATH}")

try:
    _ckpt = torch.load(MODEL_PATH, weights_only=False, map_location=device)
except FileNotFoundError:
    sys.exit(
        f"[chat.py] ERROR: data.pth not found at {MODEL_PATH}.\n"
        "Run train.py first to generate the model."
    )

input_size  = _ckpt["input_size"]
hidden_size = _ckpt["hidden_size"]
output_size = _ckpt["output_size"]
all_words   = _ckpt["all_words"]
tags        = _ckpt["tags"]

model = NeuralNet(input_size, hidden_size, output_size).to(device)
model.load_state_dict(_ckpt["model_state"])
model.eval()

# ---------------------------------------------------------------------------
# DB connection helper
# ---------------------------------------------------------------------------

def _conn() -> sqlite3.Connection:
    """Open a SQLite connection with Row factory enabled."""
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    return c

# ---------------------------------------------------------------------------
# Package helpers
# ---------------------------------------------------------------------------

def _all_package_names() -> list[str]:
    """Fetch all package names from the DB (used for fuzzy matching)."""
    try:
        with _conn() as con:
            rows = con.execute("SELECT package_name FROM tour_packages").fetchall()
        return [r["package_name"] for r in rows]
    except sqlite3.Error:
        return []


def fuzzy_match_package(user_input: str, threshold: float = FUZZY_PKG_THRESHOLD) -> str | None:
    """
    Match user input to the closest tour_packages.package_name.

    Applies a substring bonus so short keyword queries like "safari",
    "beach", or "cultural" reliably resolve to the correct package.
    Returns None when no match exceeds the threshold.
    """
    names = _all_package_names()
    if not names:
        return None

    il    = user_input.lower()
    words = [w for w in il.split() if len(w) > 3]
    best_n, best_s = None, 0.0

    for name in names:
        nl    = name.lower()
        score = fuzzy_score(il, nl)
        # Bonus: any meaningful input word is a substring of the package name
        for w in words:
            if w in nl:
                score = min(1.0, score + 0.22)
                break
        if score > best_s:
            best_s, best_n = score, name

    return best_n if best_s >= threshold else None


def _prompt_for_package_name() -> str:
    """Return a prompt listing all available packages when none was identified."""
    names = _all_package_names()
    if not names:
        return "I'm sorry, there are no packages available at the moment."
    pkg_list = "\n".join(f"  • {n}" for n in names)
    return (
        "Which package are you asking about? Here are the available options:\n"
        f"{pkg_list}"
    )

# ---------------------------------------------------------------------------
# fetch_package_list
# ---------------------------------------------------------------------------

def fetch_package_list() -> str:
    """Return a formatted bullet list of all packages with category and price."""
    try:
        with _conn() as con:
            rows = con.execute(
                "SELECT package_name, category, duration, price_per_person "
                "FROM tour_packages ORDER BY category"
            ).fetchall()
        if not rows:
            return "I'm sorry, there are no tour packages available at the moment."
        lines = ["Here are our available Sri Lanka tour packages:\n"]
        for r in rows:
            lines.append(
                f"  • {r['package_name']}  [{r['category']}]"
                f" — {r['duration']} | LKR {r['price_per_person']:,.2f}/person"
            )
        lines.append(
            "\nAsk me for details, itinerary, pricing, or group limitations for any package!"
        )
        return "\n".join(lines)
    except sqlite3.Error as e:
        return f"I had trouble fetching tour packages ({e}). Please try again."

# ---------------------------------------------------------------------------
# fetch_package_detail  (price / duration / full — NOT itinerary or limits)
# ---------------------------------------------------------------------------

def fetch_package_detail(name: str, user_input: str) -> str:
    """
    Return a context-aware response for a specific package.

    Handles price, duration, and full-detail modes.
    Itinerary and limitations are handled by their dedicated functions
    so the intent routing is clean and predictable.
    Internal DB IDs are never exposed to the user.
    """
    il = user_input.lower()

    wants_price    = any(k in il for k in ["price", "cost", "how much", "fee", "rate", "lkr"])
    wants_duration = any(k in il for k in ["duration", "how long", "days", "nights", "length"])

    try:
        with _conn() as con:
            pkg = con.execute(
                "SELECT id, package_name, duration, price_per_person, "
                "brief_description, category "
                "FROM tour_packages WHERE package_name = ?",
                (name,)
            ).fetchone()

        if not pkg:
            return (
                f"I couldn't find details for '{name}'. "
                "Try listing all packages or use a keyword like 'safari' or 'beach'."
            )

        pid      = pkg["id"]
        pkg_name = pkg["package_name"]
        duration = pkg["duration"]
        price    = pkg["price_per_person"]
        desc     = pkg["brief_description"]
        category = pkg["category"]

        # ── Price only ───────────────────────────────────────────────────
        if wants_price and not wants_duration:
            return f"The **{pkg_name}** package is priced at LKR {price:,.2f} per person."

        # ── Duration only ────────────────────────────────────────────────
        if wants_duration and not wants_price:
            return f"The **{pkg_name}** package lasts {duration}."

        # ── Full details (default) ───────────────────────────────────────
        with _conn() as con:
            lims = con.execute(
                "SELECT travel_type, min_person_count, max_person_count "
                "FROM package_limitations WHERE package_id = ?",
                (pid,)
            ).fetchall()

        lim_lines    = []
        travel_types = []
        for r in lims:
            mx = r["max_person_count"] if r["max_person_count"] else "unlimited"
            lim_lines.append(
                f"    – {r['travel_type']}: {r['min_person_count']}–{mx} person(s)"
            )
            travel_types.append(r["travel_type"])

        lim_text = "\n".join(lim_lines) if lim_lines else "    – Contact us for group details"
        tt_text  = ", ".join(travel_types) if travel_types else "N/A"

        return (
            f"━━━ {pkg_name} ━━━\n"
            f"  Category    : {category}\n"
            f"  Duration    : {duration}\n"
            f"  Price       : LKR {price:,.2f} per person\n"
            f"  Description : {desc}\n"
            f"  Travel Types: {tt_text}\n"
            f"  Group Sizes :\n{lim_text}\n\n"
            f"Would you like to see the itinerary, or shall I help you book this package?"
        )

    except sqlite3.Error as e:
        return f"I had trouble fetching package details ({e}). Please try again."

# ---------------------------------------------------------------------------
# fetch_itinerary  — dedicated handler for inquire_itinerary intent
# ---------------------------------------------------------------------------

def fetch_itinerary(user_input: str) -> str:
    """
    Fetch and return the itinerary for the package identified in user_input.

    If no specific package can be identified, asks the user to clarify.
    Queries package_itineraries joined through tour_packages.
    """
    matched = fuzzy_match_package(user_input)

    if not matched:
        return _prompt_for_package_name()

    try:
        with _conn() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?", (matched,)
            ).fetchone()

            if not pid_row:
                return f"I couldn't find a package named '{matched}'."

            rows = con.execute(
                "SELECT travel_type, itinerary_details "
                "FROM package_itineraries WHERE package_id = ? "
                "ORDER BY travel_type",
                (pid_row["id"],)
            ).fetchall()

        if not rows:
            return (
                f"I don't have a detailed itinerary for the **{matched}** package yet.\n"
                "Please contact us directly for the full day-by-day plan."
            )

        lines = [f"Itinerary for **{matched}**:\n"]
        for r in rows:
            lines.append(f"  ▸ Travel Type: {r['travel_type']}")
            lines.append(f"{r['itinerary_details']}\n")

        lines.append("Would you like to book this package or need any other details?")
        return "\n".join(lines)

    except sqlite3.Error as e:
        return f"I had trouble fetching the itinerary ({e}). Please try again."

# ---------------------------------------------------------------------------
# fetch_limitations  — dedicated handler for inquire_limitations intent
# ---------------------------------------------------------------------------

def fetch_limitations(user_input: str) -> str:
    """
    Fetch and return group size / travel-type limitations for a package.

    If no specific package can be identified, asks the user to clarify.
    Queries package_limitations joined through tour_packages.
    """
    matched = fuzzy_match_package(user_input)

    if not matched:
        return _prompt_for_package_name()

    try:
        with _conn() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?", (matched,)
            ).fetchone()

            if not pid_row:
                return f"I couldn't find a package named '{matched}'."

            rows = con.execute(
                "SELECT travel_type, min_person_count, max_person_count "
                "FROM package_limitations WHERE package_id = ? "
                "ORDER BY travel_type",
                (pid_row["id"],)
            ).fetchall()

        if not rows:
            return (
                f"I don't have group limitation details for the **{matched}** package yet.\n"
                "Please contact us directly for availability information."
            )

        lines = [f"Group & travel-type options for **{matched}**:\n"]
        for r in rows:
            mx = r["max_person_count"] if r["max_person_count"] else "unlimited"
            lines.append(
                f"  • {r['travel_type']}: {r['min_person_count']}–{mx} person(s)"
            )

        lines.append(
            "\nWould you like full package details, the itinerary, or to make a booking?"
        )
        return "\n".join(lines)

    except sqlite3.Error as e:
        return f"I had trouble fetching limitation details ({e}). Please try again."

# ---------------------------------------------------------------------------
# handle_packages_intent  — routes general package queries
# ---------------------------------------------------------------------------

def handle_packages_intent(user_input: str) -> tuple[str, bool]:
    """
    Route a tour-package query to the correct fetch function.

    Detects list vs. specific-package requests and further delegates
    itinerary / limitation sub-queries to their own functions so that
    the logic stays clean when these intents fire via the packages tag.

    Returns (response_text, should_learn).
    should_learn is always False — package data is admin-managed.
    """
    il = user_input.lower()

    wants_list = any(k in il for k in [
        "list", "all", "show", "available", "options",
        "what tours", "what packages", "what trips", "what do you have",
        "packages do you have", "do you have",
    ])

    if wants_list:
        return fetch_package_list(), False

    # Delegate sub-intents if keywords are present
    if any(k in il for k in ["itinerary", "schedule", "day by day", "programme", "plan"]):
        return fetch_itinerary(user_input), False

    if any(k in il for k in [
        "limitation", "limit", "min", "max", "pax", "group",
        "solo", "couple", "family", "people", "person", "travel type",
        "maximum", "minimum",
    ]):
        return fetch_limitations(user_input), False

    matched = fuzzy_match_package(il)
    if matched:
        return fetch_package_detail(matched, user_input), False

    # No specific package identified — helpful redirect, no learning
    return (
        "I'm not sure which package you mean. "
        "Try asking me to 'list all packages', or use a keyword like "
        "'safari', 'beach', 'cultural', or 'hill'.",
        False,
    )

# ---------------------------------------------------------------------------
# Company info helper
# ---------------------------------------------------------------------------

def fetch_company_info(user_input: str) -> str:
    """
    Return relevant company information from company_context.

    Detects whether the user wants contact details, certifications,
    or a general overview and tailors the response accordingly.
    """
    il = user_input.lower()
    wants_contact = any(k in il for k in [
        "contact", "phone", "whatsapp", "email", "reach",
        "call", "facebook", "social", "message",
    ])
    wants_cert = any(k in il for k in [
        "certif", "award", "accredit", "license", "registered",
    ])

    try:
        with _conn() as con:
            row = con.execute(
                "SELECT company_name, company_description, certifications, "
                "facebook_link, whatsapp_number, email "
                "FROM company_context LIMIT 1"
            ).fetchone()

        if not row:
            return (
                "I don't have company information loaded yet. "
                "Please contact us directly for assistance."
            )

        name  = row["company_name"]
        desc  = row["company_description"]
        certs = row["certifications"] or "N/A"
        fb    = row["facebook_link"]   or "N/A"
        wa    = row["whatsapp_number"] or "N/A"
        mail  = row["email"]           or "N/A"

        if wants_contact:
            return (
                f"You can reach **{name}** through:\n"
                f"  • WhatsApp : {wa}\n"
                f"  • Email    : {mail}\n"
                f"  • Facebook : {fb}"
            )

        if wants_cert:
            return f"**{name}** holds the following certifications:\n  {certs}"

        # General overview
        return (
            f"━━━ About {name} ━━━\n"
            f"{desc}\n\n"
            f"  Certifications : {certs}\n"
            f"  WhatsApp       : {wa}\n"
            f"  Email          : {mail}\n"
            f"  Facebook       : {fb}"
        )

    except sqlite3.Error as e:
        return f"I had trouble fetching company information ({e}). Please try again."

# ---------------------------------------------------------------------------
# Booking flow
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
    "travel_type":   None,   # Built dynamically from package_limitations
    "remarks":       "Any special requests or remarks? (type 'skip' to leave blank)",
}

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE_RE  = re.compile(r"^\d{4}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$")


def _get_travel_types(package_name: str) -> list[str]:
    """Fetch distinct travel types for a package from package_limitations."""
    try:
        with _conn() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?", (package_name,)
            ).fetchone()
            if not pid_row:
                return []
            rows = con.execute(
                "SELECT DISTINCT travel_type FROM package_limitations WHERE package_id = ?",
                (pid_row["id"],)
            ).fetchall()
        return [r["travel_type"] for r in rows]
    except sqlite3.Error:
        return []


def _get_pax_limits(package_name: str, travel_type: str) -> tuple[int, int | None]:
    """Return (min_pax, max_pax) for a package + travel_type combination."""
    try:
        with _conn() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?", (package_name,)
            ).fetchone()
            if not pid_row:
                return 1, None
            row = con.execute(
                "SELECT min_person_count, max_person_count "
                "FROM package_limitations "
                "WHERE package_id = ? AND travel_type = ?",
                (pid_row["id"], travel_type)
            ).fetchone()
        if row:
            return row["min_person_count"], row["max_person_count"]
        return 1, None
    except sqlite3.Error:
        return 1, None


def _save_booking(data: dict) -> bool:
    """
    Insert a confirmed booking into the bookings table with status 'pending'.
    Returns True on success, False on any error.
    """
    try:
        with _conn() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?",
                (data["package_name"],)
            ).fetchone()
            if not pid_row:
                return False
            con.execute(
                """
                INSERT INTO bookings
                    (package_id, customer_name, email, phone_number,
                     travel_date, pax_count, travel_type, remarks,
                     admin_approval_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    pid_row["id"],
                    data["customer_name"],
                    data["email"],
                    data.get("phone_number") or None,
                    data["travel_date"],
                    int(data["pax_count"]),
                    data["travel_type"],
                    data.get("remarks") or None,
                ),
            )
            con.commit()
        return True
    except sqlite3.Error as e:
        print(f"[chat.py] Booking save error: {e}")
        return False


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
    """
    Advance the booking state machine by one step.

    Booking state keys:
      active           : bool — True while booking is in progress
      awaiting_package : bool — True when we still need the user to name a package
      package_name     : str  — resolved package name
      current_step     : str  — field currently being collected
      awaiting_confirm : bool — summary shown; waiting for yes/no
      data             : dict — accumulated booking field values

    Returns (bot_reply, updated_state).
    """
    il = user_input.strip()

    # ── Cancellation ─────────────────────────────────────────────────────────
    if il.lower() in CANCEL_WORDS:
        return (
            "Booking cancelled. Feel free to ask me anything else!",
            {"active": False},
        )

    # ── Final confirmation ────────────────────────────────────────────────────
    if state.get("awaiting_confirm"):
        yes = any(w in il.lower() for w in ["yes", "yeah", "yep", "confirm", "ok", "sure"])
        no  = any(w in il.lower() for w in ["no", "nope", "cancel", "wrong"])

        if yes:
            if _save_booking(state["data"]):
                return (
                    "✅ Your booking has been submitted and is awaiting admin approval.\n"
                    "We'll contact you at the email address you provided. "
                    "Thank you for choosing Nexus! 🌴",
                    {"active": False},
                )
            else:
                return (
                    "❌ There was a problem saving your booking. "
                    "Please try again or contact us directly.",
                    {"active": False},
                )
        elif no:
            return (
                "Booking not confirmed. Would you like to start over?",
                {"active": False},
            )
        else:
            return "Please reply 'yes' to confirm or 'no' to cancel.", state

    step = state["current_step"]
    data = state["data"]

    # ── Validate & store the current step's input ────────────────────────────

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
        # Validate against limitations if travel_type is already known
        tt = data.get("travel_type")
        if tt:
            mn, mx = _get_pax_limits(data["package_name"], tt)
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
        valid      = _get_travel_types(data["package_name"])
        matched_tt = next((t for t in valid if t.lower() == il.lower()), None)
        if not matched_tt:
            types_str = ", ".join(valid) if valid else "N/A"
            return (
                f"Please choose one of the available travel types: {types_str}",
                state,
            )
        data["travel_type"] = matched_tt
        # Cross-validate pax if already collected
        if "pax_count" in data:
            mn, mx = _get_pax_limits(data["package_name"], matched_tt)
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

    # ── Advance to the next step ──────────────────────────────────────────────
    current_idx = _BOOKING_STEPS.index(step)

    for next_step in _BOOKING_STEPS[current_idx + 1:]:
        if next_step == "travel_type":
            valid = _get_travel_types(data["package_name"])
            if not valid:
                # No limitations recorded; default to 'standard' and skip
                data["travel_type"] = "standard"
                continue
            types_str = " / ".join(valid)
            prompt    = f"What travel type would you prefer? Options: {types_str}"
        else:
            prompt = _BOOKING_PROMPTS[next_step]

        state["current_step"] = next_step
        state["data"]         = data
        return prompt, state

    # ── All steps collected — show confirmation summary ───────────────────────
    state["data"]             = data
    state["awaiting_confirm"] = True
    return _booking_summary(data), state


def start_booking_flow(user_input: str) -> tuple[str, dict]:
    """
    Initialise a booking flow from a booking-intent trigger.

    Tries to resolve a package name from the user's input.
    If found, starts collecting data immediately.
    If not, presents the package list and waits.
    """
    matched = fuzzy_match_package(user_input)

    if not matched:
        names    = _all_package_names()
        pkg_list = "\n".join(f"  • {n}" for n in names) if names else "  (none available)"
        return (
            f"I'd love to help you book! Which package are you interested in?\n{pkg_list}",
            {"active": True, "awaiting_package": True, "data": {}},
        )

    travel_types = _get_travel_types(matched)
    tt_info      = ", ".join(travel_types) if travel_types else "standard"

    state = {
        "active":           True,
        "awaiting_package": False,
        "package_name":     matched,
        "current_step":     "customer_name",
        "awaiting_confirm": False,
        "data":             {"package_name": matched},
    }
    return (
        f"Great choice! Let's book the **{matched}** package. 🎉\n"
        f"Available travel types: {tt_info}\n\n"
        f"I'll need a few details from you. Type 'cancel' at any time to stop.\n\n"
        f"{_BOOKING_PROMPTS['customer_name']}",
        state,
    )

# ---------------------------------------------------------------------------
# Learned-facts helpers
# ---------------------------------------------------------------------------

def lookup_learned_fact(question: str) -> str | None:
    """Search learned_facts using fuzzy scoring; return best answer or None."""
    try:
        with _conn() as con:
            rows = con.execute(
                "SELECT user_question, bot_answer FROM learned_facts WHERE is_verified = 1"
            ).fetchall()
        if not rows:
            return None
        best_a, best_s = None, 0.0
        for r in rows:
            s = fuzzy_score(question, r["user_question"])
            if s > best_s:
                best_s, best_a = s, r["bot_answer"]
        return best_a if best_s >= FUZZY_FACT_THRESHOLD else None
    except sqlite3.Error:
        return None


def save_learned_fact(question: str, answer: str) -> None:
    """
    Persist a Q&A pair into learned_facts.
    Updates the answer if the question already exists (idempotent).
    """
    try:
        with _conn() as con:
            existing = con.execute(
                "SELECT id FROM learned_facts WHERE LOWER(user_question) = LOWER(?)",
                (question.strip(),),
            ).fetchone()
            if existing:
                con.execute(
                    "UPDATE learned_facts SET bot_answer = ? WHERE id = ?",
                    (answer.strip(), existing["id"]),
                )
                print(f"[chat.py] Updated fact — Q: '{question}'")
            else:
                con.execute(
                    "INSERT INTO learned_facts (user_question, bot_answer, is_verified) VALUES (?, ?, 0)",
                    (question.strip(), answer.strip()),
                )
                print(f"[chat.py] Saved fact   — Q: '{question}' | A: '{answer}'")
            con.commit()
    except sqlite3.Error as e:
        print(f"[chat.py] save_learned_fact error: {e}")

# ---------------------------------------------------------------------------
# Neural-net inference
# ---------------------------------------------------------------------------

def run_model(sentence: str) -> tuple[str, float]:
    """Tokenise, vectorise (lemmatized BoW), run model; return (tag, confidence)."""
    X = lemmatized_bag_of_words(sentence, all_words)
    X = torch.from_numpy(X.reshape(1, -1)).float().to(device)
    with torch.no_grad():
        out   = model(X)
        probs = torch.softmax(out, dim=1)
        conf, pred = torch.max(probs, dim=1)
    return tags[pred.item()], conf.item()

# ---------------------------------------------------------------------------
# Dispatch helper — maps a tag to its handler
# ---------------------------------------------------------------------------

def _dispatch_tag(tag: str, sentence: str, booking_state: dict) -> tuple[str | None, dict]:
    """
    Execute the correct handler for a confirmed intent tag.

    Returns (reply, booking_state).
    reply is None only when the tag is unrecognised (falls through to intents.json).
    """
    if tag == PACKAGES_TAG:
        reply, _ = handle_packages_intent(sentence)
        return reply, booking_state

    if tag == ITINERARY_TAG:
        return fetch_itinerary(sentence), booking_state

    if tag == LIMITS_TAG:
        return fetch_limitations(sentence), booking_state

    if tag == COMPANY_TAG:
        return fetch_company_info(sentence), booking_state

    if tag == BOOKING_TAG:
        reply, new_state = start_booking_flow(sentence)
        return reply, new_state

    # Standard intents.json response
    for intent in intents_data["intents"]:
        if intent["tag"] == tag:
            return random.choice(intent["responses"]), booking_state

    return None, booking_state   # tag not found anywhere

# ---------------------------------------------------------------------------
# Main chat loop
# ---------------------------------------------------------------------------

def main() -> None:
    """
    Primary conversation loop.

    Priority order each turn:
      1. Active booking flow
      2. Clarification state (medium-confidence yes/no)
      3. Learning state (capturing user-supplied answer)
      4. Learned-facts DB lookup
      5. Neural-net inference → HIGH / MEDIUM / LOW branch
    """
    print(f"\n{'='*58}")
    print(f"  {BOT_NAME} — Sri Lanka Tourism Assistant")
    print(f"  Type 'quit' to exit at any time.")
    print(f"{'='*58}\n")

    # Conversation state variables
    is_learning      : bool = False
    pending_question : str  = ""
    is_clarifying    : bool = False
    clarify_tag      : str  = ""
    clarify_sentence : str  = ""
    booking_state    : dict = {}   # empty = no active booking

    while True:
        try:
            raw = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{BOT_NAME}: Goodbye! Have a wonderful trip. 🌴")
            break

        if not raw:
            continue

        if raw.lower() in {"quit", "exit"}:
            print(f"{BOT_NAME}: Goodbye! Hope to see you again soon. 🌴")
            break

        # =================================================================
        # 1. BOOKING FLOW — highest priority when active
        # =================================================================
        if booking_state.get("active"):
            if booking_state.get("awaiting_package"):
                matched = fuzzy_match_package(raw)
                if matched:
                    travel_types = _get_travel_types(matched)
                    tt_info      = ", ".join(travel_types) if travel_types else "standard"
                    booking_state = {
                        "active":           True,
                        "awaiting_package": False,
                        "package_name":     matched,
                        "current_step":     "customer_name",
                        "awaiting_confirm": False,
                        "data":             {"package_name": matched},
                    }
                    print(
                        f"{BOT_NAME}: Perfect — the **{matched}** package! 🎉\n"
                        f"Available travel types: {tt_info}\n\n"
                        f"Type 'cancel' at any time to stop.\n\n"
                        f"{BOT_NAME}: {_BOOKING_PROMPTS['customer_name']}"
                    )
                elif raw.lower() in CANCEL_WORDS:
                    booking_state = {}
                    print(f"{BOT_NAME}: Booking cancelled. Feel free to ask me anything else!")
                else:
                    names    = _all_package_names()
                    pkg_list = "\n".join(f"  • {n}" for n in names)
                    print(
                        f"{BOT_NAME}: I didn't recognise that package. "
                        f"Please choose from:\n{pkg_list}"
                    )
            else:
                reply, booking_state = handle_booking_step(booking_state, raw)
                print(f"{BOT_NAME}: {reply}")
            continue

        # =================================================================
        # 2. CLARIFICATION STATE
        # =================================================================
        if is_clarifying:
            yes = any(w in raw.lower() for w in [
                "yes", "yeah", "yep", "correct", "right", "sure", "ok"
            ])
            no  = any(w in raw.lower() for w in [
                "no", "nope", "wrong", "not", "incorrect"
            ])

            if yes:
                is_clarifying = False
                reply, booking_state = _dispatch_tag(
                    clarify_tag, clarify_sentence, booking_state
                )
                if reply:
                    print(f"{BOT_NAME}: {reply}")

            elif no:
                is_clarifying    = False
                clarify_tag      = ""
                clarify_sentence = ""
                print(f"{BOT_NAME}: Sorry about that! Could you rephrase your question?")

            else:
                friendly = clarify_tag.replace("_", " ")
                print(
                    f"{BOT_NAME}: I'm not sure — did you mean something about "
                    f"'{friendly}'? (yes / no)"
                )
            continue

        # =================================================================
        # 3. LEARNING STATE — capture user's supplied answer
        # =================================================================
        if is_learning:
            if set(raw.lower().split()) & CANCEL_WORDS:
                is_learning      = False
                pending_question = ""
                print(f"{BOT_NAME}: No problem! Feel free to ask me anything else.")
            else:
                save_learned_fact(pending_question, raw)
                print(
                    f"{BOT_NAME}: Got it! I've learned:\n"
                    f"  Q: {pending_question}\n"
                    f"  A: {raw}\n"
                    f"I'll remember that for next time. 😊"
                )
                is_learning      = False
                pending_question = ""
            continue

        # =================================================================
        # 4. LEARNED-FACTS DB LOOKUP (before neural net)
        # =================================================================
        learned = lookup_learned_fact(raw)
        if learned:
            print(f"{BOT_NAME}: {learned}")
            continue

        # =================================================================
        # 5. NEURAL NET INFERENCE
        # =================================================================
        tag, prob = run_model(raw)

        # ── HIGH CONFIDENCE ───────────────────────────────────────────────
        if prob >= CONFIDENCE_HIGH:
            reply, booking_state = _dispatch_tag(tag, raw, booking_state)
            if reply:
                print(f"{BOT_NAME}: {reply}")
            else:
                # Tag exists in model but not in intents.json — safe fallback
                print(
                    f"{BOT_NAME}: I understand your question but I'm not sure how "
                    "to respond. Could you rephrase?"
                )

        # ── MEDIUM CONFIDENCE — ask for clarification ─────────────────────
        elif prob >= CONFIDENCE_MEDIUM:
            friendly = tag.replace("_", " ")
            print(
                f"{BOT_NAME}: I think you're asking about '{friendly}' — "
                f"is that correct? (yes / no)"
            )
            is_clarifying    = True
            clarify_tag      = tag
            clarify_sentence = raw

        # ── LOW CONFIDENCE ────────────────────────────────────────────────
        else:
            if is_admin_data_query(raw, tag):
                # Query targets admin-managed DB content — redirect, never learn
                print(
                    f"{BOT_NAME}: I'm not sure about that specific detail. "
                    "You can ask me to list packages, check pricing, view an itinerary, "
                    "check group limitations, or contact us directly for more help!"
                )
            else:
                # Unknown general topic — enter learning mode
                is_learning      = True
                pending_question = raw
                print(
                    f"{BOT_NAME}: I'm not sure how to answer that yet. "
                    "Could you tell me the correct answer so I can learn?"
                )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main()