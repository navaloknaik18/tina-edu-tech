from datetime import datetime, timezone

from flask import Blueprint, g, jsonify, request

from db.connection import get_db


notes_bp = Blueprint("notes", __name__)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _error(message, status=400):
    return jsonify({"success": False, "error": message}), status


def _user_id():
    return int(g.get("user_id") or 1)


def _valid_id(note_id):
    try:
        value = int(note_id)
        return value if value > 0 else None
    except (TypeError, ValueError):
        return None


def _clean(value, limit):
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _note_dict(row):
    return dict(row)


@notes_bp.get("/api/notes")
def list_notes():
    rows = get_db().execute(
        """
        SELECT id, title, subject, body, created_at, updated_at
        FROM notes WHERE user_id = ?
        ORDER BY updated_at DESC, id DESC
        LIMIT 100
        """,
        (_user_id(),),
    ).fetchall()
    return jsonify({"success": True, "notes": [_note_dict(row) for row in rows]})


@notes_bp.post("/api/notes")
def create_note():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")

    title = _clean(data.get("title"), 120)
    subject = _clean(data.get("subject", ""), 80)
    body = _clean(data.get("body", ""), 20000)
    if not title:
        return _error("Add a title for this note.")
    if not body:
        return _error("Add some note content before saving.")

    now = _now()
    connection = get_db()
    cursor = connection.execute(
        """
        INSERT INTO notes (user_id, title, subject, body, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (_user_id(), title, subject, body, now, now),
    )
    connection.commit()
    row = connection.execute(
        "SELECT id, title, subject, body, created_at, updated_at FROM notes WHERE id = ? AND user_id = ?",
        (cursor.lastrowid, _user_id()),
    ).fetchone()
    return jsonify({"success": True, "note": _note_dict(row)}), 201


@notes_bp.get("/api/notes/<note_id>")
def get_note(note_id):
    numeric_id = _valid_id(note_id)
    if numeric_id is None:
        return _error("Invalid note ID.")
    row = get_db().execute(
        "SELECT id, title, subject, body, created_at, updated_at FROM notes WHERE id = ? AND user_id = ?",
        (numeric_id, _user_id()),
    ).fetchone()
    if row is None:
        return _error("Note not found.", 404)
    return jsonify({"success": True, "note": _note_dict(row)})


@notes_bp.put("/api/notes/<note_id>")
def update_note(note_id):
    numeric_id = _valid_id(note_id)
    if numeric_id is None:
        return _error("Invalid note ID.")
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")

    title = _clean(data.get("title"), 120)
    subject = _clean(data.get("subject", ""), 80)
    body = _clean(data.get("body"), 20000)
    if not title:
        return _error("Add a title for this note.")
    if not body:
        return _error("Add some note content before saving.")

    connection = get_db()
    cursor = connection.execute(
        """
        UPDATE notes SET title = ?, subject = ?, body = ?, updated_at = ?
        WHERE id = ? AND user_id = ?
        """,
        (title, subject, body, _now(), numeric_id, _user_id()),
    )
    if cursor.rowcount == 0:
        return _error("Note not found.", 404)
    connection.commit()
    row = connection.execute(
        "SELECT id, title, subject, body, created_at, updated_at FROM notes WHERE id = ? AND user_id = ?",
        (numeric_id, _user_id()),
    ).fetchone()
    return jsonify({"success": True, "note": _note_dict(row)})


@notes_bp.delete("/api/notes/<note_id>")
def delete_note(note_id):
    numeric_id = _valid_id(note_id)
    if numeric_id is None:
        return _error("Invalid note ID.")
    connection = get_db()
    cursor = connection.execute(
        "DELETE FROM notes WHERE id = ? AND user_id = ?",
        (numeric_id, _user_id()),
    )
    connection.commit()
    if cursor.rowcount == 0:
        return _error("Note not found.", 404)
    return jsonify({"success": True})
