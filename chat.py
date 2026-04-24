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
CONFIDENCE_THRESHOLD = 0.75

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

def fetch_tour_packages() -> str:
    """
    Open a connection to chatbot_knowledge.db, query all rows from the
    tour_packages table, and return a formatted, human-readable string.

    The connection is always closed in the `finally` block — even if an
    exception occurs — so we never leak file handles.

    Returns:
        A multi-line string listing every tour package, or a polite error
        message if the database cannot be reached or the table is empty.
    """
    connection = None
    try:
        connection = sqlite3.connect(DB_PATH)
        cursor = connection.cursor()

        cursor.execute(
            "SELECT package_name, duration, price_usd, description FROM tour_packages"
        )
        rows = cursor.fetchall()

        if not rows:
            return (
                "I'm sorry, I don't have any tour packages listed right now. "
                "Please check back later or contact our team directly."
            )

        # Build a readable, numbered list of packages
        lines = ["Here are our available Sri Lanka tour packages:\n"]
        for index, (name, duration, price, description) in enumerate(rows, start=1):
            lines.append(
                f"  {index}. {name}\n"
                f"     Duration : {duration}\n"
                f"     Price    : USD ${price:,.2f} per person\n"
                f"     Details  : {description}\n"
            )

        lines.append("Would you like more details on any of these packages?")
        return "\n".join(lines)

    except sqlite3.Error as db_error:
        # Log to console for debugging; return a safe message to the user.
        print(f"[chat.py] Database error in fetch_tour_packages: {db_error}")
        return (
            "I'm having trouble retrieving tour information right now. "
            "Please try again in a moment."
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
        # The user's current input IS the answer to `pending_question`.
        save_learned_fact(pending_question, sentence)

        # Reset learning state
        is_learning      = False
        pending_question = ""

        print(f"{bot_name}: Thank you! I have updated my knowledge base.")
        continue   # Skip model inference for this turn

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
        # --------------------------------------------------------------------
        if tag == PACKAGES_INTENT_TAG:
            response = fetch_tour_packages()
            print(f"{bot_name}: {response}")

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
