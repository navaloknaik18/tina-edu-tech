"""Progressive SSE streaming endpoint (`/api/chat/stream`) and AI provider status (`/api/ai/provider`)."""

import json
import re
from flask import Blueprint, Response, current_app, g, jsonify, request

from services.ai import provider as ai_provider
from services.ai.prompts import TINA_SYSTEM_PROMPT
from services.api_manager import api_manager
from services.jarvis import memory_service, orchestrator as jarvis_orchestrator
from services.jarvis.intent_engine import classify_jarvis_intent

chat_stream_bp = Blueprint("chat_stream", __name__)

_VIDEO_REQ_RE = re.compile(
    r"\b(generate|create|make|render|produce)\b.{0,24}\b(video|animation clip|mp4)\b",
    re.I,
)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _uid() -> int:
    return int(g.get("user_id") or 1)


@chat_stream_bp.get("/api/ai/provider")
def ai_provider_status():
    info = ai_provider.get_provider_info(
        current_app.extensions.get("tina_ai_client"),
        current_app.config,
    )
    return jsonify({"success": True, **info})


@chat_stream_bp.post("/api/chat/stream")
def chat_stream():
    """Stream TINA's reply progressively using Server-Sent Events (SSE).

    Reuses the exact same history sanitization, opt-in learning context, approved
    memories, external retrieval, and JARVIS routing as `/api/chat`.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "Send a valid JSON request."}), 400

    message = data.get("message")
    max_q = int(current_app.config.get("MAX_QUESTION_LENGTH", 4000))
    if not isinstance(message, str) or not message.strip():
        return jsonify({"success": False, "error": "Please enter a question."}), 400
    message = message.strip()
    if len(message) > max_q:
        return jsonify({"success": False, "error": "Your question is too long."}), 400

    mode = str(data.get("mode") or "auto").strip().lower()[:20]
    uid = _uid()
    ai_client = current_app.extensions.get("tina_ai_client")
    model = str(current_app.config.get("GROQ_MODEL", "openai/gpt-oss-20b"))
    temperature = float(current_app.config.get("AI_TEMPERATURE", 0.25))
    profile_ctx_fn = current_app.extensions.get("tina_profile_context")
    profile_ctx = profile_ctx_fn(uid) if callable(profile_ctx_fn) else ""
    history_builder = current_app.extensions.get("tina_build_history")
    history = history_builder(data.get("history", [])) if callable(history_builder) else []
    verified_fn = current_app.extensions.get("tina_generate_verified_answer")

    # 1. Honest video generation unavailability check
    if mode == "video" or (mode != "text" and _VIDEO_REQ_RE.search(message)):
        reply = (
            "Video generation is not connected to this TINA installation yet because no free or configured "
            "video provider adapter is active. I can still generate an educational image, create a slide deck "
            "outline, or find verified learning videos in the Learning Studio."
        )

        def _gen_video_notice():
            yield _sse("meta", {"routed_service": "video_unavailable", "video_available": False, "sources": []})
            yield _sse("token", {"token": reply})
            yield _sse("done", {"reply": reply, "sources": [], "routed_service": "video_unavailable"})

        return Response(_gen_video_notice(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # 2. Unified JARVIS operational routing inside stream
    if mode != "text":
        jarvis_cls = classify_jarvis_intent(message, ai_client=None)
        if jarvis_cls["source"] == "jarvis_rule" and jarvis_cls["intent"] in (
            "memory", "voice", "desktop", "browser", "communication",
            "productivity", "presentation", "monitoring", "iot",
        ):
            try:
                res = jarvis_orchestrator.orchestrate_request(
                    uid,
                    message,
                    ai_client=ai_client,
                    model=model,
                    answer_fn=verified_fn if ai_client else None,
                    profile_context=profile_ctx,
                    execute=True,
                )
            except Exception:
                current_app.logger.exception("Unified JARVIS stream routing failed")
                return jsonify({"success": False, "error": "TINA could not coordinate that assistant workflow."}), 500

            def _gen_jarvis():
                yield _sse("meta", {
                    "routed_service": jarvis_cls["intent"],
                    "routed_agent": res["agent"]["id"],
                    "task_id": res["task"]["id"],
                    "task_status": res["task"]["status"],
                    "sources": res.get("sources", []),
                })
                yield _sse("token", {"token": res["reply"]})
                yield _sse("done", {
                    "reply": res["reply"],
                    "sources": res.get("sources", []),
                    "routed_service": jarvis_cls["intent"],
                    "routed_agent": res["agent"]["id"],
                    "task_id": res["task"]["id"],
                    "task_status": res["task"]["status"],
                    "approvals": res.get("approvals", []),
                })

            return Response(_gen_jarvis(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # 3. Require configured AI provider for LLM streaming
    if ai_client is None:
        return jsonify({
            "success": False,
            "error": "The AI service is not configured. Check your GROQ_API_KEY in .env.",
        }), 503

    # Build grounded prompt with opt-in context & external references
    system_prompt = TINA_SYSTEM_PROMPT
    if profile_ctx:
        system_prompt += "\n\nSTUDENT-APPROVED LEARNING CONTEXT\n" + profile_ctx
    approved_memories = memory_service.format_memory_context(uid)
    if approved_memories:
        system_prompt += "\n\nUSER-APPROVED PERSONAL MEMORIES\n" + approved_memories

    routed = api_manager.fetch_context_for_chat(message, ai_client=ai_client, model=model)
    sources = routed.get("sources", [])
    if routed.get("context"):
        system_prompt += (
            "\n\nVERIFIED EXTERNAL REFERENCE DATA\n"
            "Only cite URLs explicitly present below and do not fabricate additional links or facts:\n"
            + routed["context"]
        )

    messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": message}]

    logger = current_app.logger

    def _event_stream():
        yield _sse("meta", {
            "routed_service": routed.get("intent", "general"),
            "model": model,
            "sources": sources,
        })
        parts = []
        try:
            for token in ai_provider.stream_chat(
                ai_client,
                messages,
                model=model,
                temperature=temperature,
                max_tokens=3000,
            ):
                parts.append(token)
                yield _sse("token", {"token": token})
            full_reply = "".join(parts).strip()
            yield _sse("done", {
                "reply": full_reply,
                "model": model,
                "routed_service": routed.get("intent", "general"),
                "sources": sources,
            })
        except ai_provider.AIProviderError as exc:
            yield _sse("error", {"error": str(exc)})
        except Exception:
            logger.exception("Unexpected streaming error")
            yield _sse("error", {"error": "TINA encountered an error while generating this answer. Please try again."})

    return Response(
        _event_stream(),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
