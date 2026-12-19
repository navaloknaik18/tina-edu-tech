"""Personal productivity blueprint: tasks, reminders, daily summary, and approval-safe email drafts."""

from datetime import datetime, timezone
from flask import Blueprint, g, jsonify, request

from db.connection import get_db

productivity_bp = Blueprint("productivity", __name__)
VALID_PRIORITIES = ("low", "medium", "high")


def _uid() -> int:
    return int(g.get("user_id") or 1)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _error(message: str, status: int = 400):
    return jsonify({"success": False, "error": message}), status


def _clean(value, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


# ---- Daily Tasks ----

@productivity_bp.get("/api/productivity/tasks")
def list_tasks():
    rows = get_db().execute(
        """
        SELECT id, title, notes, priority, due_date, completed, created_at, updated_at
        FROM user_tasks WHERE user_id = ?
        ORDER BY completed ASC, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, updated_at DESC
        LIMIT 100
        """,
        (_uid(),),
    ).fetchall()
    return jsonify({"success": True, "tasks": [{**dict(r), "completed": bool(r["completed"])} for r in rows]})


@productivity_bp.post("/api/productivity/tasks")
def create_task():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    title = _clean(data.get("title"), 160)
    if not title:
        return _error("Task title is required.")
    priority = _clean(data.get("priority", "medium"), 12).lower()
    if priority not in VALID_PRIORITIES:
        priority = "medium"
    notes = _clean(data.get("notes", ""), 1000)
    due_date = _clean(data.get("due_date", ""), 40)
    now = _now()
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO user_tasks (user_id, title, notes, priority, due_date, completed, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
        (_uid(), title, notes, priority, due_date, now, now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, title, notes, priority, due_date, completed, created_at, updated_at FROM user_tasks WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return jsonify({"success": True, "task": {**dict(row), "completed": bool(row["completed"])}}), 201


@productivity_bp.put("/api/productivity/tasks/<int:task_id>")
def update_task(task_id: int):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    uid = _uid()
    conn = get_db()
    row = conn.execute("SELECT * FROM user_tasks WHERE id = ? AND user_id = ?", (task_id, uid)).fetchone()
    if row is None:
        return _error("Task not found.", 404)
    title = _clean(data.get("title"), 160) if "title" in data else row["title"]
    if not title:
        return _error("Task title cannot be empty.")
    priority = _clean(data.get("priority"), 12).lower() if "priority" in data else row["priority"]
    if priority not in VALID_PRIORITIES:
        priority = row["priority"]
    notes = _clean(data.get("notes"), 1000) if "notes" in data else row["notes"]
    due_date = _clean(data.get("due_date"), 40) if "due_date" in data else row["due_date"]
    completed = int(bool(data["completed"])) if "completed" in data else row["completed"]
    conn.execute(
        "UPDATE user_tasks SET title=?, notes=?, priority=?, due_date=?, completed=?, updated_at=? WHERE id=? AND user_id=?",
        (title, notes, priority, due_date, completed, _now(), task_id, uid),
    )
    conn.commit()
    updated = conn.execute(
        "SELECT id, title, notes, priority, due_date, completed, created_at, updated_at FROM user_tasks WHERE id = ?",
        (task_id,),
    ).fetchone()
    return jsonify({"success": True, "task": {**dict(updated), "completed": bool(updated["completed"])}})


@productivity_bp.delete("/api/productivity/tasks/<int:task_id>")
def delete_task(task_id: int):
    conn = get_db()
    cur = conn.execute("DELETE FROM user_tasks WHERE id = ? AND user_id = ?", (task_id, _uid()))
    conn.commit()
    if cur.rowcount == 0:
        return _error("Task not found.", 404)
    return jsonify({"success": True})


# ---- Reminders ----

@productivity_bp.get("/api/productivity/reminders")
def list_reminders():
    rows = get_db().execute(
        "SELECT id, title, remind_at, status, created_at FROM user_reminders WHERE user_id = ? ORDER BY remind_at ASC LIMIT 100",
        (_uid(),),
    ).fetchall()
    return jsonify({"success": True, "reminders": [dict(r) for r in rows]})


@productivity_bp.post("/api/productivity/reminders")
def create_reminder():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    title = _clean(data.get("title"), 160)
    remind_at = _clean(data.get("remind_at"), 60)
    if not title or not remind_at:
        return _error("Both 'title' and 'remind_at' are required.")
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO user_reminders (user_id, title, remind_at, status, created_at) VALUES (?, ?, ?, 'active', ?)",
        (_uid(), title, remind_at, _now()),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, title, remind_at, status, created_at FROM user_reminders WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return jsonify({"success": True, "reminder": dict(row)}), 201


@productivity_bp.delete("/api/productivity/reminders/<int:reminder_id>")
def delete_reminder(reminder_id: int):
    conn = get_db()
    cur = conn.execute("DELETE FROM user_reminders WHERE id = ? AND user_id = ?", (reminder_id, _uid()))
    conn.commit()
    if cur.rowcount == 0:
        return _error("Reminder not found.", 404)
    return jsonify({"success": True})


# ---- Email Drafts (NEVER auto-sends) ----

@productivity_bp.get("/api/productivity/email-drafts")
def list_email_drafts():
    rows = get_db().execute(
        "SELECT id, recipient, subject, body, status, created_at, updated_at FROM email_drafts WHERE user_id = ? ORDER BY updated_at DESC LIMIT 50",
        (_uid(),),
    ).fetchall()
    return jsonify({"success": True, "drafts": [dict(r) for r in rows]})


@productivity_bp.post("/api/productivity/email-drafts")
def create_email_draft():
    """Always stores drafts locally only — never sends external email."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    subject = _clean(data.get("subject"), 160)
    body = _clean(data.get("body"), 8000)
    recipient = _clean(data.get("recipient", ""), 160)
    if not subject or not body:
        return _error("Both 'subject' and 'body' are required for an email draft.")
    now = _now()
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO email_drafts (user_id, recipient, subject, body, status, created_at, updated_at) VALUES (?, ?, ?, ?, 'draft', ?, ?)",
        (_uid(), recipient, subject, body, now, now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, recipient, subject, body, status, created_at, updated_at FROM email_drafts WHERE id = ?",
        (cur.lastrowid,),
    ).fetchone()
    return jsonify({
        "success": True,
        "draft": dict(row),
        "auto_sent": False,
        "notice": "Saved as a local draft only. TINA never sends emails automatically.",
    }), 201


@productivity_bp.delete("/api/productivity/email-drafts/<int:draft_id>")
def delete_email_draft(draft_id: int):
    conn = get_db()
    cur = conn.execute("DELETE FROM email_drafts WHERE id = ? AND user_id = ?", (draft_id, _uid()))
    conn.commit()
    if cur.rowcount == 0:
        return _error("Draft not found.", 404)
    return jsonify({"success": True})


@productivity_bp.get("/api/productivity/summary")
def daily_summary():
    uid = _uid()
    conn = get_db()
    open_tasks = conn.execute("SELECT COUNT(*) FROM user_tasks WHERE user_id = ? AND completed = 0", (uid,)).fetchone()[0]
    done_tasks = conn.execute("SELECT COUNT(*) FROM user_tasks WHERE user_id = ? AND completed = 1", (uid,)).fetchone()[0]
    active_reminders = conn.execute("SELECT COUNT(*) FROM user_reminders WHERE user_id = ? AND status = 'active'", (uid,)).fetchone()[0]
    drafts = conn.execute("SELECT COUNT(*) FROM email_drafts WHERE user_id = ?", (uid,)).fetchone()[0]
    notes_count = conn.execute("SELECT COUNT(*) FROM notes WHERE user_id = ?", (uid,)).fetchone()[0]
    hackathons_count = conn.execute("SELECT COUNT(*) FROM hackathons WHERE user_id = ?", (uid,)).fetchone()[0]
    return jsonify({
        "success": True,
        "summary": {
            "open_tasks": open_tasks,
            "completed_tasks": done_tasks,
            "active_reminders": active_reminders,
            "email_drafts": drafts,
            "notes": notes_count,
            "hackathon_plans": hackathons_count,
        },
    })
