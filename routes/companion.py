"""Flask blueprint for pairing and communicating with the local Windows 11 Desktop Companion."""

from flask import Blueprint, current_app, g, jsonify, request

from services.automation import desktop_bridge

companion_bp = Blueprint("companion", __name__)


def _uid() -> int:
    return int(g.get("user_id") or 1)


def _error(message: str, status: int = 400):
    return jsonify({"success": False, "error": message}), status


def _auth_device():
    return desktop_bridge.verify_device_signature(
        device_id_raw=request.headers.get("X-Tina-Device-Id", ""),
        timestamp=request.headers.get("X-Tina-Timestamp", ""),
        nonce=request.headers.get("X-Tina-Nonce", ""),
        signature=request.headers.get("X-Tina-Signature", ""),
        method=request.method,
        path=request.path,
        body_bytes=request.get_data(cache=True) or b"",
        app_secret_key=current_app.config["SECRET_KEY"],
    )


# ---- User-session routes (CSRF protected) ----

@companion_bp.get("/api/companion/devices")
def get_devices():
    return jsonify({
        "success": True,
        "allowed_apps": list(desktop_bridge.ALLOWED_APPS),
        "allowed_actions": desktop_bridge.ALLOWED_ACTION_RISK,
        "devices": desktop_bridge.list_devices(_uid()),
    })


@companion_bp.post("/api/companion/pair/start")
def pair_start():
    data = request.get_json(silent=True) or {}
    device_name = data.get("device_name", "Windows PC")
    allowed_roots = data.get("allowed_roots") if isinstance(data.get("allowed_roots"), list) else []
    pairing = desktop_bridge.start_pairing(_uid(), device_name=device_name, allowed_roots=allowed_roots)
    return jsonify({"success": True, **pairing}), 201


@companion_bp.delete("/api/companion/devices/<int:device_id>")
def delete_device(device_id: int):
    if not desktop_bridge.revoke_device(_uid(), device_id):
        return _error("Device not found.", 404)
    return jsonify({"success": True})


@companion_bp.get("/api/companion/actions")
def get_actions():
    return jsonify({"success": True, "actions": desktop_bridge.list_actions(_uid())})


@companion_bp.post("/api/companion/actions")
def create_action():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    try:
        device_id = int(data.get("device_id"))
    except (TypeError, ValueError):
        return _error("Provide a valid 'device_id'.")
    action_type = data.get("action_type", "")
    params = data.get("params") if isinstance(data.get("params"), dict) else {}
    try:
        action = desktop_bridge.enqueue_action(_uid(), device_id, action_type, params=params)
        return jsonify({"success": True, "action": action}), 201
    except PermissionError as exc:
        return _error(str(exc), 403)
    except LookupError as exc:
        return _error(str(exc), 404)
    except ValueError as exc:
        return _error(str(exc), 400)


# ---- Companion daemon HMAC-authenticated routes ----

@companion_bp.post("/api/companion/agent/pair/complete")
def agent_pair_complete():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    paired = desktop_bridge.complete_pairing(
        str(data.get("pairing_code", "")),
        app_secret_key=current_app.config["SECRET_KEY"],
    )
    if paired is None:
        return _error("Invalid or expired pairing code.", 401)
    return jsonify({"success": True, **paired})


@companion_bp.post("/api/companion/agent/heartbeat")
def agent_heartbeat():
    device = _auth_device()
    if device is None:
        return _error("Invalid or expired companion signature.", 401)
    data = request.get_json(silent=True) or {}
    desktop_bridge.record_heartbeat(device["id"], snapshot=data.get("snapshot"))
    return jsonify({"success": True, "device_id": device["id"]})


@companion_bp.get("/api/companion/agent/actions/next")
def agent_next_action():
    device = _auth_device()
    if device is None:
        return _error("Invalid or expired companion signature.", 401)
    action = desktop_bridge.poll_next_queued_action(device["id"])
    return jsonify({"success": True, "action": action})


@companion_bp.post("/api/companion/agent/actions/<int:action_id>/result")
def agent_action_result(action_id: int):
    device = _auth_device()
    if device is None:
        return _error("Invalid or expired companion signature.", 401)
    data = request.get_json(silent=True) or {}
    updated = desktop_bridge.complete_action(
        device["id"],
        action_id,
        success=bool(data.get("success", False)),
        result=data.get("result") if isinstance(data.get("result"), dict) else {},
        error=str(data.get("error", "")),
    )
    if updated is None:
        return _error("Action not found for this device.", 404)
    return jsonify({"success": True, "action": updated})
