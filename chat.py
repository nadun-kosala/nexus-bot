"""
chat.py — Nexus Chatbot Inference Engine
=========================================
Loads the trained PyTorch model, classifies user input, and generates a
response. For the `inquire_packages` intent the response is fetched live
from the SQLite Knowledge Base (chatbot_knowledge.db) rather than from the
static intents.json file, fulfilling the persistent-storage requirement.

Self-Learning Loop
------------------
When the model's softmax confidence falls below CONFIDENCE_THRESHOLD the bot
enters "learning mode":
  1. It stores the user's original question in `pending_question`.
  2. On the next turn it captures the user's reply as the answer, inserts the
     Q&A pair into the `learned_facts` table, and exits learning mode.
  3. Before every normal inference the bot first checks `learned_facts` for a
     fuzzy match so it can answer questions it has already been taught.
"""

import random
import json
import sqlite3
import os
import torch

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
CONFIDENCE_THRESHOLD = 0.85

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

def fetch_tour_packages(user_input: str = "") -> tuple[str | None, bool]:
    """
    Query the tour_packages table and return a granular, context-aware response.

    The function distinguishes four query modes based on keyword analysis:

    1. **List-only** – No recognisable package name found AND no specific detail
       keyword → return a bullet list of package names only (no prices/durations).
       This happens when the user asks something like "What packages do you have?".

    2. **Price** – Input contains "price", "cost", or "how much" → return only
       the price for the matched package.

    3. **Duration** – Input contains "duration", "how long", or "days" → return
       only the duration for the matched package.

    4. **Full details** – Input contains "details", "tell me about", or "full" →
       return all fields for the matched package.

    If the user's input implies a specific package (contains a partial name match)
    but NO package is found in the database the function returns ``(None, False)``.
    The caller must treat this as a fallback signal and trigger the learning loop.

    The connection is always closed in the ``finally`` block — even if an
    exception occurs — so we never leak file handles.

    Args:
        user_input: The raw user message, used for keyword extraction.

    Returns:
        A ``(response_text, matched)`` tuple where:
        - ``response_text`` is the formatted string to display (or ``None`` on
          fallback).
        - ``matched`` is ``True`` when a package was successfully identified and
          ``False`` when the bot should fall back to the learning loop.
    """
    connection = None
    try:
        connection = sqlite3.connect(DB_PATH)
        cursor = connection.cursor()

        input_lower = user_input.lower()

        # ── Detail-type keywords ────────────────────────────────────────────────
        PRICE_KEYWORDS    = ["price", "cost", "how much"]
        DURATION_KEYWORDS = ["duration", "how long", "days"]
        DETAIL_KEYWORDS   = ["details", "tell me about", "full"]

        wants_price    = any(kw in input_lower for kw in PRICE_KEYWORDS)
        wants_duration = any(kw in input_lower for kw in DURATION_KEYWORDS)
        wants_details  = any(kw in input_lower for kw in DETAIL_KEYWORDS)

        # ── Package-name extraction ─────────────────────────────────────────────
        cursor.execute("SELECT package_name FROM tour_packages")
        all_names = [row[0] for row in cursor.fetchall()]

        matched_keyword = None
        for name in all_names:
            name_lower = name.lower()
            # Try full name first, then each significant word
            if name_lower in input_lower:
                matched_keyword = name
                break
            for word in name_lower.split():
                if len(word) > 3 and word in input_lower:  # skip short stop-words
                    matched_keyword = name
                    break
            if matched_keyword:
                break

        # ── LIST-ONLY mode ──────────────────────────────────────────────────────
        # The user is asking about packages in general (no specific name, no
        # specific detail type).  Return only a bullet list of package names.
        if not matched_keyword and not wants_price and not wants_duration and not wants_details:
            if not all_names:
                return (
                    "I'm sorry, I don't have any tour packages listed right now. "
                    "Please check back later or contact our team directly.",
                    True,
                )
            lines = ["Here are our available Sri Lanka tour packages:\n"]
            for name in all_names:
                lines.append(f"  • {name}")
            lines.append("\nWould you like details, pricing, or duration for any of these?")
            return "\n".join(lines), True

        # ── SPECIFIC PACKAGE mode ───────────────────────────────────────────────
        # The user asked about a specific detail OR a specific package name.
        # If we cannot locate any matching package → fallback sentinel.
        if not matched_keyword:
            # A detail keyword was used but no package name recognised → fallback
            return None, False

        cursor.execute(
            "SELECT package_name, duration, price_usd, description "
            "FROM tour_packages WHERE package_name LIKE ?",
            (f"%{matched_keyword}%",),
        )
        row = cursor.fetchone()

        if not row:
            # Package keyword matched a name in memory but no DB row found → fallback
            return None, False

        name, duration, price, description = row

        # Return ONLY the requested detail ──────────────────────────────────────
        if wants_price:
            return f"The {name} package costs ${price:,.2f} per person.", True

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

        # Fallback within matched-package: return full details by default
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
    user's question.  Uses a simple case-insensitive substring search so the
    bot can handle slight rephrasing without a full fuzzy-match library.

    Args:
        question: The raw user input to search against stored questions.

    Returns:
        The saved answer string if a match is found, otherwise None.
    """
    connection = None
    try:
        connection = sqlite3.connect(DB_PATH)
        cursor = connection.cursor()
        # Search for rows where the stored question contains every word
        # from the user's input (simple keyword overlap heuristic).
        cursor.execute(
            "SELECT user_question, bot_answer FROM learned_facts"
        )
        rows = cursor.fetchall()

        if not rows:
            return None

        question_lower = question.lower()
        best_match_answer = None
        best_overlap = 0

        for stored_q, stored_a in rows:
            stored_words = set(stored_q.lower().split())
            input_words  = set(question_lower.split())
            overlap = len(stored_words & input_words)
            # Require at least 2 words to overlap (or full single-word match)
            if overlap > best_overlap and (overlap >= 2 or stored_q.lower() == question_lower):
                best_overlap = overlap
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
        # --- Cancellation / validation guard ------------------------------------
        # If the user's reply looks like a question or a cancellation command,
        # abort learning mode and treat the input as a brand-new message.
        cancel_words = {"cancel", "nevermind", "never mind", "stop"}
        is_cancellation = (
            "?" in sentence
            or any(word in sentence.lower().split() for word in cancel_words)
        )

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

            print(f"{bot_name}: Thank you! I have updated my knowledge base.")
            continue   # Skip model inference for this turn
        # ------------------------------------------------------------------------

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
