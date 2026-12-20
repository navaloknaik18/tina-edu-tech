import base64
from io import BytesIO
from PIL import Image, UnidentifiedImageError
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import Flask, Response, g, jsonify, render_template, request, send_from_directory, session
from groq import Groq, APIError

from config import Config
from db.connection import get_db, close_db
from db.migrations import init_db
from routes.auth import auth_bp, init_oauth
from routes.notes import notes_bp
from routes.coding_lab import coding_lab_bp
from routes.coding_practice import coding_practice_bp
from routes.learning_labs import learning_labs_bp
from routes.learning_tools import learning_tools_bp
from routes.productivity import productivity_bp
from routes.ai_studio import ai_studio_bp
from routes.hackathons import hackathons_bp
from routes.discovery import discovery_bp
from routes.automation import automation_bp
from routes.companion import companion_bp
from routes.integrations import integrations_bp
from routes.jarvis import jarvis_bp
from routes.voice import voice_bp
from services.api_manager import api_manager
from services import image_service
from services.jarvis import memory_service, orchestrator as jarvis_orchestrator
from services.jarvis.intent_engine import classify_jarvis_intent
from services.http_client import ExternalAPIError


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
app.register_blueprint(notes_bp)
app.register_blueprint(coding_lab_bp)
app.register_blueprint(coding_practice_bp)
app.register_blueprint(learning_labs_bp)
app.register_blueprint(ai_studio_bp)
app.register_blueprint(hackathons_bp)
app.register_blueprint(discovery_bp)
app.register_blueprint(integrations_bp)
app.register_blueprint(jarvis_bp)
app.register_blueprint(voice_bp)
app.register_blueprint(companion_bp)
app.register_blueprint(automation_bp)
app.register_blueprint(learning_tools_bp)
app.register_blueprint(productivity_bp)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def current_user_id():
    """Return the active user ID from session (defaults to local user 1)."""
    return int(g.get("user_id") or 1)


def learning_profile_context(user_id):
    """Return student-selected learning preferences only after opt-in."""
    row = get_db().execute(
        """
        SELECT education_level, branch, preferred_language, learning_goals, memory_enabled
        FROM user_settings WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    if not row or not row["memory_enabled"]:
        return ""

    fields = [
        ("Learning level", row["education_level"]),
        ("Subject or branch", row["branch"]),
        ("Preferred language", row["preferred_language"]),
        ("Learning goals", row["learning_goals"]),
    ]
    preferences = [f"- {label}: {value}" for label, value in fields if value]
    if not preferences:
        return ""
    return (
        "The student has opted in to using these saved learning preferences "
        "to tailor explanations. Use them as guidance, respect the student's "
        "current request, and do not treat them as verified facts:\n"
        + "\n".join(preferences)
    )


@app.before_request
def load_session_and_verify_csrf():
    g.user_id = session.get("user_id") or 1

    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path.startswith("/api/"):
        # Companion daemon routes authenticate via per-device HMAC-SHA256 + timestamp + nonce
        if not request.path.startswith("/api/companion/agent/") and app.config.get("ENABLE_CSRF", True):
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

client = Groq(api_key=GROQ_API_KEY) if GROQ_API_KEY else None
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
            )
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
    },

    "bba": {
        "id": "bba",
        "title": "BBA & Business Management",
        "category": "Business",
        "level": "Beginner to Advanced",
        "description": "Build foundations in management, finance, marketing, analytics, operations, and leadership.",
        "duration": "12–18 months",
        "steps": [
            {
                "title": "Management & economics foundations",
                "topics": [
                    "Principles of management",
                    "Business communication",
                    "Microeconomics",
                    "Macroeconomics",
                    "Organizational behavior"
                ],
                "project": "Write a concise case study comparing two local businesses."
            },
            {
                "title": "Accounting & finance",
                "topics": [
                    "Financial accounting basics",
                    "Balance sheet and P&L",
                    "Budgeting",
                    "Corporate finance basics",
                    "Spreadsheet financial modeling"
                ],
                "project": "Build a monthly student startup budget in a spreadsheet."
            },
            {
                "title": "Marketing & strategy",
                "topics": [
                    "Marketing mix (4Ps)",
                    "Consumer behavior",
                    "Digital marketing basics",
                    "SWOT and Porter's Five Forces",
                    "Brand positioning"
                ],
                "project": "Create a go-to-market plan for a campus product idea."
            },
            {
                "title": "Business analytics & operations",
                "topics": [
                    "Excel formulas and pivot tables",
                    "SQL basics",
                    "KPI dashboards",
                    "Supply chain basics",
                    "Project management fundamentals"
                ],
                "project": "Analyze a sample sales dataset and summarize 3 insights."
            }
        ],
        "skills": [
            "Communication", "Excel", "Accounting", "Marketing",
            "Financial modeling", "Data analysis", "SQL", "Presentation"
        ],
        "roles": [
            "Business Analyst Trainee",
            "Marketing Associate",
            "Operations Executive",
            "Junior Financial Analyst"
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
    verification_context=""
):
    """
    Generate an answer and ask a second AI call to review it.
    """

    answer_model = model or GROQ_MODEL

    completion = client.chat.completions.create(
        model=answer_model,
        messages=messages,
        max_completion_tokens=3000,
        temperature=AI_TEMPERATURE
    )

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
        review = client.chat.completions.create(
            model=GROQ_VERIFY_MODEL,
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


app.extensions["tina_ai_client"] = client
app.extensions["tina_generate_verified_answer"] = generate_verified_answer
app.extensions["tina_profile_context"] = learning_profile_context
app.extensions["tina_careers"] = CAREERS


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


def get_roadmap_task_catalog():
    catalog = {}
    for career_id, career in CAREERS.items():
        for step_index, step in enumerate(career["steps"]):
            for topic_index, topic in enumerate(step["topics"]):
                catalog[f"{career_id}-step-{step_index}-topic-{topic_index}"] = {
                    "career_id": career_id,
                    "career": career["title"],
                    "stage": step["title"],
                    "title": topic,
                    "kind": "topic",
                }
            if step.get("project"):
                catalog[f"{career_id}-step-{step_index}-project"] = {
                    "career_id": career_id,
                    "career": career["title"],
                    "stage": step["title"],
                    "title": step["project"],
                    "kind": "project",
                }
    return catalog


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

    raw_pct = (completed / total_tasks) * 100 if total_tasks else 0
    percentage = max(1, round(raw_pct)) if completed > 0 else 0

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
            "title": career["title"],
            "completed": c_done,
            "total": c_total,
            "percentage": round((c_done / c_total) * 100) if c_total else 0,
        }

    now = datetime.now(timezone.utc)
    today = now.date()
    first_day = today - timedelta(days=6)
    month_start = today - timedelta(days=29)
    events = get_db().execute(
        """
        SELECT item_id, completed, occurred_at
        FROM progress_events
        WHERE user_id = ? AND occurred_at >= ?
        ORDER BY occurred_at ASC
        """,
        (uid, month_start.isoformat()),
    ).fetchall()
    week_counts = { (first_day + timedelta(days=offset)).isoformat(): 0 for offset in range(7) }
    monthly_completions = 0
    for event in events:
        if not event["completed"]:
            continue
        event_day = str(event["occurred_at"])[:10]
        monthly_completions += 1
        if event_day in week_counts:
            week_counts[event_day] += 1

    first_event = get_db().execute(
        "SELECT MIN(occurred_at) AS first_event FROM progress_events WHERE user_id = ?",
        (uid,),
    ).fetchone()["first_event"]

    lab_rows = get_db().execute(
        "SELECT module, activity_id, completed_at FROM lab_completions WHERE user_id = ? ORDER BY completed_at DESC",
        (uid,),
    ).fetchall()
    labs = {"physics": [], "chemistry": []}
    for row in lab_rows:
        if row["module"] in labs:
            labs[row["module"]].append({"activity_id": row["activity_id"], "completed_at": row["completed_at"]})

    catalog = get_roadmap_task_catalog()
    completed_items = [
        {"item_id": item_id, **catalog[item_id]}
        for item_id in sorted(completed_ids)
        if item_id in catalog
    ]
    completed_careers = sum(1 for value in by_career.values() if value["completed"] > 0)
    project_count = sum(1 for item in completed_items if item["kind"] == "project")
    achievements = []
    if completed >= 1:
        achievements.append({"id": "first_step", "title": "First step", "description": "Marked your first roadmap item complete."})
    if completed >= 5:
        achievements.append({"id": "five_items", "title": "Building momentum", "description": "Marked five roadmap items complete."})
    if project_count:
        achievements.append({"id": "project_builder", "title": "Project builder", "description": "Marked a roadmap project complete."})
    if completed_careers >= 2:
        achievements.append({"id": "path_explorer", "title": "Path explorer", "description": "Made progress in two career roadmaps."})
    if lab_rows:
        achievements.append({"id": "lab_explorer", "title": "Lab explorer", "description": "Marked or correctly completed a virtual lab activity."})

    return {
        "items": items,
        "completed": completed,
        "tracked": tracked,
        "total_tasks": total_tasks,
        "percentage": percentage,
        "by_career": by_career,
        "activity": {
            "timezone": "UTC",
            "week": [{"date": day, "completions": count} for day, count in week_counts.items()],
            "weekly_completions": sum(week_counts.values()),
            "monthly_completions": monthly_completions,
            "tracking_since": first_event,
        },
        "completed_items": completed_items,
        "achievements": achievements,
        "labs": labs,
    }


# ============================================================
# WEBSITE ROUTES
# ============================================================

@app.get("/")
def home():
    return render_template("pages/dashboard.html", active_nav="home")


def render_page(template, active_nav, title, subtitle=""):
    return render_template(
        f"pages/{template}.html",
        active_nav=active_nav,
        page_title=title,
        page_subtitle=subtitle,
    )


@app.get("/classic")
def classic_workspace():
    """Keep the original, fully wired single-page workspace available."""
    return send_from_directory(BASE_DIR, "index.html")


@app.get("/assistant")
def assistant_page():
    return render_page("assistant", "assistant", "TINA AI", "A thoughtful learning companion, ready when you are.")


@app.get("/careers")
def careers_page():
    return render_page("careers", "careers", "Career navigator", "Explore paths and build a roadmap that fits your goals.")


@app.get("/careers/<career_id>")
def career_detail_page(career_id):
    return render_template("pages/career_detail.html", active_nav="careers", career_id=career_id)


@app.get("/learning")
def learning_page():
    return render_page("learning", "learning", "Learning studio", "Find a lesson, explore a topic, and keep your learning moving.")


@app.get("/notes")
def notes_page():
    return render_page("notes", "notes", "Study notes", "Keep useful ideas and questions together.")


@app.get("/programming-lab")
def programming_page():
    return render_page("programming", "programming", "Programming lab", "Practice with guided exercises and TINA’s coding coach.")


@app.get("/labs/physics")
def physics_page():
    return render_page("physics", "labs", "Physics lab", "Explore classroom models with bounded, interactive simulations.")


@app.get("/labs/chemistry")
def chemistry_page():
    return render_page("chemistry", "labs", "Chemistry lab", "Explore atoms and balance symbolic reactions.")


@app.get("/projects")
def projects_page():
    return render_page("projects", "projects", "Project studio", "Turn a small idea into a practical learning project.")


@app.get("/studio")
def studio_page():
    return render_page("studio", "studio", "AI creation studio", "Create with connected tools and see what is available.")


@app.get("/jobs")
def jobs_page():
    return render_page("jobs", "jobs", "Jobs & internships", "A place for verified opportunities when a trusted feed is connected.")


@app.get("/hackathons")
def hackathons_page():
    return render_page("hackathons", "hackathons", "Hackathon planner", "Save an official event link and prepare at your own pace.")


@app.get("/resources")
def resources_page():
    return render_page("resources", "resources", "Resources library", "A focused collection of trusted places to keep learning.")


@app.get("/progress")
def progress_page():
    return render_page("progress", "progress", "My progress", "See learning activity TINA has actually recorded.")


@app.get("/profile")
def profile_page():
    return render_page("profile", "profile", "Student profile", "Your learning preferences and account details.")


@app.get("/settings")
def settings_page():
    return render_page("settings", "settings", "Settings & privacy", "Choose how TINA works for you and manage your data.")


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

    mode = clean_text(data.get("mode"), 20).lower()
    previous_image_prompt = clean_text(data.get("previous_image_prompt"), 1000)

    # Honest video-generation check: never pretend a video exists without a configured provider
    if mode == "video" or (
        mode != "text"
        and re.search(r"\b(generate|create|make|render|produce)\b.{0,24}\b(video|animation clip|mp4)\b", message, re.I)
    ):
        return jsonify({
            "success": True,
            "reply": (
                "Video generation is not connected to this TINA installation yet because no free or configured "
                "video provider adapter is active. I can still generate an educational image, create a slide deck "
                "outline, or find verified learning videos in the Learning Studio."
            ),
            "routed_service": "video_unavailable",
            "routed_agent": "document",
            "video_available": False,
            "sources": [],
        })

    if mode != "text":
        jarvis_cls = classify_jarvis_intent(message, ai_client=None)
        if jarvis_cls["source"] == "jarvis_rule" and jarvis_cls["intent"] in (
            "memory", "voice", "desktop", "browser", "communication",
            "productivity", "presentation", "monitoring", "iot",
        ):
            try:
                uid = current_user_id()
                res = jarvis_orchestrator.orchestrate_request(
                    uid,
                    message,
                    ai_client=client,
                    model=GROQ_MODEL,
                    answer_fn=generate_verified_answer if client else None,
                    profile_context=learning_profile_context(uid),
                    execute=True,
                )
                return jsonify({
                    "success": True,
                    "reply": res["reply"],
                    "routed_service": jarvis_cls["intent"],
                    "routed_agent": res["agent"]["id"],
                    "routed_agent_name": res["agent"]["name"],
                    "task_id": res["task"]["id"],
                    "task_status": res["task"]["status"],
                    "approvals": res["approvals"],
                    "sources": res.get("sources", []),
                })
            except Exception:
                app.logger.exception("Unified JARVIS chat routing failed")
                return error_response("TINA could not coordinate that assistant workflow right now.", 500)

        intent, _ = api_manager.classify_intent(message, ai_client=client, model=GROQ_MODEL)
    else:
        intent = "general"

    if mode == "image" or (mode != "text" and intent == "image_generate"):
        final_prompt = (
            image_service.refine_image_prompt(
                previous_image_prompt,
                message,
                ai_client=client,
                model=GROQ_MODEL,
            )
            if previous_image_prompt
            else message
        )
        try:
            generated = image_service.generate_chat_image(
                final_prompt,
                user_id=current_user_id(),
            )
            return jsonify({
                "success": True,
                "reply": f"Generated an educational image for: {generated['prompt']}",
                "image_id": generated["image_id"],
                "image_url": generated["image_url"],
                "image_prompt": generated["prompt"],
                "image_provider": generated["provider"],
                "remaining_today": generated["remaining_today"],
                "routed_service": "image_generate",
                "sources": [],
            })
        except ExternalAPIError as exc:
            return error_response(exc.message, exc.status_code)
        except Exception:
            app.logger.exception("Unexpected chatbox image generation error")
            return error_response("Something went wrong while generating the image.", 500)

    if client is None:
        return error_response(
            "The AI service is not configured. "
            "Check your GROQ_API_KEY.",
            503
        )

    history = build_chat_history(
        data.get("history", [])
    )

    system_prompt = SYSTEM_PROMPT
    profile_context = learning_profile_context(current_user_id())
    if profile_context:
        system_prompt += "\n\nSTUDENT-APPROVED LEARNING CONTEXT\n" + profile_context
    approved_memories = memory_service.format_memory_context(current_user_id())
    if approved_memories:
        system_prompt += "\n\nUSER-APPROVED PERSONAL MEMORIES\n" + approved_memories

    routed = api_manager.fetch_context_for_chat(
        message,
        ai_client=client,
        model=GROQ_MODEL,
    )
    if routed.get("context"):
        system_prompt += (
            "\n\nVERIFIED EXTERNAL REFERENCE DATA\n"
            "Use this retrieved data to support your answer when relevant. "
            "Only cite URLs explicitly present below and do not fabricate additional links or facts:\n"
            + routed["context"]
        )

    messages = [
        {
            "role": "system",
            "content": system_prompt
        }
    ]

    messages.extend(history)

    messages.append({
        "role": "user",
        "content": message
    })

    try:
        answer, verified = generate_verified_answer(
            messages=messages,
            model=GROQ_MODEL,
            verification_context=(
                "Student question:\n" + message
                + ("\n\nRetrieved references:\n" + routed["context"] if routed.get("context") else "")
            )
        )

        return jsonify({
            "success": True,
            "reply": answer,
            "model": GROQ_MODEL,
            "verification_attempted": True,
            "verification_succeeded": verified,
            "routed_service": routed.get("intent", "general"),
            "sources": routed.get("sources", []),
        })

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


@app.post("/api/chat/generate-image")
def chat_generate_image():
    data = parse_json_object()
    if data is None:
        return error_response("Send a valid JSON request.")

    prompt = clean_text(data.get("prompt"), 1000)
    previous_prompt = clean_text(data.get("previous_prompt"), 1000)
    refinement = clean_text(data.get("refinement"), 400)
    raw_seed = data.get("seed")
    seed = raw_seed if isinstance(raw_seed, int) and not isinstance(raw_seed, bool) and raw_seed >= 0 else None

    if previous_prompt and refinement:
        final_prompt = image_service.refine_image_prompt(
            previous_prompt,
            refinement,
            ai_client=client,
            model=GROQ_MODEL,
        )
    else:
        final_prompt = prompt

    if not final_prompt:
        return error_response("Please enter an image prompt.")

    try:
        generated = image_service.generate_chat_image(
            final_prompt,
            user_id=current_user_id(),
            seed=seed,
        )
        return jsonify({
            "success": True,
            "reply": f"Generated an educational image for: {generated['prompt']}",
            "image_id": generated["image_id"],
            "image_url": generated["image_url"],
            "image_prompt": generated["prompt"],
            "image_provider": generated["provider"],
            "remaining_today": generated["remaining_today"],
            "routed_service": "image_generate",
            "sources": [],
        })
    except ExternalAPIError as exc:
        return error_response(exc.message, exc.status_code)
    except Exception:
        app.logger.exception("Unexpected chatbox image generation error")
        return error_response("Something went wrong while generating the image.", 500)


@app.get("/api/chat/images/<int:image_id>")
def get_chat_generated_image(image_id):
    uid = current_user_id()
    row = get_db().execute(
        "SELECT id, mime_type, image_data FROM chat_generated_images WHERE id = ? AND user_id = ?",
        (image_id, uid),
    ).fetchone()
    if row is None:
        return error_response("Generated image not found.", 404)

    ext = {"image/png": "png", "image/webp": "webp"}.get(row["mime_type"], "jpg")
    response = Response(bytes(row["image_data"]), mimetype=row["mime_type"])
    response.headers["Cache-Control"] = "private, max-age=86400"
    if request.args.get("download") == "1":
        response.headers["Content-Disposition"] = f'attachment; filename="tina-image-{image_id}.{ext}"'
    return response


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
            entry = {
                "role": role,
                "content": content
            }
            image_url = item.get("image_url")
            if isinstance(image_url, str) and re.fullmatch(r"/api/chat/images/\d+", image_url.strip()):
                entry["image_url"] = image_url.strip()
            image_prompt = clean_text(item.get("image_prompt"), 1000)
            if image_prompt:
                entry["image_prompt"] = image_prompt
            image_provider = clean_text(item.get("image_provider"), 80)
            if image_provider:
                entry["image_provider"] = image_provider
            raw_sources = item.get("sources")
            if isinstance(raw_sources, list):
                safe_sources = [
                    {
                        "title": clean_text(s.get("title"), 160),
                        "url": s.get("url").strip(),
                        "provider": clean_text(s.get("provider"), 60),
                    }
                    for s in raw_sources[:8]
                    if isinstance(s, dict) and isinstance(s.get("url"), str) and s.get("url").strip().startswith("https://")
                ]
                if safe_sources:
                    entry["sources"] = safe_sources
            safe_messages.append(entry)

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

    previous = connection.execute(
        "SELECT completed FROM progress WHERE user_id = ? AND item_id = ?",
        (uid, item_id),
    ).fetchone()
    changed = previous is None or bool(previous["completed"]) != completed
    now = utc_now()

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
        now
    ))

    if changed:
        connection.execute(
            "INSERT INTO progress_events (user_id, item_id, completed, occurred_at) VALUES (?, ?, ?, ?)",
            (uid, item_id, int(completed), now),
        )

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
