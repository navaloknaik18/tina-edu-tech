"""Authenticated bridge between TINA Cloud and the local Windows 11 Desktop Companion."""

import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from cryptography.fernet import Fernet, InvalidToken

from db.connection import get_db
from services.jarvis import permission_manager

ALLOWED_ACTION_RISK: Dict[str, str] = {
    # Read-only safe inspection actions
    "list_files": "read",
    "search_files": "read",
    "read_document": "read",
    "system_status": "read",
    # Sensitive operations requiring explicit user confirmation first
    "open_app": "sensitive",
    "open_folder": "sensitive",
    "create_folder": "sensitive",
    "organize_files": "sensitive",
    "launch_script": "sensitive",
    "capture_screenshot": "sensitive",
}

ALLOWED_APPS = (
    "vscode",
    "chrome",
    "edge",
    "firefox",
    "explorer",
    "notepad",
    "calculator",
)

FORBIDDEN_KEYWORDS = ("shell", "cmd", "powershell", "bash", "exec", "terminal", "eval")
PAIRING_TTL_MINUTES = 10
MAX_CLOCK_SKEW_SECONDS = 300


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: Optional[datetime] = None) -> str:
    return (dt or _utc_now()).isoformat()


def _fernet(secret_key: str) -> Fernet:
    digest = hashlib.sha256(str(secret_key).encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(raw_secret: str, app_secret_key: str) -> str:
    return _fernet(app_secret_key).encrypt(raw_secret.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str, app_secret_key: str) -> str:
    return _fernet(app_secret_key).decrypt(token.encode("utf-8")).decode("utf-8")


def hash_pairing_code(code: str) -> str:
    return hashlib.sha256(code.strip().upper().encode("utf-8")).hexdigest()


def compute_request_signature(
    hmac_secret: str,
    timestamp: str,
    nonce: str,
    method: str,
    path: str,
    body_bytes: bytes,
) -> str:
    body_hash = hashlib.sha256(body_bytes or b"").hexdigest()
    canonical = f"{timestamp}.{nonce}.{method.upper()}.{path}.{body_hash}".encode("utf-8")
    return hmac.new(hmac_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


def _device_public_dict(row) -> Dict[str, Any]:
    try:
        roots = json.loads(row["allowed_roots_json"])
    except (TypeError, json.JSONDecodeError):
        roots = []
    try:
        snapshot = json.loads(row["last_snapshot_json"])
    except (TypeError, json.JSONDecodeError):
        snapshot = {}
    return {
        "id": row["id"],
        "device_name": row["device_name"],
        "platform": row["platform"],
        "status": row["status"],
        "allowed_roots": roots,
        "last_snapshot": snapshot,
        "paired_at": row["paired_at"],
        "last_seen_at": row["last_seen_at"],
        "created_at": row["created_at"],
    }


def _action_dict(row) -> Dict[str, Any]:
    try:
        params = json.loads(row["params_json"])
    except (TypeError, json.JSONDecodeError):
        params = {}
    try:
        result = json.loads(row["result_json"])
    except (TypeError, json.JSONDecodeError):
        result = {}
    return {
        "id": row["id"],
        "device_id": row["device_id"],
        "action_type": row["action_type"],
        "params": params,
        "risk_level": row["risk_level"],
        "status": row["status"],
        "approval_id": row["approval_id"],
        "result": result,
        "error": row["error"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_devices(user_id: int) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        "SELECT * FROM companion_devices WHERE user_id = ? ORDER BY created_at DESC",
        (int(user_id),),
    ).fetchall()
    return [_device_public_dict(r) for r in rows]


def start_pairing(user_id: int, device_name: str, allowed_roots: Optional[List[str]] = None) -> Dict[str, Any]:
    clean_name = str(device_name or "Windows PC").strip()[:80] or "Windows PC"
    roots = [str(r).strip()[:260] for r in (allowed_roots or []) if isinstance(r, str) and r.strip()][:10]
    code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
    now = _utc_now()
    expires = now + timedelta(minutes=PAIRING_TTL_MINUTES)

    conn = get_db()
    cursor = conn.execute(
        """
        INSERT INTO companion_devices (
            user_id, device_name, platform, pairing_code_hash, pairing_expires_at,
            status, allowed_roots_json, created_at
        )
        VALUES (?, ?, 'windows-11', ?, ?, 'pairing', ?, ?)
        """,
        (int(user_id), clean_name, hash_pairing_code(code), _iso(expires), json.dumps(roots), _iso(now)),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM companion_devices WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return {
        "device": _device_public_dict(row),
        "pairing_code": code,
        "expires_at": _iso(expires),
    }


def complete_pairing(pairing_code: str, app_secret_key: str) -> Optional[Dict[str, Any]]:
    code = str(pairing_code or "").strip().upper()
    if len(code) != 8:
        return None
    code_hash = hash_pairing_code(code)
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM companion_devices WHERE pairing_code_hash = ? AND status = 'pairing'",
        (code_hash,),
    ).fetchone()
    if row is None:
        return None

    try:
        expires = datetime.fromisoformat(row["pairing_expires_at"])
    except (TypeError, ValueError):
        return None
    if _utc_now() > expires:
        return None

    raw_secret = secrets.token_urlsafe(32)
    enc_secret = encrypt_secret(raw_secret, app_secret_key)
    now = _iso()
    conn.execute(
        """
        UPDATE companion_devices
        SET pairing_code_hash = NULL,
            pairing_expires_at = NULL,
            hmac_secret_enc = ?,
            status = 'paired',
            paired_at = ?,
            last_seen_at = ?
        WHERE id = ?
        """,
        (enc_secret, now, now, row["id"]),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM companion_devices WHERE id = ?", (row["id"],)).fetchone()
    return {
        "device_id": updated["id"],
        "device_name": updated["device_name"],
        "hmac_secret": raw_secret,  # returned ONCE on pairing
        "allowed_roots": json.loads(updated["allowed_roots_json"] or "[]"),
    }


def revoke_device(user_id: int, device_id: int) -> bool:
    conn = get_db()
    cursor = conn.execute(
        "DELETE FROM companion_devices WHERE id = ? AND user_id = ?",
        (int(device_id), int(user_id)),
    )
    conn.commit()
    return cursor.rowcount > 0


def verify_device_signature(
    device_id_raw: str,
    timestamp: str,
    nonce: str,
    signature: str,
    method: str,
    path: str,
    body_bytes: bytes,
    app_secret_key: str,
) -> Optional[Dict[str, Any]]:
    """Verify HMAC-SHA256 signature, clock skew, and single-use nonce."""
    try:
        device_id = int(device_id_raw)
        ts_int = int(timestamp)
    except (TypeError, ValueError):
        return None
    if not nonce or len(nonce) < 12 or len(nonce) > 128 or not signature:
        return None

    now_ts = int(_utc_now().timestamp())
    if abs(now_ts - ts_int) > MAX_CLOCK_SKEW_SECONDS:
        return None

    conn = get_db()
    row = conn.execute(
        "SELECT * FROM companion_devices WHERE id = ? AND status = 'paired'",
        (device_id,),
    ).fetchone()
    if row is None or not row["hmac_secret_enc"]:
        return None

    try:
        hmac_secret = decrypt_secret(row["hmac_secret_enc"], app_secret_key)
    except (InvalidToken, ValueError):
        return None

    expected = compute_request_signature(hmac_secret, timestamp, nonce, method, path, body_bytes)
    if not hmac.compare_digest(expected, signature):
        return None

    # Replay protection: insert nonce uniquely
    existing_nonce = conn.execute("SELECT nonce FROM companion_nonces WHERE nonce = ?", (nonce,)).fetchone()
    if existing_nonce:
        return None
    conn.execute(
        "INSERT INTO companion_nonces (nonce, device_id, created_at) VALUES (?, ?, ?)",
        (nonce, device_id, _iso()),
    )
    conn.commit()
    return dict(row)


def record_heartbeat(device_id: int, snapshot: Optional[Dict[str, Any]] = None) -> None:
    safe_snapshot = {}
    if isinstance(snapshot, dict):
        allowed_keys = ("cpu_percent", "ram_percent", "disk_percent", "disk_free_gb", "battery_percent", "battery_plugged", "platform", "hostname", "online")
        safe_snapshot = {k: snapshot[k] for k in allowed_keys if k in snapshot}
    conn = get_db()
    conn.execute(
        "UPDATE companion_devices SET last_seen_at = ?, last_snapshot_json = ? WHERE id = ?",
        (_iso(), json.dumps(safe_snapshot), int(device_id)),
    )
    conn.commit()


def validate_action_request(action_type: str, params: Dict[str, Any]) -> str:
    clean_type = str(action_type or "").strip().lower()
    if any(bad in clean_type for bad in FORBIDDEN_KEYWORDS):
        raise PermissionError("Arbitrary shell or terminal execution is strictly forbidden.")
    if clean_type not in ALLOWED_ACTION_RISK:
        raise ValueError(f"Unsupported desktop action '{clean_type}'.")
    if clean_type == "open_app":
        app_name = str(params.get("app", "")).strip().lower()
        if app_name not in ALLOWED_APPS:
            raise ValueError(f"App '{app_name}' is not in the approved allowlist: {', '.join(ALLOWED_APPS)}.")
    return clean_type


def enqueue_action(
    user_id: int,
    device_id: int,
    action_type: str,
    params: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    uid = int(user_id)
    did = int(device_id)
    safe_params = params if isinstance(params, dict) else {}
    clean_type = validate_action_request(action_type, safe_params)
    risk = ALLOWED_ACTION_RISK[clean_type]

    conn = get_db()
    device = conn.execute(
        "SELECT id, device_name, status FROM companion_devices WHERE id = ? AND user_id = ?",
        (did, uid),
    ).fetchone()
    if device is None:
        raise LookupError("Companion device not found.")
    if device["status"] != "paired":
        raise ValueError("Device must complete pairing before receiving actions.")

    now = _iso()
    approval_id = None
    initial_status = "queued"

    if risk == "sensitive":
        initial_status = "pending_approval"
        approval = permission_manager.create_approval_request(
            uid,
            agent_id="desktop",
            action_type=f"companion_{clean_type}",
            summary=f"Run '{clean_type}' on {device['device_name']}",
            payload={"device_id": did, "action_type": clean_type, "params": safe_params},
            risk_level="sensitive",
        )
        approval_id = approval["id"]

    cursor = conn.execute(
        """
        INSERT INTO companion_actions (
            user_id, device_id, action_type, params_json, risk_level,
            status, approval_id, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (uid, did, clean_type, json.dumps(safe_params), risk, initial_status, approval_id, now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM companion_actions WHERE id = ?", (cursor.lastrowid,)).fetchone()
    return _action_dict(row)


def sync_action_with_approval(user_id: int, approval_id: int, decision: str) -> None:
    new_status = "queued" if decision == "approved" else "denied"
    conn = get_db()
    conn.execute(
        """
        UPDATE companion_actions
        SET status = ?, updated_at = ?
        WHERE user_id = ? AND approval_id = ? AND status = 'pending_approval'
        """,
        (new_status, _iso(), int(user_id), int(approval_id)),
    )
    conn.commit()


def list_actions(user_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        "SELECT * FROM companion_actions WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
        (int(user_id), max(1, min(int(limit), 100))),
    ).fetchall()
    return [_action_dict(r) for r in rows]


def poll_next_queued_action(device_id: int) -> Optional[Dict[str, Any]]:
    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute(
        """
        SELECT * FROM companion_actions
        WHERE device_id = ? AND status = 'queued'
        ORDER BY created_at ASC, id ASC
        LIMIT 1
        """,
        (int(device_id),),
    ).fetchone()
    if row is None:
        conn.rollback()
        return None
    conn.execute(
        "UPDATE companion_actions SET status = 'running', updated_at = ? WHERE id = ?",
        (_iso(), row["id"]),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM companion_actions WHERE id = ?", (row["id"],)).fetchone()
    return _action_dict(updated)


def complete_action(
    device_id: int,
    action_id: int,
    *,
    success: bool,
    result: Optional[Dict[str, Any]] = None,
    error: str = "",
) -> Optional[Dict[str, Any]]:
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM companion_actions WHERE id = ? AND device_id = ?",
        (int(action_id), int(device_id)),
    ).fetchone()
    if row is None:
        return None
    new_status = "completed" if success else "failed"
    conn.execute(
        """
        UPDATE companion_actions
        SET status = ?, result_json = ?, error = ?, updated_at = ?
        WHERE id = ? AND device_id = ?
        """,
        (new_status, json.dumps(result or {}), str(error or "")[:500], _iso(), int(action_id), int(device_id)),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM companion_actions WHERE id = ?", (int(action_id),)).fetchone()
    return _action_dict(updated)
