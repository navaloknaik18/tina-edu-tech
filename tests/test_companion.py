"""Phase 5 tests: Desktop Companion pairing, HMAC auth, replay protection, path traversal, allowlist, and approvals."""

import json
import secrets
import time

import pytest

from companion import actions as companion_actions
from services.automation import desktop_bridge


def _signed_headers(device_id, hmac_secret, method, path, body_bytes=b"", timestamp=None, nonce=None):
    ts = str(timestamp if timestamp is not None else int(time.time()))
    nc = nonce or secrets.token_urlsafe(16)
    sig = desktop_bridge.compute_request_signature(hmac_secret, ts, nc, method, path, body_bytes)
    return {
        "Content-Type": "application/json",
        "X-Tina-Device-Id": str(device_id),
        "X-Tina-Timestamp": ts,
        "X-Tina-Nonce": nc,
        "X-Tina-Signature": sig,
    }


def _pair_device(client, name="My Win11 PC", roots=None):
    start = client.post(
        "/api/companion/pair/start",
        json={"device_name": name, "allowed_roots": roots or []},
    )
    assert start.status_code == 201
    code = start.get_json()["pairing_code"]

    complete = client.post("/api/companion/agent/pair/complete", json={"pairing_code": code})
    assert complete.status_code == 200
    data = complete.get_json()
    return data["device_id"], data["hmac_secret"], code


def test_pairing_flow_is_single_use_and_secrets_never_exposed(client):
    device_id, hmac_secret, code = _pair_device(client)
    assert device_id > 0
    assert len(hmac_secret) >= 20

    # Code cannot be reused
    reuse = client.post("/api/companion/agent/pair/complete", json={"pairing_code": code})
    assert reuse.status_code == 401

    # Public devices list must NOT expose secret or pairing hash
    devices = client.get("/api/companion/devices").get_json()["devices"]
    assert len(devices) == 1
    assert "hmac_secret_enc" not in devices[0]
    assert "pairing_code_hash" not in devices[0]

    # Export must NOT expose secret or pairing hash
    exported = json.loads(client.get("/api/auth/export").data.decode("utf-8"))
    assert len(exported["companion_devices"]) == 1
    assert "hmac_secret_enc" not in exported["companion_devices"][0]


def test_hmac_heartbeat_replay_and_tamper_protection(client):
    device_id, hmac_secret, _ = _pair_device(client)
    hb_path = "/api/companion/agent/heartbeat"
    body = json.dumps({"snapshot": {"cpu_percent": 22.5, "ram_percent": 58.0, "battery_percent": 87}}).encode("utf-8")
    headers = _signed_headers(device_id, hmac_secret, "POST", hb_path, body)

    ok = client.post(hb_path, data=body, headers=headers)
    assert ok.status_code == 200

    # Replay same nonce -> rejected
    replay = client.post(hb_path, data=body, headers=headers)
    assert replay.status_code == 401

    # Tampered body with fresh nonce but old signature -> rejected
    bad_body = json.dumps({"snapshot": {"cpu_percent": 99.9}}).encode("utf-8")
    bad_headers = _signed_headers(device_id, hmac_secret, "POST", hb_path, body)
    tampered = client.post(hb_path, data=bad_body, headers=bad_headers)
    assert tampered.status_code == 401

    # Stale timestamp (>300s skew) -> rejected
    stale_headers = _signed_headers(device_id, hmac_secret, "POST", hb_path, body, timestamp=int(time.time()) - 600)
    stale = client.post(hb_path, data=body, headers=stale_headers)
    assert stale.status_code == 401

    # System Monitoring Agent now reports the real snapshot
    mon = client.post("/api/jarvis/orchestrate", json={"message": "Check my CPU usage and system health"}).get_json()
    assert "22.5" in mon["reply"]
    assert "58.0" in mon["reply"]


def test_sensitive_action_requires_approval_before_companion_poll(client):
    device_id, hmac_secret, _ = _pair_device(client)

    # Forbidden shell actions blocked immediately
    for bad_action in ("run_shell", "powershell", "cmd_exec", "terminal"):
        bad = client.post(
            "/api/companion/actions",
            json={"device_id": device_id, "action_type": bad_action, "params": {}},
        )
        assert bad.status_code == 403

    # Unapproved app blocked
    bad_app = client.post(
        "/api/companion/actions",
        json={"device_id": device_id, "action_type": "open_app", "params": {"app": "unknown_binary"}},
    )
    assert bad_app.status_code == 400

    # Allowed sensitive action enters pending_approval
    created = client.post(
        "/api/companion/actions",
        json={"device_id": device_id, "action_type": "open_app", "params": {"app": "vscode"}},
    )
    assert created.status_code == 201
    action = created.get_json()["action"]
    assert action["status"] == "pending_approval"
    approval_id = action["approval_id"]

    # Companion polling BEFORE approval receives NO action
    next_path = "/api/companion/agent/actions/next"
    poll_before = client.get(next_path, headers=_signed_headers(device_id, hmac_secret, "GET", next_path))
    assert poll_before.status_code == 200
    assert poll_before.get_json()["action"] is None

    # User approves -> action transitions to queued
    client.post(f"/api/jarvis/approvals/{approval_id}/decision", json={"decision": "approved"})

    # Companion polling AFTER approval receives the action
    poll_after = client.get(next_path, headers=_signed_headers(device_id, hmac_secret, "GET", next_path))
    assert poll_after.status_code == 200
    polled = poll_after.get_json()["action"]
    assert polled["id"] == action["id"]
    assert polled["status"] == "running"

    # Companion reports completion
    res_path = f"/api/companion/agent/actions/{action['id']}/result"
    res_body = json.dumps({"success": True, "result": {"app": "vscode", "launched": True}}).encode("utf-8")
    done = client.post(res_path, data=res_body, headers=_signed_headers(device_id, hmac_secret, "POST", res_path, res_body))
    assert done.status_code == 200
    assert done.get_json()["action"]["status"] == "completed"


def test_companion_local_executor_enforces_root_containment(tmp_path):
    allowed = tmp_path / "allowed"
    secret_dir = tmp_path / "secret"
    allowed.mkdir()
    secret_dir.mkdir()
    doc = allowed / "notes.txt"
    doc.write_text("Hello TINA", encoding="utf-8")
    secret_file = secret_dir / "passwords.txt"
    secret_file.write_text("nope", encoding="utf-8")

    # Safe read inside allowed root works
    res = companion_actions.execute_action(
        "read_document",
        {"path": str(doc)},
        allowed_roots=[str(allowed)],
    )
    assert res["content"] == "Hello TINA"

    # Path traversal outside allowed root blocked
    with pytest.raises(PermissionError):
        companion_actions.execute_action(
            "read_document",
            {"path": str(allowed / ".." / "secret" / "passwords.txt")},
            allowed_roots=[str(allowed)],
        )

    # Dry-run organize & create_folder work safely
    dry_create = companion_actions.execute_action(
        "create_folder",
        {"path": str(allowed / "sub")},
        allowed_roots=[str(allowed)],
        dry_run=True,
    )
    assert dry_create["created"] is False

    # Forbidden action blocked
    with pytest.raises(PermissionError):
        companion_actions.execute_action("powershell", {"cmd": "dir"}, allowed_roots=[str(allowed)])
