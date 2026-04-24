"""
chat.py — Nexus Chatbot Inference Engine
=========================================
Loads the trained PyTorch model, classifies user input, and generates a
response. For the `inquire_packages` intent the response is fetched live
from the SQLite Knowledge Base (chatbot_knowledge.db) rather than from the
static intents.json file, fulfilling the persistent-storage requirement.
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
# Database helper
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

# ---------------------------------------------------------------------------
# Inference loop
# ---------------------------------------------------------------------------

bot_name = "Nexus"
print("Let's chat! (type 'quit' to exit)")

while True:
    sentence = input("You: ")
    if sentence == "quit":
        break

    # --- Tokenise and vectorise the input ---
    tokenised = tokenize(sentence)
    X = bag_of_words(tokenised, all_words)
    X = X.reshape(1, X.shape[0])
    X = torch.from_numpy(X)

    # --- Run the neural network ---
    output = model(X)
    _, predicted = torch.max(output, dim=1)
    tag = tags[predicted.item()]

    probs = torch.softmax(output, dim=1)
    prob  = probs[0][predicted.item()]

    # --- Generate response ---
    if prob.item() > 0.75:

        # ----------------------------------------------------------------
        # DATABASE INTERCEPT
        # If the model predicts `inquire_packages`, bypass the JSON file
        # and fetch live data from chatbot_knowledge.db instead.
        # ----------------------------------------------------------------
        if tag == PACKAGES_INTENT_TAG:
            response = fetch_tour_packages()
            print(f"{bot_name}: {response}")

        # ----------------------------------------------------------------
        # STANDARD JSON RESPONSE
        # All other high-confidence intents are handled as before.
        # ----------------------------------------------------------------
        else:
            for intent in intents["intents"]:
                if tag == intent["tag"]:
                    print(f"{bot_name}: {random.choice(intent['responses'])}")

    else:
        print(f"{bot_name}: I do not understand...")
