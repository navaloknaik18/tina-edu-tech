import os
import re
import json
import hmac
import sqlite3
import secrets
from pathlib import Path
from functools import wraps

from flask import (
    Flask, jsonify, request, send_from_directory, session
)
from dotenv import load_dotenv
from werkzeug.security import generate_password_hash, check_password_hash
from groq import Groq, APIError

# =========================================================
# TINA 2.0 — Secure backend foundation
# =========================================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tina.db"

load_dotenv(BASE_DIR / ".env", override=True)

app = Flask(__name__)

# Set FLASK_SECRET_KEY in your private .env file.
# The temporary fallback is for local development only.
secret_key = os.getenv("FLASK_SECRET_KEY")

if not secret_key:
    secret_key = secrets.token_hex(32)
    app.logger.warning(
        "FLASK_SECRET_KEY is missing. Sessions will reset when the server restarts. "
        "Set a persistent secret in .env before deployment."
    )

app.config.update(
    SECRET_KEY=secret_key,
    MAX_CONTENT_LENGTH=6 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "false").lower() == "true",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 7,
)

api_key = os.getenv("GROQ_API_KEY")
client = Groq(api_key=api_key) if api_key else None

AI_MODEL = os.getenv("GROQ_CHAT_MODEL", "openai/gpt-oss-20b")

SYSTEM_PROMPT = """
You are TINA, a friendly AI learning and career assistant.

Explain topics clearly, starting at the student's level.
Use ordered steps, examples, projects and practical milestones.
For career roadmaps, focus on the exact career requested.

AI/ML: Python, mathematics, data analysis, ML, deep learning and projects.
Full Stack: HTML, CSS, JavaScript, frontend, backend, databases, APIs and deployment.
Software Development: programming, DSA, testing and software engineering.
Cybersecurity: networking, operating systems, defensive security and authorized labs.
Agricultural Technology: agriculture, sensors, data, automation and projects.

Be honest about uncertainty. Do not invent verified job or internship openings.
Use recent conversation history for follow-up questions, but follow the latest request.
"""

CAREERS = {
    "aiml": {
        "title": "AI/ML Engineer",
        "stages": [
            {
                "title": "Python foundations",
                "tasks": [
                    "Variables and data types",
                    "Functions and modules",
                    "Practice small programs",
                ],
            },
            {
                "title": "Mathematics",
                "tasks": [
                    "Linear algebra",
                    "Probability and statistics",
                    "Basic calculus",
                ],
            },
            {
                "title": "Data analysis",
                "tasks": ["NumPy", "Pandas", "Data visualization"],
            },
            {
                "title": "Machine learning",
                "tasks": [
                    "Supervised learning",
                    "Unsupervised learning",
                    "Model evaluation",
                ],
            },
            {
                "title": "Deep learning",
                "tasks": [
                    "Neural networks",
                    "Training and validation",
                    "Choose a framework",
                ],
            },
            {
                "title": "Portfolio",
                "tasks": [
                    "Build three projects",
                    "Document your work",
                    "Publish code to GitHub",
                ],
            },
        ],
    },
    "fullstack": {
        "title": "Full Stack Developer",
        "stages": [
            {
                "title": "Web foundations",
                "tasks": [
                    "HTML structure",
                    "CSS layouts",
                    "Responsive design",
                ],
            },
            {
                "title": "JavaScript",
                "tasks": [
                    "Variables and functions",
                    "DOM and events",
                    "Async requests",
                ],
            },
            {
                "title": "Frontend",
                "tasks": [
                    "Reusable UI components",
                    "Forms and validation",
                    "API integration",
                ],
            },
            {
                "title": "Backend",
                "tasks": [
                    "Python and Flask",
                    "REST APIs",
                    "Authentication fundamentals",
                ],
            },
            {
                "title": "Databases",
                "tasks": [
                    "SQL basics",
                    "Data modeling",
                    "CRUD operations",
                ],
            },
            {
                "title": "Deployment",
                "tasks": [
                    "Git and GitHub",
                    "Environment variables",
                    "Deploy a portfolio project",
                ],
            },
        ],
    },
    "software": {
        "title": "Software Developer",
        "stages": [
            {
                "title": "Programming",
                "tasks": [
                    "Choose a language",
                    "Functions and data types",
                    "Practice problems",
                ],
            },
            {
                "title": "Data structures",
                "tasks": [
                    "Arrays and strings",
                    "Stacks and queues",
                    "Trees and hash maps",
                ],
            },
            {
                "title": "Algorithms",
                "tasks": [
                    "Searching and sorting",
                    "Complexity basics",
                    "Problem-solving practice",
                ],
            },
            {
                "title": "Engineering",
                "tasks": [
                    "Git",
                    "Testing and debugging",
                    "Readable code",
                ],
            },
            {
                "title": "Projects",
                "tasks": [
                    "Build practical applications",
                    "Write documentation",
                    "Publish a portfolio",
                ],
            },
        ],
    },
    "cybersecurity": {
        "title": "Cybersecurity",
        "stages": [
            {
                "title": "Foundations",
                "tasks": [
                    "Networking basics",
                    "Linux fundamentals",
                    "Operating systems",
                ],
            },
            {
                "title": "Security concepts",
                "tasks": [
                    "Authentication",
                    "Encryption concepts",
                    "Threat modeling",
                ],
            },
            {
                "title": "Defensive security",
                "tasks": [
                    "Logs and monitoring",
                    "System hardening",
                    "Incident response basics",
                ],
            },
            {
                "title": "Practice",
                "tasks": [
                    "Use authorized training labs",
                    "Document findings",
                    "Build a security portfolio",
                ],
            },
        ],
    },
    "agriculture": {
        "title": "Agricultural Technology",
        "stages": [
            {
                "title": "Agriculture foundations",
                "tasks": [
                    "Soil and crop basics",
                    "Irrigation concepts",
                    "Understand farm workflows",
                ],
            },
            {
                "title": "Technology",
                "tasks": [
                    "Sensors and microcontrollers",
                    "Python basics",
                    "Collect and inspect data",
                ],
            },
            {
                "title": "Automation",
                "tasks": [
                    "Monitor soil moisture",
                    "Prototype irrigation control",
                    "Add safety overrides",
                ],
            },
            {
                "title": "Smart farming project",
                "tasks": [
                    "Build a small prototype",
                    "Test it safely",
                    "Document results",
                ],
            },
        ],
    },
}


# =========================================================
# DATABASE
# =========================================================

def db():
    connection = sqlite3.connect(
        DB_PATH,
        timeout=15,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def table_columns(connection, table_name):
    return {
        row["name"]
        for row in connection.execute(
            f"PRAGMA table_info({table_name})"
        ).fetchall()
    }


def init_db():
    with db() as connection:
        # Better concurrent read/write behavior for SQLite.
        connection.execute("PRAGMA journal_mode = WAL")

        connection.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                messages TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS progress (
                item_id TEXT PRIMARY KEY,
                completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # Migrate existing chats without deleting the old data.
        chat_columns = table_columns(connection, "chats")

        if "user_id" not in chat_columns:
            connection.execute(
                "ALTER TABLE chats ADD COLUMN user_id INTEGER"
            )

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_chats_user_updated
            ON chats(user_id, updated_at DESC)
        """)

        # Migrate progress to a per-user composite primary key.
        progress_columns = table_columns(connection, "progress")

        if "user_id" not in progress_columns:
            connection.execute("""
                CREATE TABLE progress_new (
                    user_id INTEGER NOT NULL,
                    item_id TEXT NOT NULL,
                    completed INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (user_id, item_id),
                    FOREIGN KEY (user_id) REFERENCES users(id)
                        ON DELETE CASCADE
                )
            """)

            # Old progress records have no owner. Preserve them in the old
            # table rather than assigning them to an arbitrary new user.
            connection.execute("DROP TABLE progress")
            connection.execute(
                "ALTER TABLE progress_new RENAME TO progress"
            )

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_progress_user
            ON progress(user_id)
        """)


# =========================================================
# AUTHENTICATION HELPERS
# =========================================================

def current_user_id():
    return session.get("user_id")


def login_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if current_user_id() is None:
            return jsonify({
                "error": "Please log in to continue.",
                "code": "LOGIN_REQUIRED",
            }), 401

        return function(*args, **kwargs)

    return wrapper


def valid_email(email):
    if not isinstance(email, str) or len(email) > 254:
        return False

    email = email.strip()

    # Basic format check; this does not verify that an inbox exists.
    return bool(
        re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            email,
        )
    )


def safe_chat_messages(messages):
    if not isinstance(messages, list):
        return None

    if len(messages) > 200:
        return None

    result = []

    for item in messages:
        if not isinstance(item, dict):
            continue

        role = item.get("role")
        content = item.get("content")

        if role in ("user", "assistant") and isinstance(content, str):
            result.append({
                "role": role,
                "content": content[:8000],
            })

    return result


def detect_career(message):
    text = re.sub(r"\s+", " ", message.lower()).strip()

    if any(term in text for term in (
        "full stack", "full-stack", "frontend", "front-end",
        "backend", "back-end", "web developer", "web development",
    )):
        return "fullstack"

    if any(term in text for term in (
        "ai/ml", "aiml", "machine learning engineer",
        "artificial intelligence engineer", "ai engineer", "ml engineer",
    )):
        return "aiml"

    if "cybersecurity" in text or "cyber security" in text:
        return "cybersecurity"

    if any(term in text for term in (
        "agritech", "agricultural technology",
        "agriculture technology", "agricultural engineer",
    )):
        return "agriculture"

    if any(term in text for term in (
        "software developer", "software development", "software engineer",
    )):
        return "software"

    return None


# =========================================================
# BASIC PAGES AND STATUS
# =========================================================

@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/style.css")
def stylesheet():
    response = send_from_directory(BASE_DIR, "style.css")
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "ai_configured": client is not None,
        "database": "sqlite",
        "authentication": "enabled",
    })


# =========================================================
# ACCOUNT API
# =========================================================

@app.post("/api/auth/register")
def register():
    data = request.get_json(silent=True) or {}

    email = data.get("email")
    password = data.get("password")

    if not valid_email(email):
        return jsonify({
            "error": "Enter a valid email address.",
        }), 400

    email = email.strip().lower()

    if not isinstance(password, str) or len(password) < 10:
        return jsonify({
            "error": "Your password must contain at least 10 characters.",
        }), 400

    if len(password) > 128:
        return jsonify({
            "error": "Your password is too long.",
        }), 400

    password_hash = generate_password_hash(password)

    try:
        with db() as connection:
            cursor = connection.execute(
                """
                INSERT INTO users (email, password_hash)
                VALUES (?, ?)
                """,
                (email, password_hash),
            )
            user_id = cursor.lastrowid

    except sqlite3.IntegrityError:
        # Don't reveal whether an account exists through a different message.
        return jsonify({
            "error": "Unable to create this account. Try logging in or use another email.",
        }), 409

    session.clear()
    session["user_id"] = user_id
    session.permanent = True

    return jsonify({
        "message": "Account created successfully.",
        "user": {"id": user_id, "email": email},
    }), 201


@app.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}

    email = data.get("email")
    password = data.get("password")

    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify({
            "error": "Enter your email and password.",
        }), 400

    if len(email) > 254 or len(password) > 128:
        return jsonify({
            "error": "Invalid email or password.",
        }), 400

    with db() as connection:
        user = connection.execute(
            """
            SELECT id, email, password_hash
            FROM users
            WHERE email = ? COLLATE NOCASE
            """,
            (email.strip(),),
        ).fetchone()

    if not user or not check_password_hash(
        user["password_hash"], password
    ):
        return jsonify({
            "error": "Invalid email or password.",
        }), 401

    session.clear()
    session["user_id"] = user["id"]
    session.permanent = True

    return jsonify({
        "message": "Logged in successfully.",
        "user": {
            "id": user["id"],
            "email": user["email"],
        },
    })


@app.post("/api/auth/logout")
def logout():
    session.clear()
    return jsonify({"message": "Logged out successfully."})


@app.get("/api/auth/me")
def who_am_i():
    user_id = current_user_id()

    if user_id is None:
        return jsonify({"authenticated": False}), 200

    with db() as connection:
        user = connection.execute(
            "SELECT id, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    if not user:
        session.clear()
        return jsonify({"authenticated": False}), 200

    return jsonify({
        "authenticated": True,
        "user": dict(user),
    })


# =========================================================
# CAREER ROADMAPS
# =========================================================

@app.get("/api/careers")
def careers():
    return jsonify(CAREERS)


@app.get("/api/careers/<career_id>")
def career_detail(career_id):
    career = CAREERS.get(career_id)

    if not career:
        return jsonify({"error": "Career not found."}), 404

    return jsonify({"id": career_id, **career})


# =========================================================
# AI CHAT
# =========================================================

@app.post("/api/chat")
@login_required
def chat():
    data = request.get_json(silent=True) or {}

    message = data.get("message", "")
    history = data.get("history", [])

    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Please enter a question."}), 400

    message = message.strip()

    if len(message) > 4000:
        return jsonify({
            "error": "Keep your message under 4000 characters.",
        }), 400

    if not isinstance(history, list):
        return jsonify({
            "error": "Invalid conversation history.",
        }), 400

    if client is None:
        return jsonify({
            "error": "TINA's AI is not configured. Check GROQ_API_KEY in your private .env file.",
        }), 503

    safe_history = []

    for item in history[-10:]:
        if not isinstance(item, dict):
            continue

        role = item.get("role")
        content = item.get("content")

        if (
            role in ("user", "assistant")
            and isinstance(content, str)
            and content.strip()
        ):
            safe_history.append({
                "role": role,
                "content": content.strip()[:4000],
            })

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(safe_history)
    messages.append({"role": "user", "content": message})

    try:
        result = client.chat.completions.create(
            model=AI_MODEL,
            messages=messages,
            max_completion_tokens=1600,
        )

        answer = (
            result.choices[0].message.content
            or "Please try asking another way."
        )

        return jsonify({
            "reply": answer,
            "career_id": detect_career(message),
        })

    except APIError:
        app.logger.exception("AI service request failed")
        return jsonify({
            "error": "TINA could not reach the AI service. Try again shortly.",
        }), 502

    except Exception:
        app.logger.exception("Unexpected chat error")
        return jsonify({
            "error": "Something went wrong while answering.",
        }), 500


# =========================================================
# PRIVATE CHAT HISTORY
# =========================================================

@app.get("/api/chats")
@login_required
def list_chats():
    user_id = current_user_id()

    with db() as connection:
        rows = connection.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM chats
            WHERE user_id = ?
            ORDER BY updated_at DESC
            """,
            (user_id,),
        ).fetchall()

    return jsonify([dict(row) for row in rows])


@app.post("/api/chats")
@login_required
def save_chat():
    user_id = current_user_id()
    data = request.get_json(silent=True) or {}

    title = data.get("title", "New conversation")
    messages = data.get("messages", [])
    chat_id = data.get("id")

    if not isinstance(title, str) or not isinstance(messages, list):
        return jsonify({"error": "Invalid chat data."}), 400

    safe_messages = safe_chat_messages(messages)

    if safe_messages is None:
        return jsonify({
            "error": "Invalid chat messages or too many messages.",
        }), 400

    serialized = json.dumps(safe_messages, ensure_ascii=False)
    title = title.strip()[:120] or "New conversation"

    with db() as connection:
        if chat_id is not None:
            # Only update a chat owned by the currently logged-in user.
            row = connection.execute(
                """
                SELECT id FROM chats
                WHERE id = ? AND user_id = ?
                """,
                (chat_id, user_id),
            ).fetchone()

            if not row:
                return jsonify({"error": "Chat not found."}), 404

            connection.execute(
                """
                UPDATE chats
                SET title = ?, messages = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND user_id = ?
                """,
                (title, serialized, chat_id, user_id),
            )

            saved_id = chat_id

        else:
            cursor = connection.execute(
                """
                INSERT INTO chats (user_id, title, messages)
                VALUES (?, ?, ?)
                """,
                (user_id, title, serialized),
            )

            saved_id = cursor.lastrowid

    return jsonify({
        "id": saved_id,
        "title": title,
    }), 201


@app.get("/api/chats/<int:chat_id>")
@login_required
def get_chat(chat_id):
    user_id = current_user_id()

    with db() as connection:
        row = connection.execute(
            """
            SELECT id, title, messages, created_at, updated_at
            FROM chats
            WHERE id = ? AND user_id = ?
            """,
            (chat_id, user_id),
        ).fetchone()

    if not row:
        return jsonify({"error": "Chat not found."}), 404

    result = dict(row)

    try:
        result["messages"] = json.loads(result["messages"])
    except (json.JSONDecodeError, TypeError):
        result["messages"] = []

    return jsonify(result)


@app.delete("/api/chats/<int:chat_id>")
@login_required
def delete_chat(chat_id):
    user_id = current_user_id()

    with db() as connection:
        cursor = connection.execute(
            """
            DELETE FROM chats
            WHERE id = ? AND user_id = ?
            """,
            (chat_id, user_id),
        )

    if cursor.rowcount == 0:
        return jsonify({"error": "Chat not found."}), 404

    return jsonify({"deleted": True})


# =========================================================
# PRIVATE LEARNING PROGRESS
# =========================================================

@app.get("/api/progress")
@login_required
def get_progress():
    user_id = current_user_id()

    with db() as connection:
        rows = connection.execute(
            """
            SELECT item_id, completed, updated_at
            FROM progress
            WHERE user_id = ?
            ORDER BY item_id
            """,
            (user_id,),
        ).fetchall()

    items = [dict(row) for row in rows]
    completed = sum(row["completed"] for row in items)

    return jsonify({
        "items": items,
        "completed": completed,
        "tracked": len(items),
        "percentage": (
            round(completed * 100 / len(items)) if items else 0
        ),
    })


@app.put("/api/progress/<path:item_id>")
@login_required
def update_progress(item_id):
    user_id = current_user_id()
    data = request.get_json(silent=True) or {}

    completed = data.get("completed")

    if not isinstance(completed, bool):
        return jsonify({
            "error": "completed must be true or false.",
        }), 400

    if not item_id or len(item_id) > 200:
        return jsonify({"error": "Invalid progress item."}), 400

    with db() as connection:
        connection.execute(
            """
            INSERT INTO progress (user_id, item_id, completed)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, item_id)
            DO UPDATE SET
                completed = excluded.completed,
                updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, item_id, int(completed)),
        )

    return jsonify({
        "item_id": item_id,
        "completed": completed,
    })


# =========================================================
# SAFE ERROR HANDLING
# =========================================================

@app.errorhandler(413)
def file_too_large(error):
    return jsonify({
        "error": "The request is too large. Maximum request size is 6 MB.",
    }), 413


@app.errorhandler(500)
def internal_error(error):
    app.logger.exception("Internal server error")
    return jsonify({
        "error": "An unexpected server error occurred.",
    }), 500


# =========================================================
# STARTUP
# =========================================================

init_db()


if __name__ == "__main__":
    # Local development only. Use a production WSGI server when deployed.
    app.run(host="127.0.0.1", port=5000, debug=True)