import base64
from io import BytesIO
from PIL import Image, UnidentifiedImageError
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, g, jsonify, request, send_from_directory
from groq import Groq, APIError


# ============================================================
# TINA — INTELLIGENT NAVIGATION ASSISTANT
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "tina.db"

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 6* 1024 * 1024


def utc_now():
    return datetime.now(timezone.utc).isoformat()


# ============================================================
# AI CONFIGURATION
# ============================================================

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.getenv(
    "GROQ_MODEL",
    "openai/gpt-oss-20b"
).strip()

client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
# ==========================================================
# IMAGE UNDERSTANDING
# ==========================================================

GROQ_VISION_MODEL = os.getenv(
    "GROQ_VISION_MODEL",
    "qwen/qwen3.8-27b"
).strip()

MAX_IMAGE_SIZE = 5 * 1024 * 1024

ALLOWED_IMAGE_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp"
}


@app.route("/api/solve-image", methods=["POST"])
def solve_image():

    if not client:
        return error_response(
            "Groq API key is not configured. Check your .env file.",
            503
        )

    uploaded_file = request.files.get("image")

    if not uploaded_file:
        return error_response("Please select an image.", 400)

    image_bytes = uploaded_file.read(MAX_IMAGE_SIZE + 1)

    if not image_bytes:
        return error_response("The selected image is empty.", 400)

    if len(image_bytes) > MAX_IMAGE_SIZE:
        return error_response(
            "Image is too large. Please choose an image smaller than 5 MB.",
            413
        )

    question = clean_text(
        request.form.get("question", ""),
        2000
    )

    if not question:
        question = (
            "Please describe this image and explain its important "
            "information clearly for a student."
        )

    try:
        # Verify the actual image format instead of trusting its filename.
        image = Image.open(BytesIO(image_bytes))
        image_format = image.format

        if image_format not in ALLOWED_IMAGE_FORMATS:
            return error_response(
                "Unsupported image format. Use JPG, PNG or WebP.",
                400
            )

        image.verify()

        # Re-open after verify and ensure it is a valid image.
        image = Image.open(BytesIO(image_bytes))
        image.load()

        mime_type = ALLOWED_IMAGE_FORMATS[image_format]

    except (UnidentifiedImageError, OSError, ValueError):
        return error_response(
            "This file is not a valid image. Please select another image.",
            400
        )

    encoded_image = base64.b64encode(image_bytes).decode("utf-8")

    image_data_url = (
        f"data:{mime_type};base64,{encoded_image}"
    )

    prompt = f"""
You are TINA, an educational AI assistant.

A student has uploaded an image and asked:

{question}

Study the image carefully.

If it contains:
- A question: solve it and explain the steps.
- A diagram: explain its parts and how it works.
- Text: read and explain the readable text.
- A chart or table: interpret its information.
- A programming problem: explain the solution clearly.

Use simple, student-friendly language.
Organize longer explanations with headings and steps.
Do not invent text or details that cannot be read.
If the image is blurry or unclear, tell the student.
"""

    try:
        completion = client.chat.completions.create(
            model=GROQ_VISION_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": prompt
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": image_data_url
                            }
                        }
                    ]
                }
            ],
            max_completion_tokens=2000,
            temperature=0.6
        )

        answer = (
            completion.choices[0].message.content or ""
        ).strip()

        if not answer:
            return error_response(
                "The image model returned an empty response.",
                502
            )

        return jsonify({
            "success": True,
            "reply": answer,
            "model": GROQ_VISION_MODEL
        })

    except APIError as error:
        app.logger.exception("Groq image API error")

        return error_response(
            "The image AI could not process this request. "
            "Check that your Groq account has access to the vision model. "
            f"Details: {str(error)[:300]}",
            502
        )

    except Exception:
        app.logger.exception("Unexpected image processing error")

        return error_response(
            "Something went wrong while processing the image.",
            500
        )

SYSTEM_PROMPT = """
You are TINA — The Intelligent Navigation Assistant.

Your purpose is to help students understand subjects, explore careers,
build skills, plan projects, and make informed academic decisions.

BEHAVIOUR:
1. Be friendly, professional, patient, and encouraging.
2. Explain difficult topics in simple language, step by step.
3. Adapt explanations to the student's stated knowledge level.
4. Use headings, numbered steps, examples, and short paragraphs.
5. Give career roadmaps in the correct learning order.
6. Recommend practical projects appropriate to the student's level.
7. Explain the skills needed for different jobs.
8. Never guarantee salaries, placements, admissions, or jobs.
9. Tell students to verify changing information with official sources.
10. Ask one short clarification question when necessary.
11. Never claim an action was completed unless it was actually done.
12. Never reveal API keys or private configuration.

When explaining a topic, use this structure when useful:
- Simple definition
- Why it matters
- Step-by-step explanation
- Example
- Common mistakes
- What to learn next

You are an educational assistant, not a replacement for teachers,
official admission authorities, or professional career counsellors.
"""


# ============================================================
# CAREER ROADMAP DATA
# ============================================================

CAREERS = {
    "aiml": {
        "id": "aiml",
        "title": "AI / ML Engineer",
        "category": "Technology",
        "level": "Beginner to Advanced",
        "description": "Learn programming, mathematics, data science, machine learning, and AI.",
        "duration": "12–18 months",
        "steps": [
            {
                "title": "Programming foundations",
                "topics": [
                    "Python basics",
                    "Variables and data types",
                    "Conditions and loops",
                    "Functions",
                    "Lists, tuples, sets, dictionaries",
                    "Object-oriented programming",
                    "File handling"
                ],
                "project": "Build a command-line student marks manager."
            },
            {
                "title": "Mathematics for AI",
                "topics": [
                    "Algebra",
                    "Functions",
                    "Statistics",
                    "Probability",
                    "Vectors",
                    "Matrices",
                    "Differentiation basics"
                ],
                "project": "Create a small statistics calculator."
            },
            {
                "title": "Data analysis",
                "topics": [
                    "NumPy",
                    "Pandas",
                    "Data cleaning",
                    "Matplotlib",
                    "Exploratory data analysis"
                ],
                "project": "Analyse a public student-performance dataset."
            },
            {
                "title": "Machine learning",
                "topics": [
                    "Supervised learning",
                    "Unsupervised learning",
                    "Regression",
                    "Classification",
                    "Clustering",
                    "Model evaluation",
                    "Scikit-learn"
                ],
                "project": "Build and evaluate a basic prediction model."
            },
            {
                "title": "Deep learning",
                "topics": [
                    "Neural networks",
                    "Activation functions",
                    "Backpropagation",
                    "TensorFlow or PyTorch",
                    "CNN fundamentals",
                    "NLP fundamentals"
                ],
                "project": "Build an image or text classification demo."
            },
            {
                "title": "Deployment and portfolio",
                "topics": [
                    "Flask or FastAPI",
                    "Git and GitHub",
                    "Model deployment",
                    "APIs",
                    "Documentation",
                    "Responsible AI"
                ],
                "project": "Deploy an ML project and document it on GitHub."
            }
        ],
        "skills": [
            "Python", "SQL", "Mathematics", "NumPy", "Pandas",
            "Scikit-learn", "PyTorch or TensorFlow", "Git", "Flask"
        ],
        "roles": [
            "Junior ML Engineer",
            "AI Developer",
            "Data Analyst",
            "Junior Data Scientist"
        ]
    },

    "fullstack": {
        "id": "fullstack",
        "title": "Full Stack Developer",
        "category": "Technology",
        "level": "Beginner to Advanced",
        "description": "Learn to build complete web applications, from user interface to backend.",
        "duration": "8–12 months",
        "steps": [
            {
                "title": "Web foundations",
                "topics": [
                    "How the web works",
                    "HTML",
                    "CSS",
                    "Responsive design",
                    "JavaScript basics",
                    "DOM manipulation"
                ],
                "project": "Build a responsive personal portfolio."
            },
            {
                "title": "Frontend development",
                "topics": [
                    "Modern JavaScript",
                    "Async and await",
                    "Fetch API",
                    "React fundamentals",
                    "Components",
                    "State and props"
                ],
                "project": "Build a task manager with a responsive interface."
            },
            {
                "title": "Backend development",
                "topics": [
                    "Python or JavaScript backend",
                    "Flask or Express",
                    "REST APIs",
                    "Validation",
                    "Error handling"
                ],
                "project": "Create a REST API for a notes application."
            },
            {
                "title": "Databases",
                "topics": [
                    "SQL",
                    "SQLite",
                    "PostgreSQL",
                    "Database design",
                    "CRUD operations",
                    "Authentication concepts"
                ],
                "project": "Connect your application to a database."
            },
            {
                "title": "Professional workflow",
                "topics": [
                    "Git",
                    "GitHub",
                    "Testing",
                    "Environment variables",
                    "Security basics",
                    "Deployment"
                ],
                "project": "Deploy a full-stack application with documentation."
            }
        ],
        "skills": [
            "HTML", "CSS", "JavaScript", "React",
            "Python or Node.js", "Flask or Express",
            "SQL", "Git", "REST APIs"
        ],
        "roles": [
            "Frontend Developer",
            "Backend Developer",
            "Full Stack Developer",
            "Web Application Developer"
        ]
    },

    "software": {
        "id": "software",
        "title": "Software Engineer",
        "category": "Technology",
        "level": "Beginner to Advanced",
        "description": "Develop problem-solving, programming, data structures, and software design skills.",
        "duration": "12–18 months",
        "steps": [
            {
                "title": "Programming fundamentals",
                "topics": [
                    "C or Python",
                    "Variables",
                    "Conditions",
                    "Loops",
                    "Functions",
                    "Arrays",
                    "Pointers or references"
                ],
                "project": "Build a console-based library management program."
            },
            {
                "title": "Data structures and algorithms",
                "topics": [
                    "Arrays",
                    "Strings",
                    "Linked lists",
                    "Stacks",
                    "Queues",
                    "Trees",
                    "Graphs",
                    "Sorting",
                    "Searching",
                    "Complexity"
                ],
                "project": "Solve and document beginner algorithm problems."
            },
            {
                "title": "Object-oriented programming",
                "topics": [
                    "Classes",
                    "Objects",
                    "Encapsulation",
                    "Inheritance",
                    "Polymorphism",
                    "Abstraction"
                ],
                "project": "Build an object-oriented banking simulation."
            },
            {
                "title": "Databases and development",
                "topics": [
                    "SQL",
                    "Database design",
                    "APIs",
                    "Testing",
                    "Debugging",
                    "Operating system fundamentals"
                ],
                "project": "Build an application with persistent database storage."
            },
            {
                "title": "Software engineering practice",
                "topics": [
                    "Git",
                    "Code reviews",
                    "Design patterns",
                    "System design basics",
                    "Documentation",
                    "Deployment"
                ],
                "project": "Build and publish a complete team-style project."
            }
        ],
        "skills": [
            "C or Python", "Java or C++", "DSA",
            "OOP", "SQL", "Git", "Testing", "Problem solving"
        ],
        "roles": [
            "Software Engineer",
            "Application Developer",
            "Backend Developer",
            "Graduate Engineer Trainee"
        ]
    },

    "cybersecurity": {
        "id": "cybersecurity",
        "title": "Cybersecurity",
        "category": "Technology",
        "level": "Beginner to Advanced",
        "description": "Understand systems, networks, security principles, and defensive practices.",
        "duration": "10–18 months",
        "steps": [
            {
                "title": "Computer foundations",
                "topics": [
                    "Operating systems",
                    "Linux basics",
                    "Files and permissions",
                    "Command line",
                    "Computer architecture"
                ],
                "project": "Create a personal Linux command reference."
            },
            {
                "title": "Networking foundations",
                "topics": [
                    "IP addresses",
                    "DNS",
                    "HTTP and HTTPS",
                    "Ports",
                    "TCP and UDP",
                    "Firewalls"
                ],
                "project": "Draw and explain a basic home network."
            },
            {
                "title": "Programming and scripting",
                "topics": [
                    "Python basics",
                    "Bash basics",
                    "Reading logs",
                    "Working with files",
                    "Automation fundamentals"
                ],
                "project": "Create a script that analyses sample system logs."
            },
            {
                "title": "Security fundamentals",
                "topics": [
                    "Confidentiality, integrity, availability",
                    "Authentication",
                    "Access control",
                    "Encryption concepts",
                    "Secure configuration",
                    "Threat modelling"
                ],
                "project": "Write a security checklist for your own demo application."
            },
            {
                "title": "Defensive security practice",
                "topics": [
                    "System monitoring",
                    "Log analysis",
                    "Incident response",
                    "Backups",
                    "Vulnerability management",
                    "Security reporting"
                ],
                "project": "Analyse a provided practice log and write a defensive report."
            }
        ],
        "skills": [
            "Networking", "Linux", "Python",
            "Security fundamentals", "Log analysis",
            "Risk assessment", "Documentation"
        ],
        "roles": [
            "Security Analyst",
            "SOC Analyst Trainee",
            "IT Security Associate",
            "Security Support Engineer"
        ]
    },

    "agriculture": {
        "id": "agriculture",
        "title": "Agriculture Technology",
        "category": "Agriculture",
        "level": "Beginner to Advanced",
        "description": "Explore modern agriculture, data, automation, sensors, and sustainable farming.",
        "duration": "8–15 months",
        "steps": [
            {
                "title": "Agriculture foundations",
                "topics": [
                    "Soil basics",
                    "Crop science",
                    "Water management",
                    "Plant nutrition",
                    "Pest management",
                    "Sustainable farming"
                ],
                "project": "Prepare a crop information guide for one local crop."
            },
            {
                "title": "Technology foundations",
                "topics": [
                    "Computer basics",
                    "Python basics",
                    "Spreadsheets",
                    "Data collection",
                    "Internet of Things concepts"
                ],
                "project": "Create a simple crop expense and yield tracker."
            },
            {
                "title": "Sensors and data",
                "topics": [
                    "Soil moisture sensors",
                    "Temperature sensors",
                    "Sensor data",
                    "Data visualisation",
                    "Basic electronics"
                ],
                "project": "Design a safe soil-moisture monitoring prototype."
            },
            {
                "title": "Smart agriculture",
                "topics": [
                    "Automated irrigation concepts",
                    "Weather data",
                    "Remote sensing basics",
                    "GIS concepts",
                    "Agricultural data analysis"
                ],
                "project": "Create a dashboard using sample weather and soil data."
            },
            {
                "title": "Applied project",
                "topics": [
                    "Problem definition",
                    "Prototype design",
                    "Testing",
                    "Cost estimation",
                    "Documentation",
                    "User feedback"
                ],
                "project": "Develop and document a small smart-agriculture prototype."
            }
        ],
        "skills": [
            "Agriculture fundamentals", "Python", "Data analysis",
            "Sensors", "IoT concepts", "GIS basics", "Communication"
        ],
        "roles": [
            "Agritech Associate",
            "Agriculture Data Assistant",
            "IoT Support Associate",
            "Field Technology Assistant"
        ]
    }
}


# ============================================================
# DATABASE
# ============================================================

def get_db():
    if "db_connection" not in g:
        connection = sqlite3.connect(DB_PATH, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        g.db_connection = connection

    return g.db_connection


@app.teardown_appcontext
def close_db(exception=None):
    connection = g.pop("db_connection", None)

    if connection is not None:
        if exception is not None:
            connection.rollback()

        connection.close()


def init_db():
    connection = sqlite3.connect(DB_PATH, timeout=15)

    try:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS chats (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL DEFAULT 'New chat',
                messages TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS progress (
                item_id TEXT PRIMARY KEY,
                completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
        """)

        connection.commit()

    finally:
        connection.close()


# ============================================================
# HELPERS
# ============================================================

def error_response(message, status=400):
    return jsonify({
        "success": False,
        "error": message
    }), status


def parse_json_object():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return None

    return data


def clean_text(value, max_length=4000):
    if not isinstance(value, str):
        return ""

    return value.strip()[:max_length]


def valid_chat_id(value):
    try:
        chat_id = int(value)
        return chat_id if chat_id > 0 else None

    except (TypeError, ValueError):
        return None


def get_all_roadmap_task_ids():
    """
    Generate the valid task IDs from the actual roadmap data.
    Each topic and project receives a stable ID.
    """
    valid_ids = set()

    for career_id, career in CAREERS.items():
        for step_index, step in enumerate(career["steps"]):
            for topic_index, _ in enumerate(step["topics"]):
                valid_ids.add(
                    f"{career_id}-step-{step_index}-topic-{topic_index}"
                )

            if step.get("project"):
                valid_ids.add(
                    f"{career_id}-step-{step_index}-project"
                )

    return valid_ids


def get_progress_summary():
    rows = get_db().execute("""
        SELECT item_id, completed, updated_at
        FROM progress
        ORDER BY updated_at DESC
    """).fetchall()

    items = [
        {
            "item_id": row["item_id"],
            "completed": bool(row["completed"]),
            "updated_at": row["updated_at"]
        }
        for row in rows
    ]

    tracked = len(items)
    completed = sum(1 for item in items if item["completed"])

    percentage = (
        round((completed / tracked) * 100)
        if tracked else 0
    )

    return {
        "items": items,
        "completed": completed,
        "tracked": tracked,
        "percentage": percentage
    }


# ============================================================
# WEBSITE ROUTES
# ============================================================

@app.get("/")
def home():
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/style.css")
def stylesheet():
    return send_from_directory(BASE_DIR, "style.css")


@app.get("/api/health")
def health():
    return jsonify({
        "success": True,
        "app": "TINA",
        "ai_configured": client is not None,
        "model": GROQ_MODEL if client else None,
        "database": "SQLite"
    })


# ============================================================
# CAREER ROUTES
# ============================================================

@app.get("/api/careers")
def get_careers():
    return jsonify({
        "success": True,
        "careers": list(CAREERS.values())
    })


@app.get("/api/careers/<career_id>")
def get_career(career_id):
    career = CAREERS.get(career_id.lower())

    if career is None:
        return error_response(
            "Career roadmap not found.",
            404
        )

    return jsonify({
        "success": True,
        "career": career
    })


# ============================================================
# AI CHAT ROUTE
# ============================================================

@app.post("/api/chat")
def chat():
    if client is None:
        return error_response(
            "The AI service is not configured. Add GROQ_API_KEY to your .env file.",
            503
        )

    data = parse_json_object()

    if data is None:
        return error_response("Send a valid JSON request.")

    raw_message = data.get("message")

    if not isinstance(raw_message, str):
        return error_response("Please enter a valid message.")

    if len(raw_message) > 4000:
        return error_response("Your message is too long.")

    message = raw_message.strip()

    if not message:
        return error_response("Please enter a message.")

    raw_history = data.get("history", [])

    if not isinstance(raw_history, list):
        raw_history = []

    messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        }
    ]

    for item in raw_history[-12:]:
        if not isinstance(item, dict):
            continue

        role = item.get("role")
        content = clean_text(item.get("content"), 4000)

        if role in ("user", "assistant") and content:
            messages.append({
                "role": role,
                "content": content
            })

    messages.append({
        "role": "user",
        "content": message
    })

    try:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=messages,
            max_completion_tokens=1600,
            temperature=0.6
        )

        answer = completion.choices[0].message.content or ""
        answer = answer.strip()

        if not answer:
            return error_response(
                "TINA received an empty response. Please try again.",
                502
            )

        return jsonify({
            "success": True,
            "reply": answer,
            "model": GROQ_MODEL
        })

    except APIError:
        app.logger.exception("Groq API request failed")

        return error_response(
            "The AI provider could not complete your request. Please try again.",
            502
        )

    except Exception:
        app.logger.exception("Unexpected chat error")

        return error_response(
            "Something went wrong while generating the response.",
            500
        )


# ============================================================
# SAVED CHAT ROUTES
# ============================================================

@app.get("/api/chats")
def list_chats():
    rows = get_db().execute("""
        SELECT id, title, created_at, updated_at
        FROM chats
        ORDER BY updated_at DESC
        LIMIT 100
    """).fetchall()

    return jsonify({
        "success": True,
        "chats": [dict(row) for row in rows]
    })


@app.post("/api/chats")
def save_chat():
    data = parse_json_object()

    if data is None:
        return error_response("Send a valid JSON request.")

    title = clean_text(data.get("title"), 120) or "New chat"
    messages = data.get("messages", [])

    if not isinstance(messages, list):
        return error_response("Messages must be a list.")

    if len(messages) > 100:
        return error_response(
            "A chat cannot contain more than 100 messages."
        )

    safe_messages = []

    for item in messages:
        if not isinstance(item, dict):
            continue

        role = item.get("role")
        content = clean_text(item.get("content"), 4000)

        if role in ("user", "assistant") and content:
            safe_messages.append({
                "role": role,
                "content": content
            })

    now = utc_now()
    connection = get_db()
    chat_id = valid_chat_id(data.get("id"))

    if chat_id:
        existing = connection.execute(
            "SELECT id FROM chats WHERE id = ?",
            (chat_id,)
        ).fetchone()

        if existing:
            connection.execute("""
                UPDATE chats
                SET title = ?, messages = ?, updated_at = ?
                WHERE id = ?
            """, (
                title,
                json.dumps(safe_messages),
                now,
                chat_id
            ))

            connection.commit()

            return jsonify({
                "success": True,
                "id": chat_id
            })

    cursor = connection.execute("""
        INSERT INTO chats (title, messages, created_at, updated_at)
        VALUES (?, ?, ?, ?)
    """, (
        title,
        json.dumps(safe_messages),
        now,
        now
    ))

    connection.commit()

    return jsonify({
        "success": True,
        "id": cursor.lastrowid
    }), 201


@app.get("/api/chats/<chat_id>")
def get_chat(chat_id):
    numeric_id = valid_chat_id(chat_id)

    if numeric_id is None:
        return error_response("Invalid chat ID.")

    row = get_db().execute(
        "SELECT * FROM chats WHERE id = ?",
        (numeric_id,)
    ).fetchone()

    if row is None:
        return error_response("Chat not found.", 404)

    try:
        messages = json.loads(row["messages"])

        if not isinstance(messages, list):
            messages = []

    except (TypeError, json.JSONDecodeError):
        messages = []

    return jsonify({
        "success": True,
        "chat": {
            "id": row["id"],
            "title": row["title"],
            "messages": messages,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"]
        }
    })


@app.delete("/api/chats/<chat_id>")
def delete_chat(chat_id):
    numeric_id = valid_chat_id(chat_id)

    if numeric_id is None:
        return error_response("Invalid chat ID.")

    connection = get_db()

    cursor = connection.execute(
        "DELETE FROM chats WHERE id = ?",
        (numeric_id,)
    )

    connection.commit()

    if cursor.rowcount == 0:
        return error_response("Chat not found.", 404)

    return jsonify({
        "success": True
    })


# ============================================================
# LEARNING PROGRESS ROUTES
# ============================================================

@app.get("/api/progress")
def get_progress():
    summary = get_progress_summary()

    return jsonify({
        "success": True,
        **summary
    })


@app.put("/api/progress/<path:item_id>")
def update_progress(item_id):
    item_id = clean_text(item_id, 200)

    if not item_id:
        return error_response(
            "A valid progress item ID is required."
        )

    if item_id not in get_all_roadmap_task_ids():
        return error_response(
            "This roadmap task does not exist.",
            404
        )

    data = parse_json_object()

    if data is None:
        return error_response("Send a valid JSON request.")

    completed = data.get("completed")

    if not isinstance(completed, bool):
        return error_response(
            "'completed' must be true or false."
        )

    connection = get_db()

    connection.execute("""
        INSERT INTO progress (item_id, completed, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(item_id) DO UPDATE SET
            completed = excluded.completed,
            updated_at = excluded.updated_at
    """, (
        item_id,
        int(completed),
        utc_now()
    ))

    connection.commit()

    return jsonify({
        "success": True,
        "item_id": item_id,
        "completed": completed,
        "progress": get_progress_summary()
    })


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(404)
def not_found(error):
    if request.path.startswith("/api/"):
        return error_response(
            "API endpoint not found.",
            404
        )

    return "Page not found.", 404


@app.errorhandler(413)
def request_too_large(error):
    return error_response(
        "Request is too large.",
        413
    )


@app.errorhandler(500)
def internal_error(error):
    app.logger.exception("Internal server error")

    if request.path.startswith("/api/"):
        return error_response(
            "An internal server error occurred.",
            500
        )

    return "An internal server error occurred.", 500


# ============================================================
# START APPLICATION
# ============================================================

init_db()


if __name__ == "__main__":
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))

    debug = os.getenv(
        "FLASK_DEBUG",
        "0"
    ).lower() in ("1", "true", "yes")

    app.run(
        host=host,
        port=port,
        debug=debug
    )