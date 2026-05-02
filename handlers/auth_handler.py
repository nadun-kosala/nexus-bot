# handlers/auth_handler.py
import bcrypt
import jwt
import datetime
import os

from database import db_queries

# Secret key for JWT encoding/decoding. In production put this in env variables.
SECRET_KEY = "nexus-tourism-secret-key-2026"
# Ensure auth handler references the same DB in the database package (no local DB_PATH needed)
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "database", "chatbot_knowledge.db")

def register_user(first_name: str, last_name: str, email: str, password: str) -> tuple[bool, str]:
    """Registers a new user with a hashed password."""
    # Hash the password securely
    salt = bcrypt.gensalt()
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), salt).decode('utf-8')

    # Use db_queries helper to insert the user
    ok = db_queries.insert_user(first_name, last_name, email, hashed_password)
    if ok:
        return True, "Registration successful! You can now log in."
    else:
        # db_queries returns False for IntegrityError or any DB error
        return False, "An account with this email already exists or a database error occurred."

def login_user(email: str, password: str) -> tuple[bool, str | dict]:
    """Authenticates a user and returns a JWT token."""
    # Fetch user using db_queries helper
    row = db_queries.fetch_user_by_email(email)
    if not row:
        return False, "Invalid email or password."

    user_id = row["id"]
    first_name = row["first_name"]
    last_name = row["last_name"]
    stored_hash = row["password_hash"]

    # Verify password
    if bcrypt.checkpw(password.encode('utf-8'), stored_hash.encode('utf-8')):
        # Create a JWT session token valid for 24 hours
        payload = {
            "user_id": user_id,
            "first_name": first_name,
            "last_name": last_name,
            "email": email.strip().lower(),
            "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=24)
        }
        token = jwt.encode(payload, SECRET_KEY, algorithm="HS256")

        user_data = {
            "token": token,
            "name": f"{first_name} {last_name}",
            "email": email.strip().lower()
        }
        return True, user_data
    else:
        return False, "Invalid email or password."

def get_current_user(token: str) -> dict | None:
    """Decodes the JWT to return the current logged-in user's details."""
    try:
        decoded_payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
        return decoded_payload
    except jwt.ExpiredSignatureError:
        print("[Auth] Token has expired.")
        return None
    except jwt.InvalidTokenError:
        print("[Auth] Invalid token.")
        return None