"""Flask blueprint for Arena AI discovery, capabilities, and guarded media endpoints."""

from __future__ import annotations

from flask import Blueprint, Response, current_app, g, jsonify, request

from db.connection import get_db
from services.arena.client import ArenaClient
from services.arena.exceptions import ArenaError, ArenaValidationError
from services.arena.image_generation import MAX_REFERENCE_IMAGE_BYTES, generate_arena_image
from services.arena.models import discover_models_and_capabilities, safe_capability_snapshot
from services.arena.video_generation import (
    generate_arena_video,
    get_arena_media_job,
    list_arena_media_history,
)

arena_bp = Blueprint("arena", __name__)

_EXT_BY_MIME = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "video/mp4": "mp4",
    "video/webm": "webm",
}


def _uid() -> int:
    return int(g.get("user_id") or 1)


def _arena_client() -> ArenaClient:
    return ArenaClient.from_app_config(current_app.config)


def _extract_prompt_model_and_image() -> tuple[object, str, bytes | None]:
    """Accept either JSON payload or multipart form-data with optional image upload."""
    if request.content_type and "multipart/form-data" in request.content_type.lower():
        prompt = request.form.get("prompt", "")
        model = (request.form.get("model") or "").strip()
        uploaded = request.files.get("image")
        image_bytes = None
        if uploaded is not None and (uploaded.filename or "").strip():
            image_bytes = uploaded.read(MAX_REFERENCE_IMAGE_BYTES + 1)
        return prompt, model, image_bytes

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ArenaValidationError("Send a valid JSON object or multipart form request.")
    prompt = data.get("prompt")
    model = str(data.get("model") or "").strip()
    return prompt, model, None


def _arena_error_response(exc: ArenaError):
    return jsonify(exc.to_dict()), exc.status_code


@arena_bp.get("/api/arena/status")
def arena_status():
    """Return Arena configuration state, verified endpoints, and capability summary (never credentials)."""
    client = _arena_client()
    snapshot = safe_capability_snapshot(client)
    return jsonify({
        "success": True,
        "provider": "arena",
        **snapshot,
    })


@arena_bp.get("/api/arena/models")
def arena_models():
    """Dynamically query GET /v1/models on Arena AI and return normalized model metadata."""
    client = _arena_client()
    if not client.is_configured:
        return jsonify({
            "success": False,
            "error": "Arena AI is not configured. Set ARENA_API_KEY in your local .env file.",
            "code": "arena_not_configured",
            "provider": "arena",
            "models": [],
        }), 503

    refresh = request.args.get("refresh") in ("1", "true", "yes")
    try:
        result = discover_models_and_capabilities(client, use_cache=not refresh)
    except ArenaError as exc:
        return _arena_error_response(exc)

    return jsonify({
        "success": True,
        "provider": "arena",
        **result,
    })


@arena_bp.get("/api/arena/capabilities")
def arena_capabilities():
    """Return honest capability flags and documented Arena API limitations."""
    client = _arena_client()
    snapshot = safe_capability_snapshot(client)
    return jsonify({
        "success": True,
        "provider": "arena",
        "configured": snapshot["configured"],
        "base_url": snapshot["base_url"],
        "capabilities": snapshot["capabilities"],
        "documented_endpoints": snapshot["documented_endpoints"],
        "limitations": snapshot["limitations"],
        "rate_limits": snapshot["rate_limits"],
        "discovery_error": snapshot.get("discovery_error"),
    })


@arena_bp.post("/api/arena/chat")
def arena_chat():
    """Explicit opt-in text completion endpoint using Arena's verified POST /v1/chat/completions.

    Does not change TINA's default AI provider (Groq) or existing /api/chat routes.
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _arena_error_response(ArenaValidationError("Send a valid JSON object."))

    raw_messages = data.get("messages")
    if raw_messages is None and isinstance(data.get("message"), str):
        raw_messages = [{"role": "user", "content": data["message"]}]

    model = str(data.get("model") or "arena-auto").strip()
    max_tokens = data.get("max_tokens", 256)
    temperature = data.get("temperature", 0.2)

    try:
        result = _arena_client().chat_completions(
            raw_messages,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return jsonify({
            "success": True,
            **result,
        })
    except ArenaError as exc:
        return _arena_error_response(exc)
    except Exception:
        current_app.logger.exception("Unexpected Arena chat endpoint error")
        return jsonify({
            "success": False,
            "error": "An unexpected error occurred while processing the Arena chat request.",
            "code": "arena_internal_error",
            "provider": "arena",
        }), 500


@arena_bp.post("/api/arena/images/generate")
def arena_generate_image():
    """Validate and guard Arena image generation; never fabricates endpoints or swaps providers."""
    try:
        prompt, model, image_bytes = _extract_prompt_model_and_image()
        result = generate_arena_image(
            _arena_client(),
            user_id=_uid(),
            prompt=prompt,
            model=model or None,
            reference_image_bytes=image_bytes,
        )
        return jsonify(result)
    except ArenaError as exc:
        return _arena_error_response(exc)
    except Exception:
        current_app.logger.exception("Unexpected Arena image endpoint error")
        return jsonify({
            "success": False,
            "error": "An unexpected error occurred while processing the Arena image request.",
            "code": "arena_internal_error",
            "provider": "arena",
        }), 500


@arena_bp.post("/api/arena/videos/generate")
def arena_generate_video():
    """Validate and guard Arena video generation; never fakes progress or download links."""
    try:
        prompt, model, image_bytes = _extract_prompt_model_and_image()
        result = generate_arena_video(
            _arena_client(),
            user_id=_uid(),
            prompt=prompt,
            model=model or None,
            reference_image_bytes=image_bytes,
        )
        return jsonify(result)
    except ArenaError as exc:
        return _arena_error_response(exc)
    except Exception:
        current_app.logger.exception("Unexpected Arena video endpoint error")
        return jsonify({
            "success": False,
            "error": "An unexpected error occurred while processing the Arena video request.",
            "code": "arena_internal_error",
            "provider": "arena",
        }), 500


@arena_bp.get("/api/arena/videos/jobs/<int:job_id>")
def arena_video_job_status(job_id: int):
    """Fetch a user-scoped Arena media job record for future async video polling."""
    job = get_arena_media_job(_uid(), job_id)
    if job is None:
        return jsonify({
            "success": False,
            "error": "Arena media job not found.",
            "code": "not_found",
            "provider": "arena",
        }), 404
    return jsonify({"success": True, "job": job})


@arena_bp.get("/api/arena/history")
def arena_media_history():
    """List user-scoped Arena media history records."""
    media_type = (request.args.get("type") or "").strip().lower()
    if media_type and media_type not in ("image", "video"):
        return jsonify({
            "success": False,
            "error": "Filter 'type' must be 'image' or 'video'.",
            "code": "arena_validation_error",
            "provider": "arena",
        }), 400
    raw_limit = request.args.get("limit", "30")
    try:
        limit = int(raw_limit)
    except (TypeError, ValueError):
        limit = 30
    items = list_arena_media_history(_uid(), media_type=media_type or None, limit=limit)
    return jsonify({
        "success": True,
        "provider": "arena",
        "items": items,
    })


@arena_bp.get("/api/arena/media/<int:media_id>")
def arena_get_media(media_id: int):
    """Serve stored Arena-generated media strictly to its owning user."""
    row = get_db().execute(
        """
        SELECT id, media_type, mime_type, media_data
        FROM arena_media_jobs
        WHERE id = ? AND user_id = ? AND media_data IS NOT NULL
        """,
        (media_id, _uid()),
    ).fetchone()
    if row is None or not row["media_data"]:
        return jsonify({
            "success": False,
            "error": "Generated Arena media not found.",
            "code": "not_found",
            "provider": "arena",
        }), 404

    mime_type = str(row["mime_type"] or "application/octet-stream")
    ext = _EXT_BY_MIME.get(mime_type, "bin")
    response = Response(bytes(row["media_data"]), mimetype=mime_type)
    response.headers["Cache-Control"] = "private, max-age=86400"
    if request.args.get("download") == "1":
        response.headers["Content-Disposition"] = (
            f'attachment; filename="tina-arena-{row["media_type"]}-{media_id}.{ext}"'
        )
    return response
