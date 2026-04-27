"""
chat.py — Nexus Tourism Chatbot  (Enhanced)
============================================
3-Tier Architecture:
  Tier 1 — Natural Language Interface  : Console I/O (this file)
  Tier 2 — Inference Engine            : PyTorch neural net + rule-based NLP
  Tier 3 — Knowledge Base              : SQLite (chatbot_knowledge.db)

Enhancements over the original:
  • Lemmatization-aware intent matching using NLTK WordNetLemmatizer
  • Tiered confidence: HIGH (>= 0.85) / MEDIUM (>= 0.60) / LOW (< 0.60)
  • Medium-confidence triggers a clarification rather than blind learning
  • Learned-facts lookup runs BEFORE neural net inference (DB-first priority)
  • Package queries support partial / keyword matching (e.g. "cultural" → Cultural Triangle Explorer)
  • Improved fuzzy matching with combined keyword-overlap + SequenceMatcher scoring
  • Learning-mode confirmation echoes the stored fact back to the user
  • Graceful error handling on model/DB load with informative messages
  • All state is module-level for clarity; no global keyword needed in functions

Dependencies (minimum versions):
  nltk   >= 3.9
  numpy  >= 2.2
  torch  >= 2.7
"""

import random
import json
import sqlite3
import os
import sys

import torch
import nltk
from difflib import SequenceMatcher
from nltk.stem import WordNetLemmatizer

# ---------------------------------------------------------------------------
# NLTK resource bootstrap
# Download required corpora quietly on first run; no-ops if already present.
# ---------------------------------------------------------------------------
for _resource in ("punkt", "wordnet", "omw-1.4", "punkt_tab"):
    try:
        nltk.data.find(f"tokenizers/{_resource}" if _resource.startswith("punkt") else f"corpora/{_resource}")
    except LookupError:
        nltk.download(_resource, quiet=True)

# Local project utilities (must live alongside this file)
try:
    from model import NeuralNet
    from nltk_utils import bag_of_words, tokenize
except ImportError as _e:
    sys.exit(
        f"[chat.py] ERROR: Could not import local modules — {_e}\n"
        "Make sure model.py and nltk_utils.py are in the same directory."
    )

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "database/chatbot_knowledge.db")
INTENTS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "intents.json")
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data.pth")

PACKAGES_INTENT_TAG = "tour_packages"

# Confidence thresholds — tuned for a small intents.json vocabulary
CONFIDENCE_HIGH   = 0.85   # Respond directly from intents / DB
CONFIDENCE_MEDIUM = 0.60   # Ask for clarification before answering
# Below CONFIDENCE_MEDIUM → enter learning mode

FUZZY_PACKAGE_THRESHOLD = 0.55   # Lower than original to catch keyword-only input
FUZZY_FACT_THRESHOLD    = 0.72   # Minimum similarity for learned-fact retrieval

BOT_NAME = "Nexus"

CANCEL_COMMANDS = frozenset({"cancel", "stop", "quit", "exit", "nevermind", "never mind", "skip"})

# ---------------------------------------------------------------------------
# NLP helpers
# ---------------------------------------------------------------------------

_lemmatizer = WordNetLemmatizer()


def lemmatize_sentence(sentence: str) -> list[str]:
    """
    Tokenise and lemmatize a sentence using NLTK.

    Lemmatization reduces inflected words to their base form
    (e.g. "running" → "run", "packages" → "package"), improving
    intent matching when the user's phrasing differs slightly
    from the training patterns.

    Args:
        sentence: Raw user input string.

    Returns:
        List of lowercase lemmatized tokens.
    """
    tokens = nltk.word_tokenize(sentence.lower())
    return [_lemmatizer.lemmatize(t) for t in tokens]


def lemmatized_bag_of_words(sentence: str, all_words: list[str]) -> "numpy.ndarray":
    """
    Build a bag-of-words vector using lemmatized tokens.

    This wraps the project's existing bag_of_words() from nltk_utils,
    but passes lemmatized tokens instead of raw ones so the neural net
    sees the same word forms it was trained on.

    Args:
        sentence:  Raw user input.
        all_words: Vocabulary list from the trained model.

    Returns:
        NumPy float32 array of shape (len(all_words),).
    """
    # Use the project tokenizer first, then lemmatize
    tokens = tokenize(sentence)
    lemmatized = [_lemmatizer.lemmatize(t.lower()) for t in tokens]
    return bag_of_words(lemmatized, all_words)


# ---------------------------------------------------------------------------
# Model loading
# ---------------------------------------------------------------------------

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Load intents
try:
    with open(INTENTS_PATH, "r", encoding="utf-8") as _f:
        intents = json.load(_f)
except FileNotFoundError:
    sys.exit(f"[chat.py] ERROR: intents.json not found at {INTENTS_PATH}")

# Load trained model checkpoint
try:
    _data = torch.load(MODEL_PATH, weights_only=False, map_location=device)
except FileNotFoundError:
    sys.exit(
        f"[chat.py] ERROR: Model file 'data.pth' not found at {MODEL_PATH}.\n"
        "Run train.py first to generate the model."
    )

input_size  = _data["input_size"]
hidden_size = _data["hidden_size"]
output_size = _data["output_size"]
all_words   = _data["all_words"]
tags        = _data["tags"]

model = NeuralNet(input_size, hidden_size, output_size).to(device)
model.load_state_dict(_data["model_state"])
model.eval()

# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

def _get_connection() -> sqlite3.Connection:
    """Open and return a SQLite connection with row factory set."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def fuzzy_score(a: str, b: str) -> float:
    """Combined keyword-overlap + sequence-similarity score between two strings."""
    a_lower, b_lower = a.lower(), b.lower()

    # Keyword overlap component (Jaccard-style)
    words_a = set(a_lower.split())
    words_b = set(b_lower.split())
    if words_a and words_b:
        overlap = len(words_a & words_b) / max(len(words_a), len(words_b))
    else:
        overlap = 0.0

    # Sequence similarity component
    seq_sim = SequenceMatcher(None, a_lower, b_lower).ratio()

    # Weighted combination: keyword overlap is more robust for short queries
    return 0.55 * overlap + 0.45 * seq_sim


def fuzzy_match_package(user_input: str, package_names: list[str], threshold: float = FUZZY_PACKAGE_THRESHOLD) -> str | None:
    """
    Find the best-matching tour package name for a user query.

    Uses a combined keyword-overlap + sequence-similarity score that is
    more resilient to partial queries (e.g. "cultural" matching
    "Cultural Triangle Explorer") than pure sequence matching.

    Also checks whether any individual word in the user input is a
    substring of a package name, which handles short keyword queries.

    Args:
        user_input:    Lowercased user message.
        package_names: List of package names from the database.
        threshold:     Minimum score (0–1) for a match to be accepted.

    Returns:
        Best-matching package name, or None if no match exceeds threshold.
    """
    best_name  = None
    best_score = 0.0

    input_lower = user_input.lower()
    input_words = [w for w in input_lower.split() if len(w) > 3]  # ignore stop words

    for name in package_names:
        name_lower = name.lower()

        score = fuzzy_score(input_lower, name_lower)

        # Bonus: any meaningful input word is a substring of the package name
        for word in input_words:
            if word in name_lower:
                score = min(1.0, score + 0.20)
                break

        if score > best_score:
            best_score = score
            best_name  = name

    return best_name if best_score >= threshold else None


def fetch_tour_packages(user_input: str = "") -> tuple[str | None, bool]:
    """
    Query tour_packages and return a context-aware, granular response.

    Response modes (selected by keyword detection):
      • LIST mode   — user wants all packages listed
      • PRICE mode  — user wants the cost of a specific package
      • DURATION mode — user wants how long a package is
      • DETAILS mode — user wants full information
      • DEFAULT     — full details (fallback when package is named but no detail keyword)

    Returns:
        (response_text, success):
          response_text  — formatted reply, or None to trigger learning mode
          success        — False signals the calling loop to enter learning mode
    """
    conn = None
    try:
        conn = _get_connection()
        cur  = conn.cursor()

        input_lower = user_input.lower()

        # ── Keyword flags ────────────────────────────────────────────────────
        PRICE_KW    = ["price", "cost", "how much", "fee", "rate", "usd", "$"]
        DURATION_KW = ["duration", "how long", "days", "nights", "length", "long"]
        DETAILS_KW  = ["details", "tell me about", "full", "describe", "info", "information"]
        LIST_KW     = ["what packages", "list", "available", "options", "show", "all tours",
                       "what tours", "packages do you have", "what trips"]

        wants_price    = any(kw in input_lower for kw in PRICE_KW)
        wants_duration = any(kw in input_lower for kw in DURATION_KW)
        wants_details  = any(kw in input_lower for kw in DETAILS_KW)
        wants_list     = any(kw in input_lower for kw in LIST_KW)

        # ── Fetch all package names ──────────────────────────────────────────
        cur.execute("SELECT package_name FROM tour_packages")
        all_names = [row["package_name"] for row in cur.fetchall()]

        if not all_names:
            return (
                "I'm sorry — there are no tour packages in the system right now. "
                "Please check back soon!",
                True,
            )

        # ── LIST MODE ────────────────────────────────────────────────────────
        if wants_list and not wants_price and not wants_duration and not wants_details:
            lines = ["Here are our available Sri Lanka tour packages:\n"]
            for name in all_names:
                lines.append(f"  • {name}")
            lines.append(
                "\nAsk me for the price, duration, or full details of any package!"
            )
            return "\n".join(lines), True

        # ── FUZZY PACKAGE MATCHING ───────────────────────────────────────────
        matched_name = fuzzy_match_package(input_lower, all_names)

        if not matched_name:
            # No specific package identified — enter learning mode
            return None, False

        # ── Fetch full row for matched package ───────────────────────────────
        cur.execute(
            "SELECT package_name, duration, price_per_person, brief_description "
            "FROM tour_packages WHERE package_name = ?",
            (matched_name,),
        )
        row = cur.fetchone()

        if not row:
            return None, False

        name        = row["package_name"]
        duration    = row["duration"]
        price       = row["price_per_person"]
        description = row["brief_description"]

        # ── Granular responses ───────────────────────────────────────────────
        if wants_price and not wants_duration:
            return f"The **{name}** package is priced at LKR {price:,.2f} per person.", True

        if wants_duration and not wants_price:
            return f"The **{name}** package lasts {duration}.", True

        # Full / default response
        response = (
            f"Here are the details for '{name}':\n"
            f"  • Duration    : {duration}\n"
            f"  • Price       : LKR {price:,.2f} per person\n"
            f"  • Description : {description}\n\n"
            f"Would you like to book this package, or can I help with anything else?"
        )
        return response, True

    except sqlite3.Error as err:
        print(f"[chat.py] DB error in fetch_tour_packages: {err}")
        return (
            "I'm having trouble fetching tour data right now. Please try again shortly.",
            True,
        )
    finally:
        if conn:
            conn.close()


def save_learned_fact(question: str, answer: str) -> None:
    """
    Persist a new Q&A pair into the learned_facts table.

    Prevents exact-duplicate questions by checking before inserting,
    so repeated teaching doesn't bloat the database.

    Args:
        question: The user's original utterance that the bot couldn't answer.
        answer:   The user-provided answer that will become the bot's response.
    """
    conn = None
    try:
        conn = _get_connection()
        cur  = conn.cursor()

        # Idempotency guard — skip if this exact question is already stored
        cur.execute(
            "SELECT id FROM learned_facts WHERE LOWER(user_question) = LOWER(?)",
            (question.strip(),),
        )
        if cur.fetchone():
            # Update the answer instead of inserting a duplicate
            cur.execute(
                "UPDATE learned_facts SET bot_answer = ? WHERE LOWER(user_question) = LOWER(?)",
                (answer.strip(), question.strip()),
            )
            print(f"[chat.py] Updated existing fact — Q: '{question}'")
        else:
            cur.execute(
                "INSERT INTO learned_facts (user_question, bot_answer) VALUES (?, ?)",
                (question.strip(), answer.strip()),
            )
            print(f"[chat.py] Saved new fact — Q: '{question}' | A: '{answer}'")

        conn.commit()

    except sqlite3.Error as err:
        print(f"[chat.py] DB error in save_learned_fact: {err}")
    finally:
        if conn:
            conn.close()


def lookup_learned_fact(question: str) -> str | None:
    """
    Search learned_facts for a previously stored answer that matches
    the user's question, using a combined keyword-overlap and fuzzy score.

    Two-stage approach:
      1. Keyword overlap (word-set intersection) — fast, handles rephrasing.
      2. SequenceMatcher fallback — catches near-identical sentences with typos.

    Args:
        question: Raw user input to match against stored questions.

    Returns:
        The best matching answer string, or None if nothing exceeds the threshold.
    """
    conn = None
    try:
        conn = _get_connection()
        cur  = conn.cursor()

        cur.execute("SELECT user_question, bot_answer FROM learned_facts")
        rows = cur.fetchall()

        if not rows:
            return None

        best_answer = None
        best_score  = 0.0

        for row in rows:
            stored_q = row["user_question"]
            stored_a = row["bot_answer"]

            score = fuzzy_score(question, stored_q)

            if score > best_score:
                best_score  = score
                best_answer = stored_a

        return best_answer if best_score >= FUZZY_FACT_THRESHOLD else None

    except sqlite3.Error as err:
        print(f"[chat.py] DB error in lookup_learned_fact: {err}")
        return None
    finally:
        if conn:
            conn.close()


# ---------------------------------------------------------------------------
# Inference helper
# ---------------------------------------------------------------------------

def run_model(sentence: str) -> tuple[str, float]:
    """
    Tokenise, vectorise (lemmatized BoW), and run the neural net.

    Args:
        sentence: Raw user input string.

    Returns:
        (predicted_tag, confidence_probability) tuple.
    """
    import numpy as np  # local import keeps top-level imports minimal

    X = lemmatized_bag_of_words(sentence, all_words)
    X = torch.from_numpy(X.reshape(1, -1)).float().to(device)

    with torch.no_grad():
        output = model(X)
        probs  = torch.softmax(output, dim=1)
        conf, predicted = torch.max(probs, dim=1)

    tag  = tags[predicted.item()]
    prob = conf.item()
    return tag, prob


# ---------------------------------------------------------------------------
# Main chat loop
# ---------------------------------------------------------------------------

def main() -> None:
    """
    Primary conversation loop for the Nexus chatbot.

    State machine:
      NORMAL     → run model, check learned facts, respond
      LEARNING   → capture next user turn as the answer to a pending question
      CLARIFYING → (medium confidence) confirm intent before responding
    """
    print(f"\n{'='*55}")
    print(f"  {BOT_NAME} — Sri Lanka Tourism Assistant")
    print(f"  Type 'quit' or 'exit' to end the session.")
    print(f"{'='*55}\n")

    # --- Conversation state ---
    is_learning      : bool = False
    pending_question : str  = ""
    is_clarifying    : bool = False
    clarify_tag      : str  = ""
    clarify_sentence : str  = ""

    while True:
        try:
            sentence = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{BOT_NAME}: Goodbye! Have a wonderful trip. 🌴")
            break

        if not sentence:
            continue

        if sentence.lower() in {"quit", "exit", "bye", "goodbye"}:
            print(f"{BOT_NAME}: Goodbye! Hope to see you again soon. 🌴")
            break

        # ===================================================================
        # STATE: CLARIFICATION — user is confirming a medium-confidence guess
        # ===================================================================
        if is_clarifying:
            positive = any(w in sentence.lower() for w in ["yes", "yeah", "yep", "correct", "right", "sure", "ok"])
            negative = any(w in sentence.lower() for w in ["no", "nope", "not", "wrong", "incorrect"])

            if positive:
                # Treat the original sentence as a confirmed high-confidence hit
                is_clarifying = False
                # Re-run response generation for the confirmed tag
                if clarify_tag == PACKAGES_INTENT_TAG:
                    response, matched = fetch_tour_packages(clarify_sentence)
                    if matched and response:
                        print(f"{BOT_NAME}: {response}")
                    else:
                        is_learning      = True
                        pending_question = clarify_sentence
                        print(
                            f"{BOT_NAME}: I don't have information on that package yet. "
                            "Could you tell me about it so I can learn?"
                        )
                else:
                    for intent in intents["intents"]:
                        if intent["tag"] == clarify_tag:
                            print(f"{BOT_NAME}: {random.choice(intent['responses'])}")
                            break
            elif negative:
                is_clarifying    = False
                clarify_tag      = ""
                clarify_sentence = ""
                print(f"{BOT_NAME}: Sorry about that! Could you rephrase your question?")
            else:
                # Unclear confirmation — re-ask
                print(f"{BOT_NAME}: I'm not sure if I understood. Did you mean something about '{clarify_tag.replace('_', ' ')}'? (yes/no)")
            continue

        # ===================================================================
        # STATE: LEARNING — capture user's answer to an unknown question
        # ===================================================================
        if is_learning:
            user_words     = set(sentence.lower().split())
            is_cancellation = bool(user_words & CANCEL_COMMANDS)

            if is_cancellation:
                is_learning      = False
                pending_question = ""
                print(f"{BOT_NAME}: No problem! Feel free to ask me anything else.")
                # Do NOT continue — fall through to normal inference below
            else:
                # Save and confirm
                save_learned_fact(pending_question, sentence)
                print(
                    f"{BOT_NAME}: Got it! I've learned:\n"
                    f"  Q: {pending_question}\n"
                    f"  A: {sentence}\n"
                    f"I'll remember that for next time. 😊"
                )
                is_learning      = False
                pending_question = ""
                continue

        # ===================================================================
        # LEARNED-FACTS LOOKUP — DB-first, before hitting the neural net
        # ===================================================================
        learned_answer = lookup_learned_fact(sentence)
        if learned_answer:
            print(f"{BOT_NAME}: {learned_answer}")
            continue

        # ===================================================================
        # NEURAL NET INFERENCE
        # ===================================================================
        tag, prob = run_model(sentence)

        # ── HIGH CONFIDENCE ──────────────────────────────────────────────────
        if prob >= CONFIDENCE_HIGH:

            # Database intercept for tour packages
            if tag == PACKAGES_INTENT_TAG:
                response, matched = fetch_tour_packages(sentence)

                if matched and response:
                    print(f"{BOT_NAME}: {response}")
                else:
                    is_learning      = True
                    pending_question = sentence
                    print(
                        f"{BOT_NAME}: I don't have information on that specific package. "
                        "Could you tell me about it so I can add it to my knowledge base?"
                    )

            # Standard intents response
            else:
                for intent in intents["intents"]:
                    if intent["tag"] == tag:
                        print(f"{BOT_NAME}: {random.choice(intent['responses'])}")
                        break

        # ── MEDIUM CONFIDENCE — ask for clarification ────────────────────────
        elif prob >= CONFIDENCE_MEDIUM:
            friendly_tag = tag.replace("_", " ")
            print(
                f"{BOT_NAME}: I think you're asking about '{friendly_tag}' — "
                f"is that correct? (yes/no)"
            )
            is_clarifying    = True
            clarify_tag      = tag
            clarify_sentence = sentence

        # ── LOW CONFIDENCE — enter learning mode ─────────────────────────────
        else:
            is_learning      = True
            pending_question = sentence
            print(
                f"{BOT_NAME}: I'm not sure how to answer that yet. "
                "Could you tell me the correct answer so I can learn?"
            )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    main()