from __future__ import annotations

import os
import sqlite3

_HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(_HERE, "chatbot_knowledge.db")


def get_connection() -> sqlite3.Connection:
    """Open a SQLite connection with Row factory enabled."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def all_package_names() -> list[str]:
    """Fetch all package names from the DB (used for fuzzy matching)."""
    try:
        with get_connection() as con:
            rows = con.execute("SELECT package_name FROM tour_packages").fetchall()
        return [r["package_name"] for r in rows]
    except sqlite3.Error:
        return []


def get_random_package_names(count: int = 2) -> list[str]:
    """Fetch random package names from the DB."""
    try:
        with get_connection() as con:
            rows = con.execute(
                "SELECT package_name FROM tour_packages ORDER BY RANDOM() LIMIT ?", 
                (count,)
            ).fetchall()
        return [r["package_name"] for r in rows]
    except sqlite3.Error as e:
        print(f"[db_queries] get_random_package_names error: {e}")
        return []


def fetch_tour_packages() -> dict:
    """Return a structured dict of all packages for rich UI rendering."""
    try:
        with get_connection() as con:
            rows = con.execute(
                "SELECT package_name, category, duration, price_per_person "
                "FROM tour_packages ORDER BY category"
            ).fetchall()
        if not rows:
            return {"type": "text", "message": "I'm sorry, there are no tour packages available at the moment."}
        packages = [
            {
                "name": r["package_name"],
                "category": r["category"],
                "duration": r["duration"],
                "price": f"{r['price_per_person']:,.2f}",
            }
            for r in rows
        ]
        return {
            "type": "package_list",
            "message": "Here are our available Sri Lanka tour packages:",
            "data": packages,
        }
    except sqlite3.Error as e:
        return {"type": "text", "message": f"I had trouble fetching tour packages ({e}). Please try again."}


def fetch_package_detail(name: str, user_input: str) -> str:
    """
    Return a context-aware response for a specific package.

    Handles price, duration, and full-detail modes.
    Itinerary and limitations are handled by their dedicated functions
    so the intent routing is clean and predictable.
    Internal DB IDs are never exposed to the user.
    """
    il = user_input.lower()

    wants_price = any(k in il for k in ["price", "cost", "how much", "fee", "rate", "lkr"])
    wants_duration = any(k in il for k in ["duration", "how long", "days", "nights", "length"])

    try:
        with get_connection() as con:
            pkg = con.execute(
                "SELECT id, package_name, duration, price_per_person, "
                "brief_description, category "
                "FROM tour_packages WHERE package_name = ?",
                (name,),
            ).fetchone()

        if not pkg:
            return (
                f"I couldn't find details for '{name}'. "
                "Try listing all packages or use a keyword like 'safari' or 'beach'."
            )

        pid = pkg["id"]
        pkg_name = pkg["package_name"]
        duration = pkg["duration"]
        price = pkg["price_per_person"]
        desc = pkg["brief_description"]
        category = pkg["category"]

        if wants_price and not wants_duration:
            return f"The **{pkg_name}** package is priced at LKR {price:,.2f} per person."

        if wants_duration and not wants_price:
            return f"The **{pkg_name}** package lasts {duration}."

        with get_connection() as con:
            lims = con.execute(
                "SELECT travel_type, min_person_count, max_person_count "
                "FROM package_limitations WHERE package_id = ?",
                (pid,),
            ).fetchall()

        lim_lines = []
        travel_types = []
        for r in lims:
            mx = r["max_person_count"] if r["max_person_count"] else "unlimited"
            lim_lines.append(
                f"    – {r['travel_type']}: {r['min_person_count']}–{mx} person(s)"
            )
            travel_types.append(r["travel_type"])

        lim_text = "\n".join(lim_lines) if lim_lines else "    – Contact us for group details"
        tt_text = ", ".join(travel_types) if travel_types else "N/A"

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


def fetch_itinerary_for_package(package_name: str) -> str:
    """Fetch itinerary rows for a known package name."""
    try:
        with get_connection() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?", (package_name,)
            ).fetchone()

            if not pid_row:
                return f"I couldn't find a package named '{package_name}'."

            rows = con.execute(
                "SELECT travel_type, itinerary_details "
                "FROM package_itineraries WHERE package_id = ? "
                "ORDER BY travel_type",
                (pid_row["id"],),
            ).fetchall()

        if not rows:
            return (
                f"I don't have a detailed itinerary for the **{package_name}** package yet.\n"
                "Please contact us directly for the full day-by-day plan."
            )

        lines = [f"Itinerary for **{package_name}**:\n"]
        for r in rows:
            lines.append(f"  ▸ Travel Type: {r['travel_type']}")
            lines.append(f"{r['itinerary_details']}\n")

        lines.append("Would you like to book this package or need any other details?")
        return "\n".join(lines)

    except sqlite3.Error as e:
        return f"I had trouble fetching the itinerary ({e}). Please try again."


def fetch_limitations_for_package(package_name: str) -> str:
    """Fetch limitations rows for a known package name."""
    try:
        with get_connection() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?", (package_name,)
            ).fetchone()

            if not pid_row:
                return f"I couldn't find a package named '{package_name}'."

            rows = con.execute(
                "SELECT travel_type, min_person_count, max_person_count "
                "FROM package_limitations WHERE package_id = ? "
                "ORDER BY travel_type",
                (pid_row["id"],),
            ).fetchall()

        if not rows:
            return (
                f"I don't have group limitation details for the **{package_name}** package yet.\n"
                "Please contact us directly for availability information."
            )

        lines = [f"Group & travel-type options for **{package_name}**:\n"]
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


def fetch_company_info(user_input: str) -> dict:
    """
    Return structured company information from company_context for rich UI rendering.

    Always returns the full structured dict so the frontend can choose
    which sections to highlight based on user intent if needed.
    """
    try:
        with get_connection() as con:
            row = con.execute(
                "SELECT company_name, company_description, certifications, "
                "facebook_link, whatsapp_number, email "
                "FROM company_context LIMIT 1"
            ).fetchone()

        if not row:
            return {
                "type": "text",
                "message": (
                    "I don't have company information loaded yet. "
                    "Please contact us directly for assistance."
                ),
            }

        name  = row["company_name"]  or "Nexus - Sri Lanka Travel"
        desc  = row["company_description"] or ""
        certs_raw = row["certifications"] or ""
        fb    = row["facebook_link"]   or None
        wa    = row["whatsapp_number"] or None
        mail  = row["email"]           or None

        # Split a comma/newline separated certifications string into a list
        certifications = [
            c.strip() for c in certs_raw.replace("\n", ",").split(",") if c.strip()
        ] if certs_raw else []

        contact = {}
        if wa:   contact["WhatsApp"] = wa
        if mail: contact["Email"]    = mail
        if fb:   contact["Facebook"] = fb

        return {
            "type": "company_info",
            "data": {
                "title":          name,
                "description":    desc,
                "certifications": certifications,
                "contact":        contact,
            },
        }

    except sqlite3.Error as e:
        return {"type": "text", "message": f"I had trouble fetching company information ({e}). Please try again."}


def get_travel_types(package_name: str) -> list[str]:
    """Fetch distinct travel types for a package from package_limitations."""
    try:
        with get_connection() as con:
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


def get_pax_limits(package_name: str, travel_type: str) -> tuple[int, int | None]:
    """Return (min_pax, max_pax) for a package + travel_type combination."""
    try:
        with get_connection() as con:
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




def is_duplicate_booking(user_id: int, package_name: str, travel_date: str) -> bool:
    """
    Check if a user has already booked the same package on the same date.

    Args:
        user_id: The ID of the user making the booking
        package_name: The name of the tour package
        travel_date: The travel date in YYYY-MM-DD format

    Returns:
        True if a duplicate booking exists, False otherwise
    """
    try:
        with get_connection() as con:
            # Get the package ID first
            pkg_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?",
                (package_name,)
            ).fetchone()

            if not pkg_row:
                # Package doesn't exist, so no duplicates
                return False

            package_id = pkg_row["id"]

            # Check if a booking already exists with this user, package, and date
            duplicate = con.execute(
                """
                SELECT COUNT(*) as count FROM bookings
                WHERE user_id = ? AND package_id = ? AND travel_date = ?
                """,
                (user_id, package_id, travel_date)
            ).fetchone()

            return duplicate["count"] > 0 if duplicate else False

    except sqlite3.Error as e:
        print(f"[db_queries] is_duplicate_booking error: {e}")
        return False


def save_booking(data: dict) -> bool:
    """
    Insert a confirmed booking into the bookings table with status 'pending'.
    Returns True on success, False on any error.
    """
    try:
        with get_connection() as con:
            pid_row = con.execute(
                "SELECT id FROM tour_packages WHERE package_name = ?",
                (data["package_name"],)
            ).fetchone()
            if not pid_row:
                return False
            con.execute(
                """
                INSERT INTO bookings
                    (package_id, user_id, customer_name, email, phone_number,
                     travel_date, pax_count, travel_type, remarks,
                     admin_approval_status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    pid_row["id"],
                    data['user_id'],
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
        print(f"[main.py] Booking save error: {e}")
        return False


def lookup_learned_fact(question: str, fuzzy_score_func, threshold: float) -> str | None:
    """Search learned_facts using fuzzy scoring; return best answer or None."""
    try:
        with get_connection() as con:
            rows = con.execute(
                "SELECT user_question, bot_answer FROM learned_facts WHERE is_verified = 1"
            ).fetchall()
        if not rows:
            return None
        best_a, best_s = None, 0.0
        for r in rows:
            s = fuzzy_score_func(question, r["user_question"])
            if s > best_s:
                best_s, best_a = s, r["bot_answer"]
        return best_a if best_s >= threshold else None
    except sqlite3.Error:
        return None


def save_learned_fact(question: str, answer: str) -> None:
    """
    Persist a Q&A pair into learned_facts.
    Updates the answer if the question already exists (idempotent).
    """
    try:
        with get_connection() as con:
            existing = con.execute(
                "SELECT id FROM learned_facts WHERE LOWER(user_question) = LOWER(?)",
                (question.strip(),),
            ).fetchone()
            if existing:
                con.execute(
                    "UPDATE learned_facts SET bot_answer = ? WHERE id = ?",
                    (answer.strip(), existing["id"]),
                )
                print(f"[main.py] Updated fact — Q: '{question}'")
            else:
                con.execute(
                    "INSERT INTO learned_facts (user_question, bot_answer, is_verified) VALUES (?, ?, 0)",
                    (question.strip(), answer.strip()),
                )
                print(f"[main.py] Saved fact   — Q: '{question}' | A: '{answer}'")
            con.commit()
    except sqlite3.Error as e:
        print(f"[main.py] save_learned_fact error: {e}")


# -- User account related helpers used by auth_handler.py ------------------
def insert_user(first_name: str, last_name: str, email: str, password_hash: str) -> bool:
    """Insert a new user. Returns True on success, False if email exists or on error."""
    try:
        with get_connection() as con:
            con.execute(
                "INSERT INTO users (first_name, last_name, email, password_hash) VALUES (?, ?, ?, ?)",
                (first_name.strip(), last_name.strip(), email.strip().lower(), password_hash),
            )
            con.commit()
        return True
    except sqlite3.IntegrityError:
        # email unique constraint
        return False
    except sqlite3.Error as e:
        print(f"[db_queries] insert_user error: {e}")
        return False


def fetch_user_by_email(email: str) -> dict | None:
    """Return user row as dict-like (via sqlite3.Row) or None if not found."""
    try:
        with get_connection() as con:
            row = con.execute("SELECT id, first_name, last_name, email, password_hash FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
        return dict(row) if row else None
    except sqlite3.Error as e:
        print(f"[db_queries] fetch_user_by_email error: {e}")
        return None


def get_user_bookings(user_id: int) -> list[dict]:
    """
    Return all bookings made by the given user, newest first.

    Joins to tour_packages so the response contains a human-readable
    package_name rather than a raw foreign-key ID.
    """
    try:
        with get_connection() as con:
            rows = con.execute(
                """
                SELECT
                    tp.package_name,
                    b.travel_date,
                    b.pax_count,
                    b.travel_type,
                    b.admin_approval_status  AS status,
                    b.remarks
                FROM bookings b
                JOIN tour_packages tp ON tp.id = b.package_id
                WHERE b.user_id = ?
                ORDER BY b.id DESC
                """,
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"[db_queries] get_user_bookings error: {e}")
        return []


def get_user_profile(user_id: int) -> dict | None:
    """
    Return public profile fields for the given user.
    Never exposes the password hash.
    """
    try:
        with get_connection() as con:
            row = con.execute(
                "SELECT first_name, last_name, email, created_at "
                "FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return dict(row) if row else None
    except sqlite3.Error as e:
        print(f"[db_queries] get_user_profile error: {e}")
        return None


# ---------------------------------------------------------------------------
# User Preferences helpers
# ---------------------------------------------------------------------------

DEFAULT_THEME = "theme-dark"

def get_user_preferences(user_id: int) -> dict:
    """
    Return the preferences dict for user_id.
    If no row exists yet, inserts a default row first.
    """
    try:
        with get_connection() as con:
            row = con.execute(
                "SELECT theme_id FROM user_preferences WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            if row is None:
                con.execute(
                    "INSERT INTO user_preferences (user_id, theme_id) VALUES (?, ?)",
                    (user_id, DEFAULT_THEME),
                )
                con.commit()
                return {"theme_id": DEFAULT_THEME}
            return {"theme_id": row["theme_id"]}
    except sqlite3.Error as e:
        print(f"[db_queries] get_user_preferences error: {e}")
        return {"theme_id": DEFAULT_THEME}


def update_user_theme(user_id: int, theme_id: str) -> bool:
    """
    Persist a new theme_id for user_id.
    Uses UPSERT so it works even if no preference row exists yet.
    Returns True on success, False on error.
    """
    try:
        with get_connection() as con:
            con.execute(
                """
                INSERT INTO user_preferences (user_id, theme_id)
                VALUES (?, ?)
                ON CONFLICT(user_id) DO UPDATE SET theme_id = excluded.theme_id
                """,
                (user_id, theme_id),
            )
            con.commit()
        return True
    except sqlite3.Error as e:
        print(f"[db_queries] update_user_theme error: {e}")
        return False


# ---------------------------------------------------------------------------
# Chat History schema & CRUD helpers
# ---------------------------------------------------------------------------

def create_conversation(user_id: int, title: str = "New Chat") -> int | None:
    """Insert a new conversation row and return its id."""
    try:
        with get_connection() as con:
            cur = con.execute(
                "INSERT INTO conversations (user_id, title) VALUES (?, ?)",
                (user_id, title[:80]),
            )
            con.commit()
            return cur.lastrowid
    except sqlite3.Error as e:
        print(f"[db_queries] create_conversation error: {e}")
        return None


def save_message(
    conversation_id: int,
    sender: str,
    content: str,
    response_type: str = "text",
) -> bool:
    """Append a message row; content is always stored as str (JSON-encoded if needed)."""
    try:
        with get_connection() as con:
            con.execute(
                """
                INSERT INTO messages (conversation_id, sender, response_type, content)
                VALUES (?, ?, ?, ?)
                """,
                (conversation_id, sender, response_type, content),
            )
            con.execute(
                "UPDATE conversations SET updated_at = datetime('now') WHERE id = ?",
                (conversation_id,),
            )
            con.commit()
        return True
    except sqlite3.Error as e:
        print(f"[db_queries] save_message error: {e}")
        return False


def update_conversation_state(conversation_id: int, state_json: str) -> bool:
    """Persist the booking_state JSON blob for a conversation."""
    try:
        with get_connection() as con:
            con.execute(
                """
                UPDATE conversations
                SET booking_state_json = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (state_json, conversation_id),
            )
            con.commit()
        return True
    except sqlite3.Error as e:
        print(f"[db_queries] update_conversation_state error: {e}")
        return False


def get_user_conversations(user_id: int) -> list[dict]:
    """Return all conversations for a user, newest first."""
    try:
        with get_connection() as con:
            rows = con.execute(
                """
                SELECT id, title, created_at, updated_at
                FROM conversations
                WHERE user_id = ?
                ORDER BY updated_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"[db_queries] get_user_conversations error: {e}")
        return []


def get_conversation_messages(conversation_id: int) -> list[dict]:
    """Return all messages for a conversation in chronological order."""
    try:
        with get_connection() as con:
            rows = con.execute(
                """
                SELECT sender, response_type, content, created_at
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                """,
                (conversation_id,),
            ).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.Error as e:
        print(f"[db_queries] get_conversation_messages error: {e}")
        return []


def get_conversation_booking_state(conversation_id: int) -> str:
    """Return the raw booking_state_json string for a conversation."""
    try:
        with get_connection() as con:
            row = con.execute(
                "SELECT booking_state_json FROM conversations WHERE id = ?",
                (conversation_id,),
            ).fetchone()
        return row["booking_state_json"] if row else "{}"
    except sqlite3.Error as e:
        print(f"[db_queries] get_conversation_booking_state error: {e}")
        return "{}"

def get_tourism_info(place_name: str) -> dict | None:
    """Fetch details for a specific tourism place by name (case-insensitive)."""
    try:
        with get_connection() as con:
            row = con.execute(
                "SELECT name, description, best_time_to_visit, location_type "
                "FROM tourism_knowledge WHERE LOWER(name) = LOWER(?)",
                (place_name,)
            ).fetchone()
        return dict(row) if row else None
    except sqlite3.Error as e:
        print(f"[db_queries] get_tourism_info error: {e}")
        return None

def get_all_place_names() -> list[str]:
    """Fetch all tourism place names."""
    try:
        with get_connection() as con:
            rows = con.execute("SELECT name FROM tourism_knowledge").fetchall()
        return [r["name"] for r in rows]
    except sqlite3.Error as e:
        print(f"[db_queries] get_all_place_names error: {e}")
        return []


def get_semantic_knowledge_items() -> list[tuple[str, str]]:
    """Return all semantic knowledge question-answer pairs."""
    try:
        with get_connection() as con:
            rows = con.execute(
                "SELECT question, answer FROM semantic_knowledge"
            ).fetchall()
        return [(r["question"], r["answer"]) for r in rows]
    except sqlite3.Error as e:
        print(f"[db_queries] get_semantic_knowledge_items error: {e}")
        return []


def insert_unresolved_query(query_text: str, confidence_score: float) -> None:
    """Persist a low-confidence unresolved query for later review."""
    try:
        with get_connection() as con:
            con.execute(
                "INSERT INTO unresolved_queries (query_text, confidence_score) VALUES (?, ?)",
                (query_text.strip(), confidence_score),
            )
            con.commit()
    except sqlite3.Error as e:
        print(f"[db_queries] insert_unresolved_query error: {e}")
