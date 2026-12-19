"""Risk classification, tool authorization, and human-in-the-loop approval workflows."""

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import get_db
from services.jarvis.agent_registry import is_tool_allowed

RISK_LEVELS = ("read", "write", "sensitive")

TOOL_RISK: Dict[str, str] = {
    # Read-only safe tools
    "chat_llm": "read",
    "memory_read": "read",
    "task_plan": "read",
    "notify": "read",
    "voice_tts": "read",
    "voice_stt": "read",
    "search_news": "read",
    "search_books": "read",
    "search_academic": "read",
    "search_programming": "read",
    "search_jobs": "read",
    "search_weather": "read",
    "search_media": "read",
    "math_eval": "read",
    "roadmap_read": "read",
    "web_fetch": "read",
    "web_summarize": "read",
    "cite": "read",
    "code_review": "read",
    "repo_read": "read",
    "notes_read": "read",
    "doc_extract": "read",
    "companion_list_files": "read",
    "companion_read_file": "read",
    "system_status_read": "read",
    "iot_status_read": "read",
    # Local reversible writes
    "memory_propose": "write",
    "voice_prefs": "write",
    "notes_write": "write",
    "task_manage": "write",
    "reminder_manage": "write",
    "image_generate": "write",
    "pptx_generate": "write",
    "notes_generate": "write",
    "web_monitor": "write",
    # Sensitive operations requiring explicit user confirmation
    "git_propose": "sensitive",
    "form_assist": "sensitive",
    "companion_open_app": "sensitive",
    "companion_organize": "sensitive",
    "companion_screenshot": "sensitive",
    "calendar_propose": "sensitive",
    "email_draft": "sensitive",
    "iot_command_propose": "sensitive",
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log_audit(user_id: int, action: str, details: str = "") -> None:
    get_db().execute(
        "INSERT INTO audit_logs (user_id, action, details, created_at) VALUES (?, ?, ?, ?)",
        (int(user_id), action, str(details)[:500], _utc_now()),
    )


def get_tool_risk(tool_name: str) -> str:
    return TOOL_RISK.get(str(tool_name or "").strip(), "sensitive")


def authorize_tool(agent_id: str, tool_name: str) -> Dict[str, Any]:
    """Check whether an agent may run a tool and whether approval is required."""
    if not is_tool_allowed(agent_id, tool_name):
        return {
            "allowed": False,
            "requires_approval": False,
            "risk_level": "sensitive",
            "reason": f"Agent '{agent_id}' is not authorized to use tool '{tool_name}'.",
        }
    risk = get_tool_risk(tool_name)
    return {
        "allowed": True,
        "requires_approval": risk == "sensitive",
        "risk_level": risk,
        "reason": "Explicit user approval is required before executing this sensitive action."
        if risk == "sensitive"
        else "",
    }


def _row_to_dict(row) -> Dict[str, Any]:
    try:
        payload = json.loads(row["payload_json"])
    except (TypeError, json.JSONDecodeError):
        payload = {}
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "step_id": row["step_id"],
        "agent_id": row["agent_id"],
        "action_type": row["action_type"],
        "risk_level": row["risk_level"],
        "summary": row["summary"],
        "payload": payload,
        "status": row["status"],
        "decision_note": row["decision_note"],
        "created_at": row["created_at"],
        "resolved_at": row["resolved_at"],
    }


def create_approval_request(
    user_id: int,
    *,
    agent_id: str,
    action_type: str,
    summary: str,
    payload: Optional[Dict[str, Any]] = None,
    task_id: Optional[int] = None,
    step_id: Optional[int] = None,
    risk_level: str = "sensitive",
) -> Dict[str, Any]:
    uid = int(user_id)
    now = _utc_now()
    safe_risk = risk_level if risk_level in RISK_LEVELS else "sensitive"
    safe_payload = json.dumps(payload or {})
    conn = get_db()
    cursor = conn.execute(
        """
        INSERT INTO jarvis_approvals (
            user_id, task_id, step_id, agent_id, action_type, risk_level,
            summary, payload_json, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
        """,
        (uid, task_id, step_id, agent_id, action_type[:80], safe_risk, summary[:400], safe_payload, now),
    )
    approval_id = cursor.lastrowid
    conn.execute(
        """
        INSERT INTO user_notifications (user_id, level, title, message, is_read, link, created_at)
        VALUES (?, 'approval', ?, ?, 0, ?, ?)
        """,
        (uid, "Approval needed", summary[:240], f"/assistant?approval={approval_id}", now),
    )
    _log_audit(uid, "jarvis_approval_requested", f"approval_id={approval_id} action={action_type}")
    conn.commit()
    row = conn.execute("SELECT * FROM jarvis_approvals WHERE id = ?", (approval_id,)).fetchone()
    return _row_to_dict(row)


def list_approvals(user_id: int, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
    uid = int(user_id)
    capped = max(1, min(int(limit), 100))
    if status in ("pending", "approved", "denied", "expired"):
        rows = get_db().execute(
            """
            SELECT * FROM jarvis_approvals
            WHERE user_id = ? AND status = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (uid, status, capped),
        ).fetchall()
    else:
        rows = get_db().execute(
            """
            SELECT * FROM jarvis_approvals
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (uid, capped),
        ).fetchall()
    return [_row_to_dict(row) for row in rows]


def resolve_approval(
    user_id: int,
    approval_id: int,
    decision: str,
    note: str = "",
) -> Optional[Dict[str, Any]]:
    if decision not in ("approved", "denied"):
        raise ValueError("Decision must be 'approved' or 'denied'.")
    uid = int(user_id)
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM jarvis_approvals WHERE id = ? AND user_id = ?",
        (int(approval_id), uid),
    ).fetchone()
    if row is None:
        return None
    if row["status"] != "pending":
        raise ValueError(f"Approval request is already {row['status']}.")

    now = _utc_now()
    clean_note = str(note or "").strip()[:300]
    conn.execute(
        """
        UPDATE jarvis_approvals
        SET status = ?, decision_note = ?, resolved_at = ?
        WHERE id = ? AND user_id = ?
        """,
        (decision, clean_note, now, int(approval_id), uid),
    )

    if row["step_id"] is not None:
        new_step_status = "pending" if decision == "approved" else "skipped"
        step_output = "Approved by user — ready to execute." if decision == "approved" else "Denied by user."
        conn.execute(
            """
            UPDATE jarvis_task_steps
            SET status = ?, output = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (new_step_status, step_output, now, row["step_id"], uid),
        )

    if row["task_id"] is not None:
        new_task_status = "planned" if decision == "approved" else "cancelled"
        summary = "User approved pending step." if decision == "approved" else "Task paused/cancelled after approval denial."
        conn.execute(
            """
            UPDATE jarvis_tasks
            SET status = ?, result_summary = ?, updated_at = ?
            WHERE id = ? AND user_id = ?
            """,
            (new_task_status, summary, now, row["task_id"], uid),
        )

    _log_audit(uid, f"jarvis_approval_{decision}", f"approval_id={approval_id} action={row['action_type']}")
    conn.commit()
    updated = conn.execute("SELECT * FROM jarvis_approvals WHERE id = ?", (int(approval_id),)).fetchone()
    return _row_to_dict(updated)
