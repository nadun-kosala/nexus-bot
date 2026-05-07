import sqlite3
import os
import json

# Define file paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "chatbot_knowledge.db")
SEED_FILE_PATH = os.path.join(BASE_DIR, "seed_data.json")

def create_tables(cursor):
    """Creates the necessary database tables if they do not exist."""

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tour_packages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            package_name TEXT NOT NULL,
            duration TEXT NOT NULL,
            price_per_person REAL NOT NULL,
            brief_description TEXT NOT NULL,
            category TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS package_limitations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            package_id INTEGER,
            min_person_count INTEGER DEFAULT 1,
            max_person_count INTEGER,
            travel_type TEXT NOT NULL,
            FOREIGN KEY(package_id) REFERENCES tour_packages(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS package_itineraries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            package_id INTEGER,
            travel_type TEXT NOT NULL,
            itinerary_details TEXT NOT NULL,
            FOREIGN KEY(package_id) REFERENCES tour_packages(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            package_id INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            email TEXT NOT NULL, 
            phone_number TEXT,
            travel_date TEXT NOT NULL,
            pax_count INTEGER NOT NULL,
            travel_type TEXT,
            remarks TEXT,
            admin_approval_status TEXT DEFAULT 'pending',
            FOREIGN KEY(package_id) REFERENCES tour_packages(id),
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS company_context (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_name TEXT NOT NULL,
            company_description TEXT NOT NULL,
            certifications TEXT,
            facebook_link TEXT,
            whatsapp_number TEXT,
            email TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS learned_facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_question TEXT NOT NULL,
            bot_answer TEXT NOT NULL,
            is_verified BOOLEAN DEFAULT 0
        )
    """)

    cursor.execute("PRAGMA table_info(learned_facts)")
    learned_facts_columns = [row[1] for row in cursor.fetchall()]
    if "is_verified" not in learned_facts_columns:
        cursor.execute("ALTER TABLE learned_facts ADD COLUMN is_verified BOOLEAN DEFAULT 0")

    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS user_preferences (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL UNIQUE,
            theme_id TEXT NOT NULL DEFAULT 'theme-dark',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id            INTEGER NOT NULL,
            title              TEXT    NOT NULL DEFAULT 'New Chat',
            booking_state_json TEXT    NOT NULL DEFAULT '{}',
            created_at         DATETIME DEFAULT (datetime('now')),
            updated_at         DATETIME DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id INTEGER NOT NULL,
            sender          TEXT    NOT NULL CHECK(sender IN ('user','bot')),
            response_type   TEXT    NOT NULL DEFAULT 'text',
            content         TEXT    NOT NULL,
            created_at      DATETIME DEFAULT (datetime('now')),
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tourism_knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            description TEXT,
            best_time_to_visit TEXT,
            location_type TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS semantic_knowledge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            question TEXT NOT NULL,
            answer TEXT NOT NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS unresolved_queries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            query_text TEXT NOT NULL,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
            confidence_score REAL
        )
    """)

def seed_database(cursor):
    """Reads seed_data.json and populates the database if empty."""
    
    # Check if seed file exists
    if not os.path.exists(SEED_FILE_PATH):
        print(f"Warning: Seed file not found at {SEED_FILE_PATH}. Skipping data insertion.")
        return

    with open(SEED_FILE_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # 1. Seed Company Context
    cursor.execute("SELECT COUNT(*) FROM company_context")
    if cursor.fetchone()[0] == 0:
        ctx = data.get("company_context", {})
        if ctx:
            cursor.execute("""
                INSERT INTO company_context (company_name, company_description, certifications, facebook_link, whatsapp_number, email)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                ctx.get("company_name"), ctx.get("company_description"), ctx.get("certifications"),
                ctx.get("facebook_link"), ctx.get("whatsapp_number"), ctx.get("email")
            ))
            print("Seeded company context.")

    # 2. Seed Tour Packages & Nested Data
    cursor.execute("SELECT COUNT(*) FROM tour_packages")
    if cursor.fetchone()[0] == 0:
        packages = data.get("tour_packages", [])
        
        for pkg in packages:
            # Insert the main package
            cursor.execute("""
                INSERT INTO tour_packages (package_name, duration, price_per_person, brief_description, category)
                VALUES (?, ?, ?, ?, ?)
            """, (
                pkg.get("package_name"), pkg.get("duration"), pkg.get("price_per_person"),
                pkg.get("brief_description"), pkg.get("category")
            ))
            
            # Capture the generated ID to link the child tables
            package_id = cursor.lastrowid

            # Insert associated limitations
            for limit in pkg.get("limitations", []):
                cursor.execute("""
                    INSERT INTO package_limitations (package_id, min_person_count, max_person_count, travel_type)
                    VALUES (?, ?, ?, ?)
                """, (package_id, limit.get("min_person_count"), limit.get("max_person_count"), limit.get("travel_type")))

            # Insert associated itineraries
            for itinerary in pkg.get("itineraries", []):
                cursor.execute("""
                    INSERT INTO package_itineraries (package_id, travel_type, itinerary_details)
                    VALUES (?, ?, ?)
                """, (package_id, itinerary.get("travel_type"), itinerary.get("itinerary_details")))
                
        print(f"Seeded {len(packages)} tour packages with their limitations and itineraries.")

    # 3. Seed Tourism Places
    cursor.execute("SELECT COUNT(*) FROM tourism_knowledge")
    if cursor.fetchone()[0] == 0:
        places = data.get("tourism_places", [])
        for place in places:
            cursor.execute("""
                INSERT INTO tourism_knowledge (name, description, best_time_to_visit, location_type)
                VALUES (?, ?, ?, ?)
            """, (
                place.get("name"), place.get("description"), place.get("best_time_to_visit"), place.get("location_type")
            ))
        print(f"Seeded {len(places)} tourism places.")

    cursor.execute("SELECT COUNT(*) FROM semantic_knowledge")
    if cursor.fetchone()[0] == 0:
        qa_pairs = data.get("semantic_knowledge", [])
        for pair in qa_pairs:
            cursor.execute(
                "INSERT INTO semantic_knowledge (question, answer) VALUES (?, ?)",
                (pair.get("question"), pair.get("answer")),
            )
        print(f"Seeded {len(qa_pairs)} semantic knowledge entries.")

def initialize_db():
    """Main execution function to setup and seed the DB."""
    connection = None
    try:
        connection = sqlite3.connect(DB_PATH)
        cursor = connection.cursor()
        
        create_tables(cursor)
        seed_database(cursor)
        
        connection.commit()
        print("Database initialized successfully.")
    except sqlite3.Error as e:
        print(f"Database setup error: {e}")
    finally:
        if connection:
            connection.close()

if __name__ == "__main__":
    initialize_db()