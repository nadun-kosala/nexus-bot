"""
db_setup.py — Nexus Chatbot Knowledge Base Initialiser
=======================================================
This script sets up the persistent SQLite database (chatbot_knowledge.db)
that serves as the Knowledge Base for the Nexus chatbot.

Tables created:
  • tour_packages  — static business data about Sri Lanka tour packages
  • learned_facts  — stores Q&A pairs that the bot learns from users at runtime

Run once (or any number of times safely) before starting the chatbot:
    python db_setup.py
"""

import sqlite3
import os

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# The .db file will be created in the same directory as this script,
# keeping it alongside data.pth and intents.json for consistency.
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chatbot_knowledge.db")


# ---------------------------------------------------------------------------
# Schema creation
# ---------------------------------------------------------------------------

def create_tables(cursor: sqlite3.Cursor) -> None:
    """Create all required tables if they do not already exist."""

    # ------------------------------------------------------------------
    # Table 1: tour_packages
    # Holds curated, static information about travel packages offered.
    # This data is queried by the chatbot when a user asks about tours.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tour_packages (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            package_name TEXT    NOT NULL,
            duration     TEXT    NOT NULL,
            price_usd    REAL    NOT NULL,
            description  TEXT    NOT NULL
        )
    """)

    # ------------------------------------------------------------------
    # Table 2: learned_facts
    # Stores novel Q&A pairs that the bot picks up from conversations.
    # This fulfils the "machine learning / adaptive knowledge" requirement:
    # when the model is uncertain, the bot can save a user-confirmed answer
    # here and retrieve it in future turns before falling back to the neural
    # network, making the knowledge base truly persistent and growing.
    # ------------------------------------------------------------------
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS learned_facts (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_question TEXT    NOT NULL,
            bot_answer    TEXT    NOT NULL
        )
    """)

    print("[db_setup] Tables verified / created successfully.")


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

# Realistic Sri Lanka tour packages used as the initial seed data.
SEED_PACKAGES = [
    (
        "Cultural Triangle Explorer",
        "7 days / 6 nights",
        499.00,
        (
            "Discover Sri Lanka's ancient heartland. This package covers the rock fortress "
            "of Sigiriya, the cave temples of Dambulla, the sacred city of Anuradhapura, "
            "and the royal ruins of Polonnaruwa. Includes guided tours, accommodation in "
            "boutique heritage hotels, and daily breakfast."
        ),
    ),
    (
        "South Coast Beach Retreat",
        "5 days / 4 nights",
        379.00,
        (
            "Relax along Sri Lanka's sun-drenched southern coastline. Visit the colonial "
            "fort city of Galle, enjoy whale-watching off Mirissa, and unwind on the golden "
            "sands of Unawatuna and Tangalle. Package includes beachfront resort stay, "
            "snorkelling gear rental, and a sunset boat cruise."
        ),
    ),
    (
        "Hill Country Tea Estate Journey",
        "4 days / 3 nights",
        289.00,
        (
            "Journey through mist-covered mountains and rolling tea estates in Nuwara Eliya "
            "and Ella. Ride the iconic Kandy-to-Ella train, tour a working tea factory, hike "
            "to Little Adam's Peak, and visit the nine-arch Demodara Bridge. Includes "
            "colonial bungalow accommodation and all transfers."
        ),
    ),
    (
        "Wildlife & Wilderness Safari",
        "6 days / 5 nights",
        549.00,
        (
            "Experience Sri Lanka's extraordinary wildlife. Game drives in Yala National Park "
            "for leopards and elephants, bird-watching in Bundala, and an elephant gathering "
            "visit at Minneriya. Includes eco-lodge stays, an experienced naturalist guide, "
            "all park entrance fees, and safari jeep hire."
        ),
    ),
]


def seed_tour_packages(cursor: sqlite3.Cursor) -> None:
    """
    Populate tour_packages with initial data ONLY if the table is empty.
    This guard prevents duplicate rows on repeated runs of this script.
    """
    cursor.execute("SELECT COUNT(*) FROM tour_packages")
    count = cursor.fetchone()[0]

    if count > 0:
        print(f"[db_setup] tour_packages already has {count} row(s) — skipping seed.")
        return

    cursor.executemany(
        """
        INSERT INTO tour_packages (package_name, duration, price_usd, description)
        VALUES (?, ?, ?, ?)
        """,
        SEED_PACKAGES,
    )
    print(f"[db_setup] Seeded {len(SEED_PACKAGES)} tour packages into tour_packages.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def initialise_database() -> None:
    """
    Main function: open (or create) the SQLite database, create tables,
    and seed initial data. Safe to call multiple times.
    """
    print(f"[db_setup] Connecting to database at: {DB_PATH}")

    # sqlite3.connect() creates the .db file automatically if it doesn't exist.
    connection = sqlite3.connect(DB_PATH)

    try:
        cursor = connection.cursor()

        # Create schema
        create_tables(cursor)

        # Insert seed rows (idempotent)
        seed_tour_packages(cursor)

        # Persist all changes
        connection.commit()
        print("[db_setup] Database initialised successfully. ✓")

    except sqlite3.Error as e:
        print(f"[db_setup] Database error: {e}")
        connection.rollback()
        raise

    finally:
        connection.close()
        print(f"[db_setup] Connection closed. File: chatbot_knowledge.db")


if __name__ == "__main__":
    initialise_database()
