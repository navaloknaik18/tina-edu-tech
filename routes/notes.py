"""Student Notes CRUD and AI Lesson Note generation blueprint."""

from datetime import datetime, timezone
from flask import Blueprint, g, jsonify, request

from db.connection import get_db

notes_bp = Blueprint("notes", __name__)


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _uid():
    return int(g.get("user_id") or 1)


def _valid_id(value):
    try:
        nid = int(value)
        return nid if nid > 0 else None
    except (TypeError, ValueError):
        return None


@notes_bp.get("/api/notes")
def list_notes():
    uid = _uid()
    rows = get_db().execute(
        """
        SELECT id, title, subject, content, created_at, updated_at
        FROM notes
        WHERE user_id = ?
        ORDER BY updated_at DESC
        LIMIT 100
        """,
        (uid,),
    ).fetchall()
    return jsonify({"success": True, "notes": [dict(r) for r in rows]})


@notes_bp.post("/api/notes")
def create_or_update_note():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Send a valid JSON request."}), 400

    title = str(data.get("title") or "").strip()[:140] or "Untitled Note"
    subject = str(data.get("subject") or "").strip()[:60] or "General"
    content = str(data.get("content") or "").strip()[:20000]
    if not content:
        return jsonify({"success": False, "error": "Note content cannot be empty."}), 400

    uid = _uid()
    now = _utc_now()
    conn = get_db()
    note_id = _valid_id(data.get("id"))

    if note_id:
        existing = conn.execute(
            "SELECT id FROM notes WHERE id = ? AND user_id = ?",
            (note_id, uid),
        ).fetchone()
        if not existing:
            return jsonify({"success": False, "error": "Note not found."}), 404

        conn.execute(
            """
            UPDATE notes
            SET title = ?, subject = ?, content = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (title, subject, content, now, note_id, uid),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id, title, subject, content, created_at, updated_at FROM notes WHERE id = ?",
            (note_id,),
        ).fetchone()
        return jsonify({"success": True, "note": dict(row)})

    cursor = conn.execute(
        """
        INSERT INTO notes (user_id, title, subject, content, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (uid, title, subject, content, now, now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, title, subject, content, created_at, updated_at FROM notes WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
    return jsonify({"success": True, "note": dict(row)}), 201


@notes_bp.delete("/api/notes/<note_id>")
def delete_note(note_id):
    nid = _valid_id(note_id)
    if nid is None:
        return jsonify({"success": False, "error": "Invalid note ID."}), 400

    uid = _uid()
    conn = get_db()
    cursor = conn.execute("DELETE FROM notes WHERE id = ? AND user_id = ?", (nid, uid))
    conn.commit()
    if cursor.rowcount == 0:
        return jsonify({"success": False, "error": "Note not found."}), 404
    return jsonify({"success": True})
