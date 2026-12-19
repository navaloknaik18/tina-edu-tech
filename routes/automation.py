"""Flask blueprint for SSRF-safe browser automation, summarization, and website monitors."""

from flask import Blueprint, current_app, g, jsonify, request

from services.automation import browser_agent
from services.jarvis import permission_manager

automation_bp = Blueprint("automation", __name__)

SENSITIVE_BROWSER_ACTIONS = ("form_submit", "purchase", "account_change", "download_file")


def _uid() -> int:
    return int(g.get("user_id") or 1)


def _error(message: str, status: int = 400):
    return jsonify({"success": False, "error": message}), status


@automation_bp.get("/api/automation/status")
def automation_status():
    pw = browser_agent.playwright_installed()
    return jsonify({
        "success": True,
        "safe_fetch_available": True,
        "playwright_available": pw,
        "interactive_mode": "playwright" if pw else "fetch-only",
        "monitors_count": len(browser_agent.list_monitors(_uid())),
    })


@automation_bp.post("/api/automation/fetch")
def fetch_url():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get("url"):
        return _error("Provide a valid 'url'.")
    try:
        page = browser_agent.fetch_page(str(data["url"]))
        return jsonify({"success": True, "page": page})
    except browser_agent.UnsafeURLError as exc:
        return _error(str(exc), 400)
    except ValueError as exc:
        return _error(str(exc), 400)
    except RuntimeError as exc:
        return _error(str(exc), 502)
    except Exception:
        current_app.logger.exception("Browser fetch failed")
        return _error("Could not fetch the requested page safely.", 502)


@automation_bp.post("/api/automation/summarize")
def summarize_url():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get("url"):
        return _error("Provide a valid 'url'.")
    try:
        summary = browser_agent.summarize_page(
            str(data["url"]),
            ai_client=current_app.extensions.get("tina_ai_client"),
            model=current_app.config.get("GROQ_MODEL"),
            answer_fn=current_app.extensions.get("tina_generate_verified_answer"),
        )
        return jsonify({"success": True, **summary})
    except browser_agent.UnsafeURLError as exc:
        return _error(str(exc), 400)
    except ValueError as exc:
        return _error(str(exc), 400)
    except RuntimeError as exc:
        return _error(str(exc), 502)
    except Exception:
        current_app.logger.exception("Browser summarization failed")
        return _error("Could not summarize the requested page.", 502)


@automation_bp.get("/api/automation/monitors")
def get_monitors():
    return jsonify({"success": True, "monitors": browser_agent.list_monitors(_uid())})


@automation_bp.post("/api/automation/monitors")
def create_monitor():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data.get("url"):
        return _error("Provide a valid 'url'.")
    try:
        monitor = browser_agent.add_monitor(_uid(), str(data["url"]), str(data.get("label", "")))
        return jsonify({"success": True, "monitor": monitor}), 201
    except browser_agent.UnsafeURLError as exc:
        return _error(str(exc), 400)
    except ValueError as exc:
        return _error(str(exc), 400)


@automation_bp.post("/api/automation/monitors/<int:monitor_id>/check")
def check_monitor(monitor_id: int):
    try:
        updated = browser_agent.check_monitor(_uid(), monitor_id)
    except browser_agent.UnsafeURLError as exc:
        return _error(str(exc), 400)
    except RuntimeError as exc:
        return _error(str(exc), 502)
    except ValueError as exc:
        return _error(str(exc), 400)
    if updated is None:
        return _error("Monitor not found.", 404)
    return jsonify({"success": True, "monitor": updated})


@automation_bp.delete("/api/automation/monitors/<int:monitor_id>")
def remove_monitor(monitor_id: int):
    if not browser_agent.delete_monitor(_uid(), monitor_id):
        return _error("Monitor not found.", 404)
    return jsonify({"success": True})


@automation_bp.post("/api/automation/action/propose")
def propose_browser_action():
    """Always require explicit user confirmation before form submits, purchases, or account changes."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    action_type = str(data.get("action_type", "")).strip().lower()
    url = str(data.get("url", "")).strip()
    if action_type not in SENSITIVE_BROWSER_ACTIONS:
        return _error(f"Unsupported action_type. Expected one of: {', '.join(SENSITIVE_BROWSER_ACTIONS)}.")
    try:
        safe_url = browser_agent.validate_public_url(url, resolve_dns=False)
    except browser_agent.UnsafeURLError as exc:
        return _error(str(exc), 400)

    approval = permission_manager.create_approval_request(
        _uid(),
        agent_id="browser",
        action_type=f"browser_{action_type}",
        summary=f"Confirm browser action '{action_type}' on {safe_url}",
        payload={"action_type": action_type, "url": safe_url, "details": str(data.get("details", ""))[:300]},
        risk_level="sensitive",
    )
    return jsonify({
        "success": True,
        "status": "awaiting_approval",
        "approval": approval,
    }), 202
