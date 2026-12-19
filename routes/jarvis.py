"""Flask blueprint exposing TINA JARVIS Core Intelligence, Memory, Tasks, and Approvals."""

from flask import Blueprint, current_app, g, jsonify, request

from services.jarvis import memory_service, orchestrator, permission_manager, task_manager
from services.jarvis.agent_registry import get_agent, list_agents

jarvis_bp = Blueprint("jarvis", __name__)


def _uid() -> int:
    return int(g.get("user_id") or 1)


def _error(message: str, status: int = 400):
    return jsonify({"success": False, "error": message}), status


def _json_obj():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


@jarvis_bp.get("/api/jarvis/status")
def jarvis_status():
    uid = _uid()
    pending_approvals = permission_manager.list_approvals(uid, status="pending", limit=50)
    unread = task_manager.list_notifications(uid, unread_only=True, limit=50)
    return jsonify({
        "success": True,
        "engine": "TINA JARVIS Core",
        "phase": 2,
        "ai_configured": bool(current_app.extensions.get("tina_ai_client")),
        "agents_count": len(list_agents()),
        "memory_enabled": memory_service.is_memory_enabled(uid),
        "pending_approvals_count": len(pending_approvals),
        "unread_notifications_count": len(unread),
    })


@jarvis_bp.get("/api/jarvis/agents")
def jarvis_agents():
    return jsonify({"success": True, "agents": list_agents()})


@jarvis_bp.get("/api/jarvis/agents/<agent_id>")
def jarvis_agent_detail(agent_id: str):
    spec = get_agent(agent_id)
    if spec is None:
        return _error("Agent not found.", 404)
    return jsonify({"success": True, "agent": spec.to_dict()})


@jarvis_bp.post("/api/jarvis/orchestrate")
def jarvis_orchestrate():
    data = _json_obj()
    if data is None:
        return _error("Send a valid JSON request.")
    goal = data.get("message") or data.get("goal")
    if not isinstance(goal, str) or not goal.strip():
        return _error("Provide a 'message' or 'goal' for TINA to handle.")
    execute = data.get("execute", True)
    if not isinstance(execute, bool):
        return _error("'execute' must be true or false.")

    uid = _uid()
    profile_ctx_fn = current_app.extensions.get("tina_profile_context")
    profile_context = profile_ctx_fn(uid) if callable(profile_ctx_fn) else ""
    try:
        result = orchestrator.orchestrate_request(
            uid,
            goal,
            ai_client=current_app.extensions.get("tina_ai_client"),
            model=current_app.config.get("GROQ_MODEL"),
            answer_fn=current_app.extensions.get("tina_generate_verified_answer"),
            profile_context=profile_context,
            execute=execute,
        )
        return jsonify({"success": True, **result})
    except ValueError as exc:
        return _error(str(exc), 400)
    except PermissionError as exc:
        return _error(str(exc), 403)
    except Exception:
        current_app.logger.exception("JARVIS orchestrator error")
        return _error("TINA could not process this workflow right now.", 500)


@jarvis_bp.get("/api/jarvis/tasks")
def jarvis_list_tasks():
    status = request.args.get("status", "").strip().lower() or None
    try:
        limit = int(request.args.get("limit", "30"))
    except ValueError:
        limit = 30
    return jsonify({
        "success": True,
        "tasks": task_manager.list_tasks(_uid(), status=status, limit=limit),
    })


@jarvis_bp.get("/api/jarvis/tasks/<int:task_id>")
def jarvis_get_task(task_id: int):
    task = task_manager.get_task(_uid(), task_id)
    if task is None:
        return _error("Task not found.", 404)
    return jsonify({"success": True, "task": task})


@jarvis_bp.post("/api/jarvis/tasks/<int:task_id>/cancel")
def jarvis_cancel_task(task_id: int):
    uid = _uid()
    task = task_manager.get_task(uid, task_id)
    if task is None:
        return _error("Task not found.", 404)
    if task["status"] in ("completed", "cancelled"):
        return _error(f"Task is already {task['status']}.", 409)
    updated = task_manager.update_task_status(uid, task_id, "cancelled", result_summary="Cancelled by user.")
    return jsonify({"success": True, "task": updated})


@jarvis_bp.get("/api/jarvis/approvals")
def jarvis_list_approvals():
    status = request.args.get("status", "").strip().lower() or None
    return jsonify({
        "success": True,
        "approvals": permission_manager.list_approvals(_uid(), status=status),
    })


@jarvis_bp.post("/api/jarvis/approvals/<int:approval_id>/decision")
def jarvis_approval_decision(approval_id: int):
    data = _json_obj()
    if data is None:
        return _error("Send a valid JSON request.")
    decision = str(data.get("decision", "")).strip().lower()
    note = str(data.get("note", "")).strip()
    try:
        updated = permission_manager.resolve_approval(_uid(), approval_id, decision, note=note)
    except ValueError as exc:
        return _error(str(exc), 400)
    if updated is None:
        return _error("Approval request not found.", 404)
    if str(updated.get("action_type", "")).startswith("companion_"):
        from services.automation import desktop_bridge
        desktop_bridge.sync_action_with_approval(_uid(), approval_id, decision)
    return jsonify({"success": True, "approval": updated})


@jarvis_bp.get("/api/jarvis/memories")
def jarvis_list_memories():
    category = request.args.get("category", "").strip().lower() or None
    return jsonify({
        "success": True,
        "memory_enabled": memory_service.is_memory_enabled(_uid()),
        "categories": list(memory_service.VALID_CATEGORIES),
        "memories": memory_service.list_memories(_uid(), category=category),
    })


@jarvis_bp.post("/api/jarvis/memories")
def jarvis_save_memory():
    data = _json_obj()
    if data is None:
        return _error("Send a valid JSON request.")
    try:
        memory = memory_service.save_memory(
            _uid(),
            category=data.get("category", "preference"),
            key=data.get("key", ""),
            value=data.get("value", ""),
            source="user",
            approved=bool(data.get("approved", True)),
        )
        return jsonify({"success": True, "memory": memory}), 201
    except ValueError as exc:
        return _error(str(exc), 400)


@jarvis_bp.put("/api/jarvis/memories/<int:memory_id>")
def jarvis_update_memory(memory_id: int):
    data = _json_obj()
    if data is None:
        return _error("Send a valid JSON request.")
    try:
        memory = memory_service.update_memory(
            _uid(),
            memory_id,
            category=data.get("category") if "category" in data else None,
            key=data.get("key") if "key" in data else None,
            value=data.get("value") if "value" in data else None,
            approved=bool(data.get("approved")) if "approved" in data else None,
        )
    except ValueError as exc:
        return _error(str(exc), 400)
    if memory is None:
        return _error("Memory not found.", 404)
    return jsonify({"success": True, "memory": memory})


@jarvis_bp.delete("/api/jarvis/memories/<int:memory_id>")
def jarvis_delete_memory(memory_id: int):
    if not memory_service.delete_memory(_uid(), memory_id):
        return _error("Memory not found.", 404)
    return jsonify({"success": True})


@jarvis_bp.get("/api/jarvis/notifications")
def jarvis_notifications():
    unread_only = request.args.get("unread", "").lower() in ("1", "true", "yes")
    return jsonify({
        "success": True,
        "notifications": task_manager.list_notifications(_uid(), unread_only=unread_only),
    })


@jarvis_bp.post("/api/jarvis/notifications/read")
def jarvis_mark_read():
    data = _json_obj() or {}
    nid = data.get("id")
    if nid is not None:
        try:
            nid = int(nid)
        except (TypeError, ValueError):
            return _error("Invalid notification ID.")
    updated = task_manager.mark_notifications_read(_uid(), notification_id=nid)
    return jsonify({"success": True, "updated": updated})
