import random
import json
import sqlite3
import os
import torch
from difflib import SequenceMatcher

from model import NeuralNet
from nltk_utils import bag_of_words, tokenize

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Resolve the database path relative to this script so the bot works
# regardless of the working directory it is launched from.
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chatbot_knowledge.db")

# The intent tag that triggers a live database lookup instead of a JSON reply.
PACKAGES_INTENT_TAG = "inquire_packages"

# If the model's top-class probability is below this value the bot considers
# the question "unknown" and enters learning mode.
CONFIDENCE_THRESHOLD = 0.95

# ---------------------------------------------------------------------------
# Model + intents loading  (unchanged from original)
# ---------------------------------------------------------------------------

device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

with open('intents.json', 'r') as f:
    intents = json.load(f)

FILE = "data.pth"
data = torch.load(FILE, weights_only=False)

input_size   = data["input_size"]
hidden_size  = data["hidden_size"]
output_size  = data["output_size"]
all_words    = data["all_words"]
tags         = data["tags"]
model_state  = data["model_state"]

model = NeuralNet(input_size, hidden_size, output_size).to(device)
model.load_state_dict(model_state)
model.eval()

# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def fuzzy_match_package_name(user_input: str, all_packages: list[str], threshold: float = 0.6) -> str | None:
    """
    Use difflib.SequenceMatcher to find the best package name match.

    Resilient to minor user typos and phrasing variations. Returns the closest
    match only if the similarity ratio exceeds the threshold; otherwise returns
    None to allow the learning loop to activate.

    Args:
        user_input:  The raw user input (lowercased for comparison).
        all_packages: List of available package names.
        threshold:   Minimum similarity ratio (0.0 to 1.0) required for a match.
                     Default 0.6 means 60% character sequence overlap.

    Returns:
        The best-matching package name, or None if no match exceeds threshold.
    """
    best_match: str | None = None
    best_ratio = 0.0

    for package in all_packages:
        ratio = SequenceMatcher(None, user_input.lower(), package.lower()).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_match = package

    return best_match if best_ratio >= threshold else None


def fetch_tour_packages(user_input: str = "") -> tuple[str | None, bool]:
    """
    Query the tour_packages table and return a granular, context-aware response.

    Architecture:
    1. **List-only mode**: If the user explicitly requests a list (e.g., "what
       packages", "list", "available") WITHOUT asking for a specific detail,
       return a bullet list of package names only.

    2. **Fuzzy package matching**: If a specific package is implied, use fuzzy
       matching (difflib) to locate the best candidate. If no fuzzy match is
       found above the similarity threshold, trigger the learning loop.

    3. **Granular detail modes** (once a package is matched):
       - **Price mode**: Return only the price.
       - **Duration mode**: Return only the duration.
       - **Full details mode** (default): Return all fields.

    Args:
        user_input: The raw user message, used for keyword extraction and
                    package name matching.

    Returns:
        A (response_text, matched) tuple where:
        - response_text: The formatted reply string, or None to signal learning
          loop activation.
        - matched: True if a package was found; False to trigger learning mode.
    """
    connection = None
    try:
        connection = sqlite3.connect(DB_PATH)
        cursor = connection.cursor()

        input_lower = user_input.lower()

        # ── Keyword definitions ─────────────────────────────────────────────
        PRICE_KEYWORDS    = ["price", "cost", "how much"]
        DURATION_KEYWORDS = ["duration", "how long", "days"]
        DETAIL_KEYWORDS   = ["details", "tell me about", "full"]
        LIST_KEYWORDS     = ["what packages", "list", "available", "options", "show me"]

        wants_price    = any(kw in input_lower for kw in PRICE_KEYWORDS)
        wants_duration = any(kw in input_lower for kw in DURATION_KEYWORDS)
        wants_details  = any(kw in input_lower for kw in DETAIL_KEYWORDS)
        wants_list     = any(kw in input_lower for kw in LIST_KEYWORDS)

        # ── Fetch all available packages from database ───────────────────────
        cursor.execute("SELECT package_name FROM tour_packages")
        all_names = [row[0] for row in cursor.fetchall()]

        if not all_names:
            return (
                "I'm sorry, I don't have any tour packages listed right now. "
                "Please check back later.",
                True,
            )

        # ── LIST-ONLY MODE ──────────────────────────────────────────────────
        # If the user explicitly asks for a list AND no specific detail keyword
        # is present, return the list of packages without matching a specific one.
        if wants_list and not wants_price and not wants_duration and not wants_details:
            lines = ["Here are our available Sri Lanka tour packages:\n"]
            for n in all_names:
                lines.append(f"  • {n}")
            lines.append("\nWould you like details, pricing, or duration for any of these?")
            return "\n".join(lines), True

        # ── FUZZY PACKAGE MATCHING ──────────────────────────────────────────
        # Try to match a specific package name using fuzzy matching.
        # If no match is found, trigger the learning loop (return None, False).
        matched_package = fuzzy_match_package_name(input_lower, all_names, threshold=0.6)

        if not matched_package:
            # No package identified in the user's input.
            # If they asked about tours but not a specific package, learn it.
            return None, False

        # ── SPECIFIC PACKAGE FOUND ──────────────────────────────────────────
        cursor.execute(
            "SELECT package_name, duration, price_usd, description "
            "FROM tour_packages WHERE package_name = ?",
            (matched_package,),
        )
        row = cursor.fetchone()

        if not row:
            # Fuzzy match found a name but the DB query failed (shouldn't happen).
            return None, False

        name, duration, price, description = row

        # ── GRANULAR RESPONSE ───────────────────────────────────────────────
        if wants_price:
            return f"The {name} package costs USD ${price:,.2f} per person.", True

        if wants_duration:
            return f"The {name} package lasts {duration}.", True

        if wants_details:
            response = (
                f"Here are the full details for the '{name}' package:\n"
                f"  • Duration    : {duration}\n"
                f"  • Price       : USD ${price:,.2f} per person\n"
                f"  • Description : {description}\n"
                f"Would you like to book this package or need anything else?"
            )
            return response, True

        # ── DEFAULT: Full details ───────────────────────────────────────────
        response = (
            f"Here are the details for the '{name}' package:\n"
            f"  • Duration    : {duration}\n"
            f"  • Price       : USD ${price:,.2f} per person\n"
            f"  • Description : {description}\n"
            f"Would you like to book this package or need anything else?"
        )
        return response, True

    except sqlite3.Error as db_error:
        print(f"[chat.py] Database error in fetch_tour_packages: {db_error}")
        return (
            "I'm having trouble retrieving tour information right now. "
            "Please try again in a moment.",
            True,   # DB error is not a 'missing package'; don't enter learning mode
        )

    finally:
        if connection:
            connection.close()


def save_learned_fact(question: str, answer: str) -> None:
    """
    Persist a newly learned Q&A pair into the `learned_facts` table.

    Args:
        question: The user's original question that the model could not answer.
        answer:   The user-supplied answer, which becomes the bot's new knowledge.
    """
    connection = None
    try:
        connection = sqlite3.connect(DB_PATH)
        cursor = connection.cursor()
        cursor.execute(
            "INSERT INTO learned_facts (user_question, bot_answer) VALUES (?, ?)",
            (question.strip(), answer.strip()),
        )
        connection.commit()
        print(f"[chat.py] Saved learned fact — Q: '{question}' | A: '{answer}'")
    except sqlite3.Error as db_error:
        print(f"[chat.py] Database error in save_learned_fact: {db_error}")
    finally:
        if connection:
            connection.close()


def lookup_learned_fact(question: str) -> str | None:
    """
    Search `learned_facts` for a previously learned answer that matches the
    user's question. Uses a combination of:
    - Keyword overlap heuristic (word-set intersection) for simple rephrasing.
    - Fuzzy matching (difflib) for typos and phrasing variations.

    This makes the bot resilient to slight variations in how users rephrase
    previously asked questions.

    Args:
        question: The raw user input to search against stored questions.

    Returns:
        The saved answer string if a match is found, otherwise None.
    """
    connection = None
    try:
        connection = sqlite3.connect(DB_PATH)
        cursor = connection.cursor()

        cursor.execute(
            "SELECT user_question, bot_answer FROM learned_facts"
        )
        rows = cursor.fetchall()

        if not rows:
            return None

        question_lower = question.lower()
        best_match_answer = None
        best_score = 0.0

        for stored_q, stored_a in rows:
            stored_q_lower = stored_q.lower()

            # --- Keyword overlap scoring ---
            stored_words = set(stored_q_lower.split())
            input_words  = set(question_lower.split())
            keyword_overlap = len(stored_words & input_words)

            # Require at least 2 words to overlap for keyword-based match.
            if keyword_overlap >= 2:
                # Score based on overlap ratio to the stored question
                score = keyword_overlap / len(stored_words) if stored_words else 0.0
                if score > best_score:
                    best_score = score
                    best_match_answer = stored_a
                continue

            # --- Fuzzy matching fallback ---
            # If keyword overlap isn't enough, check sequence similarity.
            fuzzy_score = SequenceMatcher(None, question_lower, stored_q_lower).ratio()
            if fuzzy_score > 0.75 and fuzzy_score > best_score:
                # 75% similarity indicates a likely rephrase or typo match.
                best_score = fuzzy_score
                best_match_answer = stored_a

        return best_match_answer

    except sqlite3.Error as db_error:
        print(f"[chat.py] Database error in lookup_learned_fact: {db_error}")
        return None
    finally:
        if connection:
            connection.close()


# ---------------------------------------------------------------------------
# Inference loop
# ---------------------------------------------------------------------------

bot_name = "Nexus"

# --- Self-Learning State ---
# is_learning  : True when the bot is waiting for the user to supply an answer.
# pending_question : The original user utterance that triggered learning mode.
is_learning      = False
pending_question = ""

print("Let's chat! (type 'quit' to exit)")

while True:
    sentence = input("You: ")
    if sentence == "quit":
        break

    # -----------------------------------------------------------------------
    # LEARNING MODE — Capture the answer on the very next user turn
    # -----------------------------------------------------------------------
    if is_learning:
        # --- Cancellation guard ------------------------------------------------
        # Only abort the learning loop if the user explicitly types a command
        # like "cancel", "stop", or "quit". Otherwise, treat the input as the
        # answer to be learned.
        CANCEL_COMMANDS = {"cancel", "stop", "quit", "nevermind", "never mind"}
        user_words = sentence.lower().split()
        is_cancellation = any(cmd in user_words for cmd in CANCEL_COMMANDS)

        if is_cancellation:
            is_learning      = False
            pending_question = ""
            print(f"{bot_name}: No problem! Let me try to help you with something else.")
            # Fall through to normal inference below (no `continue`)
        else:
            # The user's current input IS the answer to `pending_question`.
            save_learned_fact(pending_question, sentence)

            # Reset learning state
            is_learning      = False
            pending_question = ""

            print(f"{bot_name}: Thank you! I've updated my knowledge base.")
            continue   # Skip model inference for this turn
        # ----

    # -----------------------------------------------------------------------
    # LEARNED-FACTS LOOKUP — check DB before running the neural network
    # -----------------------------------------------------------------------
    learned_answer = lookup_learned_fact(sentence)
    if learned_answer:
        print(f"{bot_name}: {learned_answer}")
        continue   # Skip model inference — we already have a stored answer

    # -----------------------------------------------------------------------
    # NORMAL INFERENCE — Tokenise, vectorise, and run the model
    # -----------------------------------------------------------------------
    tokenised = tokenize(sentence)
    X = bag_of_words(tokenised, all_words)
    X = X.reshape(1, X.shape[0])
    X = torch.from_numpy(X)

    # Run the neural network
    output = model(X)
    _, predicted = torch.max(output, dim=1)
    tag = tags[predicted.item()]

    probs = torch.softmax(output, dim=1)
    prob  = probs[0][predicted.item()]

    # -----------------------------------------------------------------------
    # RESPONSE GENERATION
    # -----------------------------------------------------------------------
    if prob.item() > CONFIDENCE_THRESHOLD:

        # --------------------------------------------------------------------
        # DATABASE INTERCEPT
        # If the model predicts `inquire_packages`, bypass the JSON file
        # and fetch live data from chatbot_knowledge.db instead.
        # fetch_tour_packages returns a (response, matched) tuple.
        # When matched=False the requested package does not exist in the DB
        # and we must fall through to the learning loop (treated as low
        # confidence) rather than showing a misleading package list.
        # --------------------------------------------------------------------
        if tag == PACKAGES_INTENT_TAG:
            response, matched = fetch_tour_packages(sentence)

            if matched:
                # A valid response was built — display it and move on.
                print(f"{bot_name}: {response}")
            else:
                # The package the user mentioned is not in the database.
                # Treat this identically to a low-confidence prediction and
                # enter learning mode so the bot can acquire the knowledge.
                is_learning      = True
                pending_question = sentence
                print(
                    f"{bot_name}: I don't have information on that package yet. "
                    "Could you tell me about it so I can learn?"
                )

        # --------------------------------------------------------------------
        # STANDARD JSON RESPONSE
        # All other high-confidence intents are handled as before.
        # --------------------------------------------------------------------
        else:
            for intent in intents["intents"]:
                if tag == intent["tag"]:
                    print(f"{bot_name}: {random.choice(intent['responses'])}")

    else:
        # --------------------------------------------------------------------
        # LOW CONFIDENCE — Enter learning mode
        # The model is unsure; ask the user to teach the bot the right answer.
        # --------------------------------------------------------------------
        is_learning      = True
        pending_question = sentence

        print(
            f"{bot_name}: I don't have information on that yet. "
            "Could you tell me the answer so I can learn?"
        )
