"""Dynamic Arena AI model discovery and honest capability classification.

Verified against https://platform.arena.ai/docs/api:
  - GET  /v1/models
  - POST /v1/chat/completions
  - POST /v1/responses (and /v1/responses/compact)
  - POST /v1/messages (alias /anthropic/v1/messages)

Dedicated REST endpoints for image generation (/v1/images/generations) and
video generation (/v1/videos) are NOT documented on Arena's public API gateway.
Capability detection relies strictly on verified metadata returned by
GET /v1/models and documented API endpoints — never on model name guesses.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from services.arena.client import ArenaClient
from services.arena.exceptions import ArenaError

DOCUMENTED_ENDPOINTS: List[str] = [
    "GET /v1/models",
    "POST /v1/chat/completions",
    "POST /v1/responses",
    "POST /v1/responses/compact",
    "POST /v1/messages",
]

DOCUMENTED_LIMITATIONS: List[str] = [
    "Arena AI's official API (https://platform.arena.ai/docs/api) exposes text/chat/code routing endpoints only.",
    "Standalone image generation endpoints (e.g. /v1/images/generations or /v1/images/edits) are not documented on api.arena.ai/v1.",
    "Standalone video generation endpoints (text-to-video or image-to-video) are not documented on api.arena.ai/v1.",
    "Multimodal models visible on Arena's web leaderboards are not automatically callable as media generation APIs.",
    "TINA does not fabricate undocumented endpoints, pretend chat text is generated media, or silently substitute another provider.",
]

RATE_LIMIT_NOTES: Dict[str, Any] = {
    "rpm": 4800,
    "tpm": 4000000,
    "rps": 40,
    "note": "Account-wide limits documented by Arena AI; HTTP 429 responses include Retry-After.",
}


def _normalize_modality_list(value: Any) -> List[str]:
    if isinstance(value, str):
        return [value.strip().lower()] if value.strip() else []
    if isinstance(value, (list, tuple, set)):
        return [str(item).strip().lower() for item in value if str(item).strip()]
    return []


def _extract_modalities(raw_model: Dict[str, Any]) -> Dict[str, List[str]]:
    modalities = raw_model.get("modalities")
    if isinstance(modalities, dict):
        return {
            "input": _normalize_modality_list(modalities.get("input")),
            "output": _normalize_modality_list(modalities.get("output")),
        }

    # Check architecture.input_modalities / output_modalities if returned by OpenAI-compatible gateways
    arch = raw_model.get("architecture")
    if isinstance(arch, dict):
        return {
            "input": _normalize_modality_list(arch.get("input_modalities")),
            "output": _normalize_modality_list(arch.get("output_modalities")),
        }

    return {"input": [], "output": []}


def normalize_model(raw_model: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Normalize a raw GET /v1/models record into a safe, capability-annotated dictionary."""
    if not isinstance(raw_model, dict):
        return None
    model_id = str(raw_model.get("id") or "").strip()
    if not model_id:
        return None

    modalities = _extract_modalities(raw_model)
    input_mods = modalities["input"]
    output_mods = modalities["output"]
    raw_caps = raw_model.get("capabilities") if isinstance(raw_model.get("capabilities"), dict) else {}

    # Strict rule: only mark a generation capability true when the API explicitly reports it.
    image_input = "image" in input_mods or bool(raw_caps.get("image_input"))
    image_generation = "image" in output_mods or bool(raw_caps.get("image_generation"))
    image_editing = bool(raw_caps.get("image_editing")) or (image_input and image_generation)
    video_input = "video" in input_mods or bool(raw_caps.get("video_input"))
    text_to_video = "video" in output_mods or bool(raw_caps.get("text_to_video"))
    image_to_video = bool(raw_caps.get("image_to_video")) or (image_input and text_to_video)

    # Default text chat availability for standard /v1/models entries unless output explicitly excludes text
    text_chat = ("text" in output_mods) or (not output_mods and not image_generation and not text_to_video)

    limits = raw_model.get("limit") if isinstance(raw_model.get("limit"), dict) else {}
    variants = raw_model.get("variants") if isinstance(raw_model.get("variants"), list) else []

    return {
        "id": model_id,
        "owned_by": str(raw_model.get("owned_by") or "arena").strip(),
        "is_router": model_id == "arena-auto",
        "modalities": modalities,
        "attachment": bool(raw_model.get("attachment", False)),
        "tool_call": bool(raw_model.get("tool_call", False)),
        "reasoning": bool(raw_model.get("reasoning", False)),
        "variants": [str(v) for v in variants[:8]],
        "limit": {
            "context": limits.get("context"),
            "output": limits.get("output"),
        },
        "capabilities": {
            "text_chat": text_chat,
            "image_input": image_input,
            "image_generation": image_generation,
            "image_editing": image_editing,
            "video_input": video_input,
            "text_to_video": text_to_video,
            "image_to_video": image_to_video,
        },
    }


def summarize_capabilities(models: List[Dict[str, Any]], *, configured: bool, error: Optional[str] = None) -> Dict[str, Any]:
    """Build an honest capability matrix from discovered models and documented endpoints."""
    text_models = [m["id"] for m in models if m["capabilities"]["text_chat"]]
    vision_models = [m["id"] for m in models if m["capabilities"]["image_input"]]
    image_gen_models = [m["id"] for m in models if m["capabilities"]["image_generation"]]
    image_edit_models = [m["id"] for m in models if m["capabilities"]["image_editing"]]
    t2v_models = [m["id"] for m in models if m["capabilities"]["text_to_video"]]
    i2v_models = [m["id"] for m in models if m["capabilities"]["image_to_video"]]

    unverified_media_reason = (
        "Not available via Arena AI's documented public API (api.arena.ai/v1). "
        "No verified image or video generation endpoint is exposed."
    )
    unconfigured_reason = "Arena AI is not configured yet. Add ARENA_API_KEY to your local .env file."

    def _cap(available: bool, cap_models: List[str], unavailable_reason: str) -> Dict[str, Any]:
        return {
            "available": available,
            "models": cap_models,
            "reason": None if available else (error or (unavailable_reason if configured else unconfigured_reason)),
        }

    return {
        "text_chat": _cap(
            bool(text_models) if configured else False,
            text_models,
            "No text chat models were returned by GET /v1/models.",
        ),
        "image_input": _cap(
            bool(vision_models),
            vision_models,
            "No vision/image-input models were reported by GET /v1/models.",
        ),
        "image_generation": _cap(
            bool(image_gen_models),
            image_gen_models,
            unverified_media_reason,
        ),
        "image_editing": _cap(
            bool(image_edit_models),
            image_edit_models,
            unverified_media_reason,
        ),
        "text_to_video": _cap(
            bool(t2v_models),
            t2v_models,
            unverified_media_reason,
        ),
        "image_to_video": _cap(
            bool(i2v_models),
            i2v_models,
            unverified_media_reason,
        ),
    }


def discover_models_and_capabilities(client: ArenaClient, *, use_cache: bool = True) -> Dict[str, Any]:
    """Fetch GET /v1/models when configured and compute normalized models & capabilities."""
    if not client.is_configured:
        return {
            "configured": False,
            "base_url": client.base_url,
            "models": [],
            "model_count": 0,
            "documented_endpoints": DOCUMENTED_ENDPOINTS,
            "capabilities": summarize_capabilities([], configured=False),
            "limitations": DOCUMENTED_LIMITATIONS,
            "rate_limits": RATE_LIMIT_NOTES,
        }

    payload = client.list_models(use_cache=use_cache)
    raw_items = payload.get("data") if isinstance(payload.get("data"), list) else []
    models = [item for item in (normalize_model(raw) for raw in raw_items) if item is not None]

    return {
        "configured": True,
        "base_url": client.base_url,
        "models": models,
        "model_count": len(models),
        "documented_endpoints": DOCUMENTED_ENDPOINTS,
        "capabilities": summarize_capabilities(models, configured=True),
        "limitations": DOCUMENTED_LIMITATIONS,
        "rate_limits": RATE_LIMIT_NOTES,
    }


def safe_capability_snapshot(client: ArenaClient) -> Dict[str, Any]:
    """Return status + capability summary without raising on upstream errors."""
    if not client.is_configured:
        return discover_models_and_capabilities(client)

    try:
        return discover_models_and_capabilities(client)
    except ArenaError as exc:
        return {
            "configured": True,
            "base_url": client.base_url,
            "models": [],
            "model_count": 0,
            "discovery_error": exc.message,
            "discovery_error_code": exc.code,
            "documented_endpoints": DOCUMENTED_ENDPOINTS,
            "capabilities": summarize_capabilities([], configured=True, error=exc.message),
            "limitations": DOCUMENTED_LIMITATIONS,
            "rate_limits": RATE_LIMIT_NOTES,
        }
