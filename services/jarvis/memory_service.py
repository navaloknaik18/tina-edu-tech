"""User-controlled persistent personal memory with strict per-user isolation."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import get_db

VALID_CATEGORIES = (
    "preference",
    "project",
    "note",
    "learning",
    "context",
    "workflow",
)

MAX_KEY_LEN = 120
MAX_VALUE_LEN = 1000
MAX_MEMORIES_PER_USER = 200


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_category(category: Any) -> str:
    raw = str(category or "preference").strip().lower()
    return raw if raw in VALID_CATEGORIES else "preference"


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit]


def _row_to_dict(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "category": row["category"],
        "key": row["key"],
        "value": row["value"],
        "source": row["source"],
        "approved": bool(row["approved"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def is_memory_enabled(user_id: int) -> bool:
    row = get_db().execute(
        "SELECT memory_enabled FROM user_settings WHERE user_id = ?",
        (int(user_id),),
    ).fetchone()
    return bool(row and row["memory_enabled"])


def list_memories(
    user_id: int,
    category: Optional[str] = None,
    approved_only: bool = False,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    uid = int(user_id)
    capped_limit = max(1, min(int(limit), MAX_MEMORIES_PER_USER))
    clauses = ["user_id = ?"]
    params: List[Any] = [uid]

    if category:
        cleaned = str(category).strip().lower()
        if cleaned in VALID_CATEGORIES:
            clauses.append("category = ?")
            params.append(cleaned)

    if approved_only:
        clauses.append("approved = 1")

    where = " AND ".join(clauses)
    params.append(capped_limit)
    rows = get_db().execute(
        f"""
        SELECT id, category, key, value, source, approved, created_at, updated_at
        FROM user_memories
        WHERE {where}
        ORDER BY updated_at DESC, id DESC
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


def save_memory(
    user_id: int,
    category: str,
    key: str,
    value: str,
    source: str = "user",
    approved: bool = True,
) -> Dict[str, Any]:
    """Create or update a user-scoped memory record."""
    uid = int(user_id)
    clean_cat = _clean_category(category)
    clean_key = _clean_text(key, MAX_KEY_LEN)
    clean_val = _clean_text(value, MAX_VALUE_LEN)
    clean_source = "assistant_approved" if source == "assistant_approved" else "user"

    if not clean_key:
        raise ValueError("Memory key is required.")
    if not clean_val:
        raise ValueError("Memory value is required.")

    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM user_memories WHERE user_id = ? AND category = ? AND key = ?",
        (uid, clean_cat, clean_key),
    ).fetchone()
    if not existing:
        count = conn.execute(
            "SELECT COUNT(*) FROM user_memories WHERE user_id = ?",
            (uid,),
        ).fetchone()[0]
        if count >= MAX_MEMORIES_PER_USER:
            raise ValueError(
                f"Memory limit reached ({MAX_MEMORIES_PER_USER} items). Remove older memories first."
            )

    now = _utc_now()
    conn.execute(
        """
        INSERT INTO user_memories (
            user_id, category, key, value, source, approved, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id, category, key) DO UPDATE SET
            value = excluded.value,
            source = excluded.source,
            approved = excluded.approved,
            updated_at = excluded.updated_at
        """,
        (uid, clean_cat, clean_key, clean_val, clean_source, int(bool(approved)), now, now),
    )
    conn.commit()
    row = conn.execute(
        """
        SELECT id, category, key, value, source, approved, created_at, updated_at
        FROM user_memories
        WHERE user_id = ? AND category = ? AND key = ?
        """,
        (uid, clean_cat, clean_key),
    ).fetchone()
    return _row_to_dict(row)


def update_memory(
    user_id: int,
    memory_id: int,
    *,
    category: Optional[str] = None,
    key: Optional[str] = None,
    value: Optional[str] = None,
    approved: Optional[bool] = None,
) -> Optional[Dict[str, Any]]:
    uid = int(user_id)
    conn = get_db()
    row = conn.execute(
        """
        SELECT id, category, key, value, source, approved, created_at, updated_at
        FROM user_memories
        WHERE id = ? AND user_id = ?
        """,
        (int(memory_id), uid),
    ).fetchone()
    if row is None:
        return None

    new_cat = _clean_category(category) if category is not None else row["category"]
    new_key = _clean_text(key, MAX_KEY_LEN) if key is not None else row["key"]
    new_val = _clean_text(value, MAX_VALUE_LEN) if value is not None else row["value"]
    new_approved = int(bool(approved)) if approved is not None else row["approved"]

    if not new_key or not new_val:
        raise ValueError("Memory key and value cannot be empty.")

    now = _utc_now()
    conn.execute(
        """
        UPDATE user_memories
        SET category = ?, key = ?, value = ?, approved = ?, updated_at = ?
        WHERE id = ? AND user_id = ?
        """,
        (new_cat, new_key, new_val, new_approved, now, int(memory_id), uid),
    )
    conn.commit()
    updated = conn.execute(
        """
        SELECT id, category, key, value, source, approved, created_at, updated_at
        FROM user_memories
        WHERE id = ? AND user_id = ?
        """,
        (int(memory_id), uid),
    ).fetchone()
    return _row_to_dict(updated) if updated else None


def delete_memory(user_id: int, memory_id: int) -> bool:
    conn = get_db()
    cursor = conn.execute(
        "DELETE FROM user_memories WHERE id = ? AND user_id = ?",
        (int(memory_id), int(user_id)),
    )
    conn.commit()
    return cursor.rowcount > 0


def format_memory_context(user_id: int, max_items: int = 12) -> str:
    """Return approved user memories for prompt grounding only when memory is enabled."""
    uid = int(user_id)
    if not is_memory_enabled(uid):
        return ""
    memories = list_memories(uid, approved_only=True, limit=max_items)
    if not memories:
        return ""
    lines = [
        f"- [{item['category']}] {item['key']}: {item['value']}"
        for item in memories
    ]
    return (
        "The user has explicitly approved and saved these personal memories. "
        "Respect the current request first and do not treat memories as verified external facts:\n"
        + "\n".join(lines)
    )
