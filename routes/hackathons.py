import json
from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import Blueprint, g, jsonify, request

from db.connection import get_db

hackathons_bp = Blueprint("hackathons", __name__)
MAX_FIELD = 4000
SOURCES = [
    {"name": "MLH Hackathons", "url": "https://mlh.com/seasons/2027/events", "description": "Major League Hacking's official event directory."},
    {"name": "Devpost Hackathons", "url": "https://devpost.com/hackathons", "description": "Hackathons listed on Devpost. Check each organizer page for current rules and dates."},
    {"name": "NASA Space Apps Challenge", "url": "https://www.spaceappschallenge.org/", "description": "NASA Space Apps' official challenge site."},
]
ALLOWED_HOSTS = {"mlh.io", "mlh.com", "devpost.com", "spaceappschallenge.org"}
STATUSES = {"saved", "preparing", "submitted", "closed"}
DEFAULT_CHECKLIST = [
    {"label": "Read the official eligibility and event rules", "done": False},
    {"label": "Confirm the deadline and time zone on the official page", "done": False},
    {"label": "Prepare a project idea and required materials", "done": False},
    {"label": "Review the draft with a trusted adult if needed", "done": False},
]


def _uid():
    return int(g.get("user_id") or 1)


def _error(message, status=400):
    return jsonify({"success": False, "error": message}), status


def _now():
    return datetime.now(timezone.utc).isoformat()


def _valid_url(value):
    if not isinstance(value, str) or len(value) > 1000:
        return False
    parsed = urlparse(value.strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    return (parsed.scheme == "https" and not parsed.username and not parsed.password
            and any(host == domain or host.endswith("." + domain) for domain in ALLOWED_HOSTS))


def _row_json(row):
    result = dict(row)
    try:
        result["checklist"] = json.loads(result["checklist"])
    except (TypeError, json.JSONDecodeError):
        result["checklist"] = []
    return result


@hackathons_bp.get("/api/hackathons/sources")
def sources():
    return jsonify({"success": True, "sources": SOURCES})


@hackathons_bp.get("/api/hackathons")
def list_hackathons():
    rows = get_db().execute(
        "SELECT * FROM hackathons WHERE user_id = ? ORDER BY updated_at DESC, id DESC", (_uid(),)
    ).fetchall()
    return jsonify({"success": True, "hackathons": [_row_json(row) for row in rows]})


@hackathons_bp.post("/api/hackathons")
def create_hackathon():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    title = data.get("title")
    source_url = data.get("source_url")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 160:
        return _error("Add a title of 1–160 characters.")
    if not _valid_url(source_url):
        return _error("Use a secure official link from MLH, Devpost, or NASA Space Apps.")
    fields = {}
    for key in ("deadline", "eligibility", "theme", "problem_statement", "draft"):
        value = data.get(key, "")
        if not isinstance(value, str) or len(value) > MAX_FIELD:
            return _error(f"{key.replace('_', ' ').capitalize()} must be {MAX_FIELD} characters or fewer.")
        fields[key] = value.strip()
    status = data.get("status", "saved")
    if status not in STATUSES:
        return _error("Choose a valid application status.")
    now = _now()
    conn = get_db()
    cursor = conn.execute(
        """INSERT INTO hackathons
        (user_id, title, source_url, deadline, eligibility, theme, problem_statement,
         draft, checklist, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (_uid(), title.strip(), source_url.strip(), fields["deadline"], fields["eligibility"],
         fields["theme"], fields["problem_statement"], fields["draft"],
         json.dumps(DEFAULT_CHECKLIST), status, now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM hackathons WHERE id = ? AND user_id = ?", (cursor.lastrowid, _uid())).fetchone()
    return jsonify({"success": True, "hackathon": _row_json(row)}), 201


@hackathons_bp.get("/api/hackathons/<int:hackathon_id>")
def get_hackathon(hackathon_id):
    row = get_db().execute(
        "SELECT * FROM hackathons WHERE id = ? AND user_id = ?", (hackathon_id, _uid())
    ).fetchone()
    if not row:
        return _error("Saved opportunity not found.", 404)
    return jsonify({"success": True, "hackathon": _row_json(row)})


@hackathons_bp.put("/api/hackathons/<int:hackathon_id>")
def update_hackathon(hackathon_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    conn = get_db()
    row = conn.execute("SELECT * FROM hackathons WHERE id = ? AND user_id = ?", (hackathon_id, _uid())).fetchone()
    if not row:
        return _error("Saved opportunity not found.", 404)
    allowed = {"title", "source_url", "deadline", "eligibility", "theme", "problem_statement", "draft", "status", "checklist"}
    if set(data) - allowed:
        return _error("This update contains an unsupported field.")
    values = _row_json(row)
    values.update(data)
    title, source_url, status = values["title"], values["source_url"], values["status"]
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 160:
        return _error("Add a title of 1–160 characters.")
    if not _valid_url(source_url):
        return _error("Use a secure official link from MLH, Devpost, or NASA Space Apps.")
    if status not in STATUSES:
        return _error("Choose a valid application status.")
    fields = []
    for key in ("deadline", "eligibility", "theme", "problem_statement", "draft"):
        value = values[key]
        if not isinstance(value, str) or len(value) > MAX_FIELD:
            return _error(f"{key.replace('_', ' ').capitalize()} must be {MAX_FIELD} characters or fewer.")
        fields.append(value.strip())
    checklist = values.get("checklist")
    if not isinstance(checklist, list) or len(checklist) > 20 or any(
        not isinstance(item, dict) or not isinstance(item.get("label"), str)
        or len(item["label"]) > 160 or not isinstance(item.get("done"), bool)
        for item in checklist
    ):
        return _error("Checklist must contain up to 20 labeled items with checked or unchecked states.")
    now = _now()
    conn.execute(
        """UPDATE hackathons SET title=?, source_url=?, deadline=?, eligibility=?, theme=?,
        problem_statement=?, draft=?, checklist=?, status=?, updated_at=? WHERE id=? AND user_id=?""",
        (title.strip(), source_url.strip(), *fields, json.dumps(checklist), status, now, hackathon_id, _uid()),
    )
    conn.commit()
    return jsonify({"success": True, "hackathon": _row_json(conn.execute(
        "SELECT * FROM hackathons WHERE id = ? AND user_id = ?", (hackathon_id, _uid())
    ).fetchone())})


@hackathons_bp.delete("/api/hackathons/<int:hackathon_id>")
def delete_hackathon(hackathon_id):
    conn = get_db()
    cursor = conn.execute("DELETE FROM hackathons WHERE id = ? AND user_id = ?", (hackathon_id, _uid()))
    conn.commit()
    if not cursor.rowcount:
        return _error("Saved opportunity not found.", 404)
    return jsonify({"success": True})
