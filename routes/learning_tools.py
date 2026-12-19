"""Advanced student learning & career analysis routes (quiz, flowchart, PDF Q&A, resume skill-gap)."""

import importlib.util
from io import BytesIO
import re
from flask import Blueprint, current_app, jsonify, request

learning_tools_bp = Blueprint("learning_tools", __name__)

MAX_PDF_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_PDF_TEXT = 15000


def _error(message: str, status: int = 400, **extra):
    return jsonify({"success": False, "error": message, **extra}), status


def _clean(value, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def _pypdf_available() -> bool:
    return importlib.util.find_spec("pypdf") is not None


def _build_deterministic_flowchart(topic: str, steps=None) -> str:
    """Create a safe Mermaid flowchart string without executing user code."""
    clean_topic = re.sub(r'["\[\]{}<>]', "", topic)[:60] or "Topic"
    nodes = [re.sub(r'["\[\]{}<>]', "", str(s)).strip()[:50] for s in (steps or []) if str(s).strip()][:8]
    if not nodes:
        nodes = [
            "Understand fundamentals",
            "Learn key formulas or rules",
            "Study a worked example",
            "Practice exercises",
            "Review & self-test",
        ]
    lines = ["flowchart TD", f'    start(["{clean_topic}"])']
    prev = "start"
    for idx, label in enumerate(nodes, start=1):
        nid = f"s{idx}"
        lines.append(f'    {nid}["{idx}. {label}"]')
        lines.append(f"    {prev} --> {nid}")
        prev = nid
    lines.append(f'    done(["Mastery Check"])')
    lines.append(f"    {prev} --> done")
    return "\n".join(lines)


@learning_tools_bp.get("/api/learning/tools/status")
def learning_tools_status():
    return jsonify({
        "success": True,
        "quiz_ai_available": bool(current_app.extensions.get("tina_ai_client")),
        "flowchart_available": True,
        "pdf_parser_available": _pypdf_available(),
        "resume_analyzer_available": True,
    })


@learning_tools_bp.post("/api/learning/flowchart")
def generate_flowchart():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    topic = _clean(data.get("topic"), 120)
    if not topic:
        return _error("Provide a 'topic' for the flowchart.")
    steps = data.get("steps") if isinstance(data.get("steps"), list) else None
    mermaid = _build_deterministic_flowchart(topic, steps=steps)
    return jsonify({
        "success": True,
        "topic": topic,
        "format": "mermaid",
        "diagram": mermaid,
    })


@learning_tools_bp.post("/api/learning/quiz")
def generate_quiz():
    ai_client = current_app.extensions.get("tina_ai_client")
    if ai_client is None:
        return _error(
            "AI quiz generation requires GROQ_API_KEY in .env.",
            503,
        )
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    topic = _clean(data.get("topic"), 160)
    if not topic:
        return _error("Provide a 'topic' to generate a quiz.")
    difficulty = _clean(data.get("difficulty", "medium"), 20).lower()
    if difficulty not in ("easy", "medium", "hard"):
        difficulty = "medium"
    try:
        count = max(3, min(int(data.get("count", 5)), 10))
    except (TypeError, ValueError):
        count = 5
    language = _clean(data.get("language", "English"), 30) or "English"

    model = current_app.config.get("GROQ_MODEL", "openai/gpt-oss-20b")
    prompt = (
        f"Generate {count} accurate multiple-choice quiz questions about '{topic}' "
        f"at '{difficulty}' difficulty in {language}. "
        "For each question include 4 options (A-D), mark the correct answer clearly, "
        "and add a 1-sentence explanation."
    )
    try:
        completion = ai_client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You are an accurate educational quiz creator. Never invent false facts."},
                {"role": "user", "content": prompt},
            ],
            max_completion_tokens=1800,
            temperature=0.2,
        )
        content = (completion.choices[0].message.content or "").strip()
        if not content:
            return _error("Quiz generator returned an empty response.", 502)
        return jsonify({
            "success": True,
            "topic": topic,
            "difficulty": difficulty,
            "count": count,
            "language": language,
            "quiz": content,
        })
    except Exception:
        current_app.logger.exception("Quiz generation failed")
        return _error("Could not generate quiz right now.", 502)


@learning_tools_bp.post("/api/learning/pdf")
def analyze_pdf():
    uploaded = request.files.get("file") or request.files.get("pdf")
    if not uploaded:
        return _error("Please upload a PDF file.")
    pdf_bytes = uploaded.read(MAX_PDF_BYTES + 1)
    if not pdf_bytes:
        return _error("Uploaded PDF is empty.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        return _error("PDF exceeds the 5 MB limit.", 413)
    if not pdf_bytes.startswith(b"%PDF-"):
        return _error("File does not appear to be a valid PDF.")

    if not _pypdf_available():
        return _error(
            "PDF text extraction requires optional package 'pypdf' (see requirements-optional.txt).",
            503,
            missing_dependency="pypdf",
        )

    import pypdf  # type: ignore

    try:
        reader = pypdf.PdfReader(BytesIO(pdf_bytes))
        pages_text = []
        for page in reader.pages[:25]:
            pages_text.append(page.extract_text() or "")
        extracted = "\n".join(pages_text).strip()[:MAX_PDF_TEXT]
    except Exception:
        return _error("Could not parse this PDF file safely.", 400)

    question = _clean(request.form.get("question", ""), 1000)
    ai_answer = None
    ai_client = current_app.extensions.get("tina_ai_client")
    if question and ai_client is not None and extracted:
        model = current_app.config.get("GROQ_MODEL", "openai/gpt-oss-20b")
        try:
            completion = ai_client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "Answer strictly using the provided PDF text. Say clearly if the answer is not in the document."},
                    {"role": "user", "content": f"Document excerpt:\n{extracted[:6000]}\n\nQuestion: {question}"},
                ],
                max_completion_tokens=1500,
                temperature=0.1,
            )
            ai_answer = (completion.choices[0].message.content or "").strip()
        except Exception:
            ai_answer = None

    return jsonify({
        "success": True,
        "pages": len(reader.pages),
        "text_preview": extracted[:2500],
        "char_count": len(extracted),
        "answer": ai_answer,
    })


@learning_tools_bp.post("/api/careers/analyze-resume")
def analyze_resume():
    """Deterministic skill-gap analysis against real CAREERS roadmaps (never fabricates jobs)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    resume_text = _clean(data.get("resume_text"), 15000)
    if not resume_text:
        return _error("Paste your resume or skills summary as 'resume_text'.")
    career_id = _clean(data.get("career_id", "aiml"), 40).lower()

    careers = current_app.extensions.get("tina_careers") or {}
    target = careers.get(career_id)
    if target is None:
        return _error(f"Unknown career_id '{career_id}'.", 404)

    lowered = resume_text.lower()
    matched = [skill for skill in target["skills"] if skill.lower() in lowered]
    missing = [skill for skill in target["skills"] if skill.lower() not in lowered]
    match_pct = round((len(matched) / len(target["skills"])) * 100) if target["skills"] else 0

    return jsonify({
        "success": True,
        "career_id": career_id,
        "career_title": target["title"],
        "match_percentage": match_pct,
        "matched_skills": matched,
        "missing_skills": missing,
        "suggested_next_steps": [
            f"Study and build a small project demonstrating: {skill}" for skill in missing[:4]
        ],
        "note": "Skill-gap comparison uses literal keyword matching against the selected roadmap; review phrasing and context manually.",
    })
