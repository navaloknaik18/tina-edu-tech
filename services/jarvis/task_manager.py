"""Persistent multi-step task, step history, and user notification management."""

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import get_db

VALID_TASK_STATUSES = ("planned", "running", "awaiting_approval", "completed", "failed", "cancelled")
VALID_STEP_STATUSES = ("pending", "running", "awaiting_approval", "completed", "failed", "skipped")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _step_to_dict(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "step_order": row["step_order"],
        "title": row["title"],
        "agent_id": row["agent_id"],
        "tool_name": row["tool_name"],
        "risk_level": row["risk_level"],
        "status": row["status"],
        "output": row["output"],
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _task_to_dict(row, steps: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    try:
        context = json.loads(row["context_json"])
    except (TypeError, json.JSONDecodeError):
        context = {}
    return {
        "id": row["id"],
        "title": row["title"],
        "goal": row["goal"],
        "intent": row["intent"],
        "assigned_agent": row["assigned_agent"],
        "status": row["status"],
        "result_summary": row["result_summary"],
        "error_message": row["error_message"],
        "context": context,
        "steps": steps if steps is not None else [],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def create_task(
    user_id: int,
    *,
    title: str,
    goal: str,
    intent: str,
    assigned_agent: str,
    steps: List[Dict[str, Any]],
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    uid = int(user_id)
    now = _utc_now()
    conn = get_db()
    cursor = conn.execute(
        """
        INSERT INTO jarvis_tasks (
            user_id, title, goal, intent, assigned_agent, status, context_json, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?)
        """,
        (
            uid,
            str(title).strip()[:160] or "JARVIS Task",
            str(goal).strip()[:2000],
            str(intent).strip()[:40] or "general",
            str(assigned_agent).strip()[:40] or "main_jarvis",
            json.dumps(context or {}),
            now,
            now,
        ),
    )
    task_id = cursor.lastrowid
    for idx, step in enumerate(steps, start=1):
        conn.execute(
            """
            INSERT INTO jarvis_task_steps (
                task_id, user_id, step_order, title, agent_id, tool_name,
                risk_level, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                task_id,
                uid,
                idx,
                str(step.get("title", f"Step {idx}"))[:200],
                str(step.get("agent_id", assigned_agent))[:40],
                str(step.get("tool_name", ""))[:60],
                str(step.get("risk_level", "read"))[:20],
                now,
                now,
            ),
        )
    conn.commit()
    return get_task(uid, task_id)


def get_task(user_id: int, task_id: int) -> Optional[Dict[str, Any]]:
    uid = int(user_id)
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM jarvis_tasks WHERE id = ? AND user_id = ?",
        (int(task_id), uid),
    ).fetchone()
    if row is None:
        return None
    step_rows = conn.execute(
        """
        SELECT * FROM jarvis_task_steps
        WHERE task_id = ? AND user_id = ?
        ORDER BY step_order ASC, id ASC
        """,
        (int(task_id), uid),
    ).fetchall()
    return _task_to_dict(row, [_step_to_dict(s) for s in step_rows])


def list_tasks(user_id: int, status: Optional[str] = None, limit: int = 30) -> List[Dict[str, Any]]:
    uid = int(user_id)
    capped = max(1, min(int(limit), 100))
    conn = get_db()
    if status in VALID_TASK_STATUSES:
        rows = conn.execute(
            """
            SELECT * FROM jarvis_tasks
            WHERE user_id = ? AND status = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
            """,
            (uid, status, capped),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT * FROM jarvis_tasks
            WHERE user_id = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
            """,
            (uid, capped),
        ).fetchall()
    results = []
    for row in rows:
        steps = conn.execute(
            "SELECT * FROM jarvis_task_steps WHERE task_id = ? AND user_id = ? ORDER BY step_order ASC",
            (row["id"], uid),
        ).fetchall()
        results.append(_task_to_dict(row, [_step_to_dict(s) for s in steps]))
    return results


def update_task_status(
    user_id: int,
    task_id: int,
    status: str,
    *,
    result_summary: Optional[str] = None,
    error_message: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if status not in VALID_TASK_STATUSES:
        raise ValueError(f"Invalid task status: {status}")
    uid = int(user_id)
    now = _utc_now()
    conn = get_db()
    updates = ["status = ?", "updated_at = ?"]
    params: List[Any] = [status, now]
    if result_summary is not None:
        updates.append("result_summary = ?")
        params.append(str(result_summary)[:4000])
    if error_message is not None:
        updates.append("error_message = ?")
        params.append(str(error_message)[:1000])
    params.extend([int(task_id), uid])
    conn.execute(
        f"UPDATE jarvis_tasks SET {', '.join(updates)} WHERE id = ? AND user_id = ?",
        tuple(params),
    )
    conn.commit()
    return get_task(uid, task_id)


def update_step_status(
    user_id: int,
    step_id: int,
    status: str,
    *,
    output: Optional[str] = None,
    error: Optional[str] = None,
) -> None:
    if status not in VALID_STEP_STATUSES:
        raise ValueError(f"Invalid step status: {status}")
    uid = int(user_id)
    now = _utc_now()
    updates = ["status = ?", "updated_at = ?"]
    params: List[Any] = [status, now]
    if output is not None:
        updates.append("output = ?")
        params.append(str(output)[:4000])
    if error is not None:
        updates.append("error = ?")
        params.append(str(error)[:1000])
    params.extend([int(step_id), uid])
    conn = get_db()
    conn.execute(
        f"UPDATE jarvis_task_steps SET {', '.join(updates)} WHERE id = ? AND user_id = ?",
        tuple(params),
    )
    conn.commit()


def add_notification(
    user_id: int,
    title: str,
    message: str,
    *,
    level: str = "info",
    link: str = "",
) -> Dict[str, Any]:
    uid = int(user_id)
    safe_level = level if level in ("info", "success", "warning", "approval") else "info"
    now = _utc_now()
    conn = get_db()
    cursor = conn.execute(
        """
        INSERT INTO user_notifications (user_id, level, title, message, is_read, link, created_at)
        VALUES (?, ?, ?, ?, 0, ?, ?)
        """,
        (uid, safe_level, str(title)[:120], str(message)[:400], str(link)[:200], now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, level, title, message, is_read, link, created_at FROM user_notifications WHERE id = ?",
        (cursor.lastrowid,),
    ).fetchone()
    return {
        "id": row["id"],
        "level": row["level"],
        "title": row["title"],
        "message": row["message"],
        "is_read": bool(row["is_read"]),
        "link": row["link"],
        "created_at": row["created_at"],
    }


def list_notifications(user_id: int, unread_only: bool = False, limit: int = 30) -> List[Dict[str, Any]]:
    uid = int(user_id)
    capped = max(1, min(int(limit), 100))
    where = "user_id = ? AND is_read = 0" if unread_only else "user_id = ?"
    rows = get_db().execute(
        f"""
        SELECT id, level, title, message, is_read, link, created_at
        FROM user_notifications
        WHERE {where}
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (uid, capped),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "level": r["level"],
            "title": r["title"],
            "message": r["message"],
            "is_read": bool(r["is_read"]),
            "link": r["link"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


def mark_notifications_read(user_id: int, notification_id: Optional[int] = None) -> int:
    uid = int(user_id)
    conn = get_db()
    if notification_id is not None:
        cursor = conn.execute(
            "UPDATE user_notifications SET is_read = 1 WHERE id = ? AND user_id = ?",
            (int(notification_id), uid),
        )
    else:
        cursor = conn.execute(
            "UPDATE user_notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
            (uid,),
        )
    conn.commit()
    return cursor.rowcount
