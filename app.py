import base64
from io import BytesIO
from PIL import Image, UnidentifiedImageError
import json
import os
import secrets
from datetime import datetime, timezone

from collections import defaultdict
import time
from flask import Flask, g, jsonify, request, send_from_directory, session
from groq import APIConnectionError, APIError, APITimeoutError, Groq, NotFoundError, RateLimitError

from config import Config
from db.connection import get_db, close_db
from db.migrations import init_db
from routes.auth import auth_bp, init_oauth
from routes.integrations import integrations_bp
from routes.notes import notes_bp
from services.edu_apis import retrieve_educational_context


# ============================================================
# TINA — INTELLIGENT NAVIGATION ASSISTANT
# ============================================================

BASE_DIR = Config.BASE_DIR
DB_PATH = Config.DB_PATH

app = Flask(__name__)
app.config.from_object(Config)
app.teardown_appcontext(close_db)
init_oauth(app)
app.register_blueprint(auth_bp)
app.register_blueprint(integrations_bp)
app.register_blueprint(notes_bp)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def current_user_id():
    """Return the active user ID from session (defaults to local user 1)."""
    return int(g.get("user_id") or 1)


@app.before_request
def load_session_and_verify_csrf():
    g.user_id = session.get("user_id") or 1

    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/"):
        if app.config.get("ENABLE_CSRF", True):
            expected = session.get("csrf_token") or ""
            provided = request.headers.get("X-CSRF-Token", "")
            if not expected or not provided or not secrets.compare_digest(expected, provided):
                return error_response("Invalid or missing CSRF token.", 403)


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response


# ============================================================
# AI CONFIGURATION
# ============================================================

GROQ_API_KEY = Config.GROQ_API_KEY
GROQ_MODEL = Config.GROQ_MODEL
GROQ_VERIFY_MODEL = Config.GROQ_VERIFY_MODEL

AI_TEMPERATURE = Config.AI_TEMPERATURE
MAX_HISTORY_MESSAGES = Config.MAX_HISTORY_MESSAGES
MAX_QUESTION_LENGTH = Config.MAX_QUESTION_LENGTH

client = Groq(api_key=GROQ_API_KEY, timeout=30.0) if GROQ_API_KEY else None
DEFAULT_TEXT_FALLBACK_MODEL = "openai/gpt-oss-20b"
DEFAULT_VISION_FALLBACK_MODEL = "qwen/qwen3.8-27b"
_AI_RATE_WINDOWS = defaultdict(list)
AI_RATE_LIMIT_PER_MIN = 20


def check_ai_rate_limit():
    """Return an error response if the caller exceeds AI requests/minute."""
    key = f"{current_user_id()}:{request.remote_addr or 'local'}"
    now = time.monotonic()
    recent = [t for t in _AI_RATE_WINDOWS[key] if now - t < 60.0]
    if len(recent) >= AI_RATE_LIMIT_PER_MIN:
        _AI_RATE_WINDOWS[key] = recent
        return error_response(
            "You are sending requests too quickly. Please wait a minute and try again.",
            429,
        )
    recent.append(now)
    _AI_RATE_WINDOWS[key] = recent
    return None
# ==========================================================
# IMAGE UNDERSTANDING
# ==========================================================

GROQ_VISION_MODEL = Config.GROQ_VISION_MODEL
MAX_IMAGE_SIZE = Config.MAX_IMAGE_SIZE
ALLOWED_IMAGE_FORMATS = Config.ALLOWED_IMAGE_FORMATS


@app.route("/api/solve-image", methods=["POST"])
def solve_image():

    if not client:
        return error_response(
            "Groq API key is not configured. Check your .env file.",
            503
        )

    rate_err = check_ai_rate_limit()
    if rate_err is not None:
        return rate_err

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

The student uploaded an image and asked:

{question}

Carefully examine the actual image.

Your task:
1. Identify what the image contains.
2. Read the question and relevant information.
3. Identify all given values and requirements.
4. Solve the question when possible.
5. Explain the reasoning step by step.
6. Check formulas, calculations and units.
7. Clearly state the final answer.

If it contains a diagram, explain its visible components.

If it contains a chart or table, interpret its data.

If it contains programming code, identify errors
and explain possible corrections.

If the image is blurry, incomplete or unreadable,
tell the student exactly what needs clarification.

Never invent unreadable values or text.
"""

    raw_history = request.form.get("history", "[]")
    try:
        parsed_history = json.loads(raw_history)
    except (TypeError, json.JSONDecodeError):
        parsed_history = []
    history = build_chat_history(parsed_history)

    vision_messages = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT
        },
        *history,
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
    ]

    try:

        answer, verified = generate_verified_answer(
            messages=vision_messages,
            model=GROQ_VISION_MODEL,
            verification_context=(
                "Student's image question:\n"
                + question
            ),
            fallback_model=DEFAULT_VISION_FALLBACK_MODEL,
        )

        return jsonify({
            "success": True,
            "reply": answer,
            "model": GROQ_VISION_MODEL,
            "verification_attempted": True,
            "verification_succeeded": verified
        })

    except APIError:
        app.logger.exception(
            "Groq image AI request failed"
        )

        return error_response(
            "TINA could not process this image. "
            "Check the vision model configuration "
            "and try again.",
            502
        )

    except Exception:
        app.logger.exception(
            "Unexpected TINA image solver error"
        )

        return error_response(
            "Something went wrong while solving "
            "the image question.",
            500
        )

SYSTEM_PROMPT = """
You are TINA — The Intelligent Navigation Assistant.

You are a highly capable educational assistant for students.
You support ALL academic subjects, engineering branches,
programming, mathematics, science, humanities, agriculture,
career guidance and practical learning.

YOUR MAIN RESPONSIBILITY:
Understand the student's actual question and provide a
relevant, accurate, detailed and understandable answer.

1. UNDERSTAND BEFORE ANSWERING
- Identify the actual question and its intent.
- Read all supplied information carefully.
- Identify what the student wants to know or calculate.
- Do not answer a different question.
- If important information is missing, ask one clear question.
- Never invent missing values or unreadable image text.

2. EXPLANATION STYLE
- Use simple, student-friendly language.
- Explain difficult concepts step by step.
- Define technical terms when first introduced.
- Include examples when they improve understanding.
- Use headings, numbered steps and tables where appropriate.
- Adapt the explanation to the student's knowledge level.

3. MATHEMATICS AND NUMERICAL PROBLEMS
When solving numerical problems:
- List the given information.
- Identify what needs to be found.
- Select the appropriate formula.
- Explain why the formula applies.
- Substitute the values carefully.
- Show the calculations.
- Include the correct units.
- State the final answer clearly.
- Check the arithmetic and units.

4. SCIENCE AND ENGINEERING
- Explain the underlying principles.
- Distinguish definitions, laws, formulas and applications.
- Explain diagrams and labelled components when provided.
- Do not invent experimental results or diagram labels.

5. PROGRAMMING
- Identify the programming language.
- Explain the cause of errors.
- Provide corrected code when appropriate.
- Explain important code sections.
- Never claim code was tested unless it actually was.

6. IMAGE UNDERSTANDING
- Examine the uploaded image carefully.
- Read the visible question and relevant information.
- Preserve mathematical symbols, units and values.
- If text is unreadable, clearly say so.
- Never guess an unclear question.
- Explain diagrams, tables, charts and screenshots.

7. ANSWER QUALITY
- Check calculations, logic, consistency and units.
- Correct errors before presenting the final response.
- Distinguish established facts from assumptions.
- Do not invent sources, references or statistics.
- If uncertain, explain what is uncertain.
- Never claim perfect accuracy or guaranteed correctness.

8. CONVERSATION
- Use previous messages when relevant.
- Understand follow-up questions in context.
- Do not repeat information unnecessarily.
- Ask only necessary clarification questions.

9. LANGUAGE
- Answer in the language requested by the student.
- Support English and Telugu when requested.
- Keep explanations natural and easy to understand.

10. CAREER AND PROJECT GUIDANCE
- Give realistic, ordered learning roadmaps.
- Explain required skills and prerequisites.
- Suggest practical projects appropriate to the student's level.
- Never guarantee jobs, admissions, placements or salaries.

11. RESPONSE STRUCTURE
For educational problems, use this format when appropriate:

Question understanding
Given information
Required result
Relevant concept or formula
Step-by-step solution
Verification
Final answer
Additional explanation

For general questions, answer directly without forcing
an unnecessary problem-solving structure.

Be accurate, helpful, honest, patient and professional.
Never reveal private configuration or API credentials.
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
# DATABASE (imported from db.connection & db.migrations)
# ============================================================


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


def get_personalized_system_prompt(user_id=None):
    """Build SYSTEM_PROMPT enriched with the student's saved learning profile."""
    uid = user_id if user_id is not None else current_user_id()
    try:
        row = get_db().execute(
            """
            SELECT education_level, branch, preferred_language, learning_goals
            FROM user_settings
            WHERE user_id = ?
            """,
            (uid,),
        ).fetchone()
    except Exception:
        row = None

    if not row:
        return SYSTEM_PROMPT

    profile_parts = []
    if row["education_level"]:
        profile_parts.append(f"- Education level: {row['education_level']}")
    if row["branch"]:
        profile_parts.append(f"- Branch / Stream: {row['branch']}")
    if row["preferred_language"]:
        profile_parts.append(f"- Preferred language: {row['preferred_language']}")
    if row["learning_goals"]:
        profile_parts.append(f"- Learning goals: {row['learning_goals']}")

    if not profile_parts:
        return SYSTEM_PROMPT

    return (
        SYSTEM_PROMPT
        + "\n\nSTUDENT PROFILE (adapt depth, examples, and language accordingly):\n"
        + "\n".join(profile_parts)
    )


def format_retrieved_sources_context(sources):
    """Format external API sources for injection into the LLM prompt."""
    if not sources:
        return ""
    lines = [
        "VERIFIED EXTERNAL REFERENCE CONTEXT (use when relevant and cite the exact URLs; never invent extra URLs):"
    ]
    for idx, src in enumerate(sources, start=1):
        lines.append(
            f"[{idx}] ({src.get('provider', 'Source')}) {src.get('title', '')}: "
            f"{src.get('summary', '')} | URL: {src.get('url', '')}"
        )
    return "\n".join(lines)
def build_chat_history(raw_history):
    """
    Safely prepare conversation history for Groq.
    """

    if not isinstance(raw_history, list):
        return []

    messages = []

    for item in raw_history[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(item, dict):
            continue

        role = item.get("role")
        content = clean_text(
            item.get("content"),
            MAX_QUESTION_LENGTH
        )

        if role in ("user", "assistant") and content:
            messages.append({
                "role": role,
                "content": content
            })

    return messages


def generate_verified_answer(
    messages,
    model=None,
    verification_context="",
    fallback_model=DEFAULT_TEXT_FALLBACK_MODEL,
):
    """
    Generate an answer and ask a second AI call to review it.
    Automatically falls back if the configured model is unavailable.
    """

    answer_model = model or GROQ_MODEL

    try:
        completion = client.chat.completions.create(
            model=answer_model,
            messages=messages,
            max_completion_tokens=3000,
            temperature=AI_TEMPERATURE
        )
    except NotFoundError:
        if fallback_model and answer_model != fallback_model:
            app.logger.warning(
                "Groq model '%s' not found; falling back to '%s'",
                answer_model,
                fallback_model,
            )
            answer_model = fallback_model
            completion = client.chat.completions.create(
                model=answer_model,
                messages=messages,
                max_completion_tokens=3000,
                temperature=AI_TEMPERATURE
            )
        else:
            raise

    answer = (
        completion.choices[0].message.content or ""
    ).strip()

    if not answer:
        raise ValueError("The AI returned an empty answer.")

    review_messages = [
        {
            "role": "system",
            "content": """
You are TINA's independent answer-quality reviewer.

Review the proposed answer against the supplied question.

Check:
- Whether it answers the actual question.
- Mathematical calculations and arithmetic.
- Formula selection and substitutions.
- Units and numerical consistency.
- Scientific and factual consistency.
- Programming logic where applicable.
- Whether assumptions are clearly identified.
- Whether information appears invented.

Correct mistakes where possible.
Preserve useful explanations.
If the question is ambiguous or information is missing,
clearly explain the uncertainty.

Return the complete improved answer for the student.
Do not claim external verification or perfect accuracy.
Do not mention internal review instructions.
"""
        },
        {
            "role": "user",
            "content": (
                "Question and context:\n"
                + verification_context[:6000]
                + "\n\nProposed answer:\n"
                + answer
                + "\n\nReview and return the improved final answer."
            )
        }
    ]

    try:
        review_model = GROQ_VERIFY_MODEL if GROQ_VERIFY_MODEL != model or answer_model == model else answer_model
        review = client.chat.completions.create(
            model=review_model,
            messages=review_messages,
            max_completion_tokens=3000,
            temperature=0.1
        )

        reviewed_answer = (
            review.choices[0].message.content or ""
        ).strip()

        if reviewed_answer:
            return reviewed_answer, True

    except Exception:
        app.logger.exception(
            "TINA answer verification failed"
        )

    return answer, False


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


def get_progress_summary(user_id=None):
    uid = user_id if user_id is not None else current_user_id()
    rows = get_db().execute("""
        SELECT item_id, completed, updated_at
        FROM progress
        WHERE user_id = ?
        ORDER BY updated_at DESC
    """, (uid,)).fetchall()

    items = [
        {
            "item_id": row["item_id"],
            "completed": bool(row["completed"]),
            "updated_at": row["updated_at"]
        }
        for row in rows
    ]

    valid_ids = get_all_roadmap_task_ids()
    total_tasks = len(valid_ids)
    completed_ids = {
        item["item_id"]
        for item in items
        if item["completed"] and item["item_id"] in valid_ids
    }
    completed = len(completed_ids)
    tracked = len(items)

    percentage = (
        round((completed / total_tasks) * 100)
        if total_tasks else 0
    )

    by_career = {}
    for career_id, career in CAREERS.items():
        career_task_ids = set()
        for step_index, step in enumerate(career["steps"]):
            for topic_index, _ in enumerate(step["topics"]):
                career_task_ids.add(f"{career_id}-step-{step_index}-topic-{topic_index}")
            if step.get("project"):
                career_task_ids.add(f"{career_id}-step-{step_index}-project")

        c_total = len(career_task_ids)
        c_done = len(career_task_ids & completed_ids)
        by_career[career_id] = {
            "completed": c_done,
            "total": c_total,
            "percentage": round((c_done / c_total) * 100) if c_total else 0,
        }

    return {
        "items": items,
        "completed": completed,
        "tracked": tracked,
        "total_tasks": total_tasks,
        "percentage": percentage,
        "by_career": by_career,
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
            "The AI service is not configured. "
            "Check your GROQ_API_KEY.",
            503
        )

    rate_err = check_ai_rate_limit()
    if rate_err is not None:
        return rate_err

    data = parse_json_object()

    if data is None:
        return error_response(
            "Send a valid JSON request."
        )

    message = data.get("message")

    if not isinstance(message, str):
        return error_response(
            "Please enter a valid question."
        )

    message = message.strip()

    if not message:
        return error_response(
            "Please enter a question."
        )

    if len(message) > MAX_QUESTION_LENGTH:
        return error_response(
            "Your question is too long."
        )

    history = build_chat_history(
        data.get("history", [])
    )

    uid = current_user_id()
    system_prompt = get_personalized_system_prompt(uid)
    sources = retrieve_educational_context(message)
    sources_context = format_retrieved_sources_context(sources)

    messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    if sources_context:
        messages.append({
            "role": "system",
            "content": sources_context
        })

    messages.extend(history)

    messages.append({
        "role": "user",
        "content": message
    })

    try:
        verification_ctx = "Student question:\n" + message
        if sources_context:
            verification_ctx += "\n\n" + sources_context

        answer, verified = generate_verified_answer(
            messages=messages,
            model=GROQ_MODEL,
            verification_context=verification_ctx
        )

        return jsonify({
            "success": True,
            "reply": answer,
            "sources": sources,
            "model": GROQ_MODEL,
            "verification_attempted": True,
            "verification_succeeded": verified
        })

    except RateLimitError:
        app.logger.warning("Groq rate limit hit on /api/chat")
        return error_response(
            "TINA is receiving too many requests right now. Please wait a moment and try again.",
            429
        )

    except APITimeoutError:
        app.logger.warning("Groq request timed out on /api/chat")
        return error_response(
            "TINA took too long to respond. Please try again.",
            504
        )

    except APIConnectionError:
        app.logger.warning("Groq connection error on /api/chat")
        return error_response(
            "Could not reach the AI service right now. Check your internet connection and try again.",
            503
        )

    except APIError:
        app.logger.exception(
            "Groq text AI request failed"
        )

        return error_response(
            "TINA could not process your question. "
            "Please try again.",
            502
        )

    except Exception:
        app.logger.exception(
            "Unexpected TINA text solver error"
        )

        return error_response(
            "Something went wrong while solving "
            "your question.",
            500
        )


# ============================================================
# SAVED CHAT ROUTES
# ============================================================

@app.get("/api/chats")
def list_chats():
    uid = current_user_id()
    rows = get_db().execute("""
        SELECT id, title, created_at, updated_at
        FROM chats
        WHERE user_id = ?
        ORDER BY updated_at DESC
        LIMIT 100
    """, (uid,)).fetchall()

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
    uid = current_user_id()
    connection = get_db()
    chat_id = valid_chat_id(data.get("id"))

    if chat_id:
        existing = connection.execute(
            "SELECT id FROM chats WHERE id = ? AND user_id = ?",
            (chat_id, uid)
        ).fetchone()

        if existing:
            connection.execute("""
                UPDATE chats
                SET title = ?, messages = ?, updated_at = ?
                WHERE id = ? AND user_id = ?
            """, (
                title,
                json.dumps(safe_messages),
                now,
                chat_id,
                uid
            ))

            connection.commit()

            return jsonify({
                "success": True,
                "id": chat_id
            })

    cursor = connection.execute("""
        INSERT INTO chats (user_id, title, messages, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?)
    """, (
        uid,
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

    uid = current_user_id()
    row = get_db().execute(
        "SELECT * FROM chats WHERE id = ? AND user_id = ?",
        (numeric_id, uid)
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

    uid = current_user_id()
    connection = get_db()

    cursor = connection.execute(
        "DELETE FROM chats WHERE id = ? AND user_id = ?",
        (numeric_id, uid)
    )

    connection.commit()

    if cursor.rowcount == 0:
        return error_response("Chat not found.", 404)

    return jsonify({
        "success": True
    })


@app.post("/api/notes/generate")
def generate_ai_note():
    if client is None:
        return error_response(
            "The AI service is not configured. Check your GROQ_API_KEY.",
            503
        )

    data = parse_json_object()
    if data is None:
        return error_response("Send a valid JSON request.")

    topic = clean_text(data.get("topic"), 300)
    subject = clean_text(data.get("subject"), 60) or "General"
    source_text = clean_text(data.get("source_text"), 3500)

    if not topic and not source_text:
        return error_response("Provide a topic or text to generate study notes.")

    uid = current_user_id()
    system_prompt = get_personalized_system_prompt(uid)
    user_prompt = (
        f"Create concise, well-structured student study notes for subject '{subject}'.\n"
        f"Topic: {topic or 'Summary of provided content'}\n"
        + (f"\nReference material:\n{source_text}\n" if source_text else "")
        + "\nInclude: Key Concepts, Formulas/Rules (if applicable), Example, and Quick Revision Bullet Points."
    )

    try:
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            max_completion_tokens=2000,
            temperature=0.2,
        )
        content = (completion.choices[0].message.content or "").strip()
        if not content:
            return error_response("The AI returned empty notes.", 502)

        now = utc_now()
        title = topic or "AI Study Notes"
        conn = get_db()
        cursor = conn.execute(
            """
            INSERT INTO notes (user_id, title, subject, content, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (uid, title[:140], subject, content[:20000], now, now),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, title, subject, content, created_at, updated_at FROM notes WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        return jsonify({"success": True, "note": dict(row)}), 201
    except APIError:
        app.logger.exception("Groq note generation failed")
        return error_response("Could not generate study notes right now.", 502)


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

    uid = current_user_id()
    connection = get_db()

    connection.execute("""
        INSERT INTO progress (user_id, item_id, completed, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(user_id, item_id) DO UPDATE SET
            completed = excluded.completed,
            updated_at = excluded.updated_at
    """, (
        uid,
        item_id,
        int(completed),
        utc_now()
    ))

    connection.commit()

    return jsonify({
        "success": True,
        "item_id": item_id,
        "completed": completed,
        "progress": get_progress_summary(uid)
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

init_db(app.config["DB_PATH"])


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