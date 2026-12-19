"""Central JARVIS Orchestrator: intent → plan → authorize → execute → audit."""

import logging
from typing import Any, Callable, Dict, List, Optional

from db.connection import get_db
from services.agents.base_agent import AgentContext
from services.agents.specialized import get_agent_instance
from services.jarvis import memory_service, permission_manager, task_manager
from services.jarvis.agent_registry import get_agent, select_agent_for_intent
from services.jarvis.intent_engine import classify_jarvis_intent

logger = logging.getLogger("tina.jarvis.orchestrator")


def _utc_now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def _audit(user_id: int, action: str, details: str = "") -> None:
    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO audit_logs (user_id, action, details, created_at) VALUES (?, ?, ?, ?)",
            (int(user_id), action[:80], str(details)[:500], _utc_now()),
        )
        conn.commit()
    except Exception:
        pass


def build_plan(goal: str, classification: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Decompose a user request into explicit bounded tool steps."""
    intent = classification["intent"]
    agent_id = classification["agent_id"]

    if intent == "desktop":
        return [
            {
                "title": "Validate requested desktop action against Windows companion allowlist",
                "agent_id": agent_id,
                "tool_name": "companion_list_files",
                "risk_level": "read",
            },
            {
                "title": f"Request approval for local desktop operation: {goal[:100]}",
                "agent_id": agent_id,
                "tool_name": "companion_open_app",
                "risk_level": "sensitive",
            },
        ]

    if intent == "communication":
        return [
            {
                "title": "Draft communication or calendar proposal",
                "agent_id": agent_id,
                "tool_name": "task_plan",
                "risk_level": "read",
            },
            {
                "title": "Await explicit user approval before sending or modifying external account",
                "agent_id": agent_id,
                "tool_name": "email_draft",
                "risk_level": "sensitive",
            },
        ]

    if intent == "iot":
        return [
            {
                "title": "Check IoT device registry and authorization",
                "agent_id": agent_id,
                "tool_name": "iot_status_read",
                "risk_level": "read",
            },
            {
                "title": "Await user confirmation before sending device command",
                "agent_id": agent_id,
                "tool_name": "iot_command_propose",
                "risk_level": "sensitive",
            },
        ]

    if intent == "browser":
        return [
            {
                "title": "Inspect and validate target URL safely (SSRF-guarded)",
                "agent_id": agent_id,
                "tool_name": "web_summarize",
                "risk_level": "read",
            },
            {
                "title": "Prepare structured summary or assisted action",
                "agent_id": agent_id,
                "tool_name": "web_fetch",
                "risk_level": "read",
            },
        ]

    if intent == "research":
        return [
            {
                "title": "Gather multi-source verified references",
                "agent_id": agent_id,
                "tool_name": "search_books",
                "risk_level": "read",
            },
            {
                "title": "Synthesize findings with citations and uncertainty notes",
                "agent_id": agent_id,
                "tool_name": "cite",
                "risk_level": "read",
            },
        ]

    if intent == "coding":
        return [
            {
                "title": "Analyze coding request and relevant references",
                "agent_id": agent_id,
                "tool_name": "search_programming",
                "risk_level": "read",
            },
            {
                "title": "Produce reviewed guidance, tests, or explanation",
                "agent_id": agent_id,
                "tool_name": "chat_llm",
                "risk_level": "read",
            },
        ]

    if intent == "presentation":
        return [
            {
                "title": "Outline slide structure and speaker notes",
                "agent_id": agent_id,
                "tool_name": "notes_generate",
                "risk_level": "write",
            },
            {
                "title": "Prepare presentation deck specification",
                "agent_id": agent_id,
                "tool_name": "pptx_generate",
                "risk_level": "write",
            },
        ]

    if intent == "memory":
        return [
            {
                "title": "Inspect user-approved personal memories",
                "agent_id": "main_jarvis",
                "tool_name": "memory_read",
                "risk_level": "read",
            },
        ]

    if intent == "voice":
        return [
            {
                "title": "Check current female voice configuration and preferences",
                "agent_id": agent_id,
                "tool_name": "voice_tts",
                "risk_level": "read",
            },
        ]

    if intent == "productivity":
        return [
            {
                "title": "Review workspace notes and plans",
                "agent_id": agent_id,
                "tool_name": "notes_read",
                "risk_level": "read",
            },
        ]

    if intent == "monitoring":
        return [
            {
                "title": "Read latest system health snapshot (companion if paired)",
                "agent_id": agent_id,
                "tool_name": "system_status_read",
                "risk_level": "read",
            },
        ]

    # Default single- or two-step intelligent response
    step_tool = "search_academic" if intent in ("academic", "math", "chemistry", "biology") else (
        "search_jobs" if intent == "career" else (
            "search_programming" if intent == "programming" else (
                "search_news" if intent == "news" else (
                    "search_books" if intent == "books" else "chat_llm"
                )
            )
        )
    )
    steps = [
        {
            "title": f"Analyze request with {classification['agent_name']}",
            "agent_id": agent_id,
            "tool_name": step_tool,
            "risk_level": "read",
        }
    ]
    if step_tool != "chat_llm" and get_agent(agent_id) and "chat_llm" in get_agent(agent_id).allowed_tools:
        steps.append(
            {
                "title": "Synthesize clear final answer",
                "agent_id": agent_id,
                "tool_name": "chat_llm",
                "risk_level": "read",
            }
        )
    return steps


def _execute_safe_step(
    user_id: int,
    goal: str,
    classification: Dict[str, Any],
    step: Dict[str, Any],
    *,
    ai_client: Any = None,
    model: Optional[str] = None,
    answer_fn: Optional[Callable] = None,
    profile_context: str = "",
) -> Dict[str, Any]:
    agent = get_agent_instance(step["agent_id"])
    ctx = AgentContext(
        user_id=user_id,
        goal=goal,
        intent=classification["intent"],
        params=classification.get("params") or {},
        ai_client=ai_client,
        model=model,
        answer_fn=answer_fn,
        profile_context=profile_context,
        memory_context=memory_service.format_memory_context(user_id),
    )
    result = agent.run_step(ctx, step["tool_name"], step["title"])
    return {
        "output": result.output,
        "sources": result.sources,
        "verified": result.verified,
        "agent_id": result.agent_id,
    }


def orchestrate_request(
    user_id: int,
    goal: str,
    *,
    ai_client: Any = None,
    model: Optional[str] = None,
    answer_fn: Optional[Callable] = None,
    profile_context: str = "",
    execute: bool = True,
) -> Dict[str, Any]:
    """Plan, authorize, and execute a JARVIS request end-to-end with audit logging."""
    uid = int(user_id)
    cleaned_goal = str(goal or "").strip()[:4000]
    if not cleaned_goal:
        raise ValueError("Please provide a request or instruction for TINA.")

    classification = classify_jarvis_intent(cleaned_goal, ai_client=ai_client, model=model)
    agent = select_agent_for_intent(classification["intent"])
    planned_steps = build_plan(cleaned_goal, classification)

    # Validate every step against explicit agent tool permissions before creating/running
    sanitized_steps = []
    for step in planned_steps:
        auth = permission_manager.authorize_tool(step["agent_id"], step["tool_name"])
        if not auth["allowed"]:
            raise PermissionError(auth["reason"])
        sanitized_steps.append({**step, "risk_level": auth["risk_level"]})

    title = cleaned_goal[:80] + ("…" if len(cleaned_goal) > 80 else "")
    task = task_manager.create_task(
        uid,
        title=title,
        goal=cleaned_goal,
        intent=classification["intent"],
        assigned_agent=agent.agent_id,
        steps=sanitized_steps,
        context={"params": classification["params"], "intent_source": classification["source"]},
    )
    _audit(uid, "jarvis_task_created", f"task_id={task['id']} agent={agent.agent_id} intent={classification['intent']}")

    if not execute:
        return {
            "task": task,
            "agent": agent.to_dict(),
            "classification": classification,
            "reply": f"Planned {len(task['steps'])} step(s) with {agent.name}.",
            "sources": [],
            "approvals": [],
        }

    task_manager.update_task_status(uid, task["id"], "running")
    sources: List[Dict[str, str]] = []
    outputs: List[str] = []
    created_approvals: List[Dict[str, Any]] = []
    paused_for_approval = False
    failed_message = ""

    for step in task["steps"]:
        auth = permission_manager.authorize_tool(step["agent_id"], step["tool_name"])
        if not auth["allowed"]:
            failed_message = auth["reason"]
            task_manager.update_step_status(uid, step["id"], "failed", error=failed_message)
            break

        if auth["requires_approval"]:
            approval = permission_manager.create_approval_request(
                uid,
                agent_id=step["agent_id"],
                action_type=step["tool_name"],
                summary=f"{agent.name} requests permission: {step['title']}",
                payload={"goal": cleaned_goal, "intent": classification["intent"]},
                task_id=task["id"],
                step_id=step["id"],
                risk_level=auth["risk_level"],
            )
            created_approvals.append(approval)
            task_manager.update_step_status(
                uid,
                step["id"],
                "awaiting_approval",
                output=f"Waiting for user approval (request #{approval['id']}).",
            )
            paused_for_approval = True
            break

        task_manager.update_step_status(uid, step["id"], "running")
        try:
            result = _execute_safe_step(
                uid,
                cleaned_goal,
                classification,
                step,
                ai_client=ai_client,
                model=model,
                answer_fn=answer_fn,
                profile_context=profile_context,
            )
            task_manager.update_step_status(uid, step["id"], "completed", output=result["output"])
            if result.get("output"):
                outputs.append(result["output"])
            if result.get("sources"):
                sources.extend(result["sources"])
        except Exception as exc:
            logger.warning("JARVIS step failed agent=%s tool=%s err=%s", step["agent_id"], step["tool_name"], type(exc).__name__)
            failed_message = f"Step '{step['title']}' failed safely: {type(exc).__name__}"
            task_manager.update_step_status(uid, step["id"], "failed", error=failed_message)
            break

    if failed_message:
        final_status = "failed"
        reply = failed_message
    elif paused_for_approval:
        final_status = "awaiting_approval"
        reply = (
            f"{agent.name} paused before a sensitive action and created approval request "
            f"#{created_approvals[0]['id']}. Review and approve or deny it to continue."
        )
    else:
        final_status = "completed"
        reply = outputs[-1] if outputs else f"{agent.name} completed your request."

    updated_task = task_manager.update_task_status(
        uid,
        task["id"],
        final_status,
        result_summary=reply[:4000],
        error_message=failed_message,
    )
    _audit(uid, f"jarvis_task_{final_status}", f"task_id={task['id']} agent={agent.agent_id}")

    return {
        "task": updated_task,
        "agent": agent.to_dict(),
        "classification": classification,
        "reply": reply,
        "sources": sources[:6],
        "approvals": created_approvals,
    }
