﻿
import os
import re
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from dotenv import load_dotenv
from groq import Groq, APIError

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tina.db"

app = Flask(__name__)
load_dotenv(BASE_DIR / ".env", override=True)

api_key = os.getenv("GROQ_API_KEY")
client = Groq(api_key=api_key) if api_key else None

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
            {"title": "Python foundations", "tasks": ["Variables and data types", "Functions and modules", "Practice small programs"]},
            {"title": "Mathematics", "tasks": ["Linear algebra", "Probability and statistics", "Basic calculus"]},
            {"title": "Data analysis", "tasks": ["NumPy", "Pandas", "Data visualization"]},
            {"title": "Machine learning", "tasks": ["Supervised learning", "Unsupervised learning", "Model evaluation"]},
            {"title": "Deep learning", "tasks": ["Neural networks", "Training and validation", "Choose a framework"]},
            {"title": "Portfolio", "tasks": ["Build three projects", "Document your work", "Publish code to GitHub"]},
        ],
    },
    "fullstack": {
        "title": "Full Stack Developer",
        "stages": [
            {"title": "Web foundations", "tasks": ["HTML structure", "CSS layouts", "Responsive design"]},
            {"title": "JavaScript", "tasks": ["Variables and functions", "DOM and events", "Async requests"]},
            {"title": "Frontend", "tasks": ["Reusable UI components", "Forms and validation", "API integration"]},
            {"title": "Backend", "tasks": ["Python and Flask", "REST APIs", "Authentication fundamentals"]},
            {"title": "Databases", "tasks": ["SQL basics", "Data modeling", "CRUD operations"]},
            {"title": "Deployment", "tasks": ["Git and GitHub", "Environment variables", "Deploy a portfolio project"]},
        ],
    },
    "software": {
        "title": "Software Developer",
        "stages": [
            {"title": "Programming", "tasks": ["Choose a language", "Functions and data types", "Practice problems"]},
            {"title": "Data structures", "tasks": ["Arrays and strings", "Stacks and queues", "Trees and hash maps"]},
            {"title": "Algorithms", "tasks": ["Searching and sorting", "Complexity basics", "Problem-solving practice"]},
            {"title": "Engineering", "tasks": ["Git", "Testing and debugging", "Readable code"]},
            {"title": "Projects", "tasks": ["Build practical applications", "Write documentation", "Publish a portfolio"]},
        ],
    },
    "cybersecurity": {
        "title": "Cybersecurity",
        "stages": [
            {"title": "Foundations", "tasks": ["Networking basics", "Linux fundamentals", "Operating systems"]},
            {"title": "Security concepts", "tasks": ["Authentication", "Encryption concepts", "Threat modeling"]},
            {"title": "Defensive security", "tasks": ["Logs and monitoring", "System hardening", "Incident response basics"]},
            {"title": "Practice", "tasks": ["Use authorized training labs", "Document findings", "Build a security portfolio"]},
        ],
    },
    "agriculture": {
        "title": "Agricultural Technology",
        "stages": [
            {"title": "Agriculture foundations", "tasks": ["Soil and crop basics", "Irrigation concepts", "Understand farm workflows"]},
            {"title": "Technology", "tasks": ["Sensors and microcontrollers", "Python basics", "Collect and inspect data"]},
            {"title": "Automation", "tasks": ["Monitor soil moisture", "Prototype irrigation control", "Add safety overrides"]},
            {"title": "Smart farming project", "tasks": ["Build a small prototype", "Test it safely", "Document results"]},
        ],
    },
}


def db():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def init_db():
    with db() as connection:
        connection.executescript("""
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


def detect_career(message):
    text = re.sub(r"\s+", " ", message.lower()).strip()

    if any(term in text for term in (
        "full stack", "full-stack", "frontend", "front-end",
        "backend", "back-end", "web developer", "web development"
    )):
        return "fullstack"

    if any(term in text for term in (
        "ai/ml", "aiml", "machine learning engineer",
        "artificial intelligence engineer", "ai engineer", "ml engineer"
    )):
        return "aiml"

    if "cybersecurity" in text or "cyber security" in text:
        return "cybersecurity"

    if any(term in text for term in (
        "agritech", "agricultural technology",
        "agriculture technology", "agricultural engineer"
    )):
        return "agriculture"

    if any(term in text for term in (
        "software developer", "software development", "software engineer"
    )):
        return "software"

    return None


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
        "database": "sqlite"
    })


@app.get("/api/careers")
def careers():
    return jsonify(CAREERS)


@app.get("/api/careers/<career_id>")
def career_detail(career_id):
    career = CAREERS.get(career_id)
    if not career:
        return jsonify({"error": "Career not found"}), 404
    return jsonify({"id": career_id, **career})


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")
    history = data.get("history", [])

    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Please enter a question."}), 400

    message = message.strip()
    if len(message) > 4000:
        return jsonify({"error": "Keep your message under 4000 characters."}), 400

    if not isinstance(history, list):
        return jsonify({"error": "Invalid conversation history."}), 400

    if client is None:
        return jsonify({
            "error": "TINA's AI is not configured. Check GROQ_API_KEY in your private .env file."
        }), 503

    safe_history = []
    for item in history[-10:]:
        if not isinstance(item, dict):
            continue
        role, content = item.get("role"), item.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            safe_history.append({
                "role": role,
                "content": content.strip()[:4000]
            })

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(safe_history)
    messages.append({"role": "user", "content": message})

    try:
        result = client.chat.completions.create(
            model="openai/gpt-oss-20b",
            messages=messages,
            max_completion_tokens=1600,
        )
        answer = result.choices[0].message.content or "Please try asking another way."
        return jsonify({"reply": answer, "career_id": detect_career(message)})
    except APIError:
        app.logger.exception("AI service request failed")
        return jsonify({"error": "TINA could not reach the AI service. Try again shortly."}), 502
    except Exception:
        app.logger.exception("Unexpected chat error")
        return jsonify({"error": "Something went wrong while answering."}), 500


@app.get("/api/chats")
def list_chats():
    import json

    with db() as connection:
        rows = connection.execute(
            "SELECT id, title, created_at, updated_at FROM chats ORDER BY updated_at DESC"
        ).fetchall()
    return jsonify([dict(row) for row in rows])


@app.post("/api/chats")
def save_chat():
    import json

    data = request.get_json(silent=True) or {}
    title = data.get("title", "New conversation")
    messages = data.get("messages", [])
    chat_id = data.get("id")

    if not isinstance(title, str) or not isinstance(messages, list):
        return jsonify({"error": "Invalid chat data."}), 400
    if len(messages) > 200:
        return jsonify({"error": "Too many messages in one chat."}), 400

    safe_messages = []
    for item in messages:
        if not isinstance(item, dict):
            continue
        role, content = item.get("role"), item.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            safe_messages.append({"role": role, "content": content[:8000]})

    serialized = json.dumps(safe_messages, ensure_ascii=False)

    with db() as connection:
        if chat_id is not None:
            row = connection.execute("SELECT id FROM chats WHERE id=?", (chat_id,)).fetchone()
        else:
            row = None

        if row:
            connection.execute(
                """UPDATE chats SET title=?, messages=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (title[:120], serialized, chat_id)
            )
            saved_id = chat_id
        else:
            cursor = connection.execute(
                "INSERT INTO chats (title, messages) VALUES (?, ?)",
                (title[:120], serialized)
            )
            saved_id = cursor.lastrowid

    return jsonify({"id": saved_id, "title": title[:120]}), 201


@app.get("/api/chats/<int:chat_id>")
def get_chat(chat_id):
    import json

    with db() as connection:
        row = connection.execute(
            "SELECT * FROM chats WHERE id=?", (chat_id,)
        ).fetchone()

    if not row:
        return jsonify({"error": "Chat not found."}), 404

    result = dict(row)
    result["messages"] = json.loads(result["messages"])
    return jsonify(result)


@app.delete("/api/chats/<int:chat_id>")
def delete_chat(chat_id):
    with db() as connection:
        cursor = connection.execute("DELETE FROM chats WHERE id=?", (chat_id,))
    if cursor.rowcount == 0:
        return jsonify({"error": "Chat not found."}), 404
    return jsonify({"deleted": True})


@app.get("/api/progress")
def get_progress():
    with db() as connection:
        rows = connection.execute(
            "SELECT item_id, completed, updated_at FROM progress ORDER BY item_id"
        ).fetchall()

    items = [dict(row) for row in rows]
    completed = sum(row["completed"] for row in items)
    return jsonify({
        "items": items,
        "completed": completed,
        "tracked": len(items),
        "percentage": round(completed * 100 / len(items)) if items else 0
    })


@app.put("/api/progress/<path:item_id>")
def update_progress(item_id):
    data = request.get_json(silent=True) or {}
    completed = data.get("completed")

    if not isinstance(completed, bool):
        return jsonify({"error": "completed must be true or false."}), 400
    if not item_id or len(item_id) > 200:
        return jsonify({"error": "Invalid progress item."}), 400

    with db() as connection:
        connection.execute("""
            INSERT INTO progress (item_id, completed, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(item_id) DO UPDATE SET
                completed=excluded.completed,
                updated_at=CURRENT_TIMESTAMP
        """, (item_id, int(completed)))

    return jsonify({"item_id": item_id, "completed": completed})


init_db()

if __name__ == "__main__":
    app.run(debug=True)