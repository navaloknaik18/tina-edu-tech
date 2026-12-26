"""Arena AI video generation service adapter.

Honesty & safety contract:
- Validates prompt length, optional model id, and optional reference image bytes.
- Verifies dynamic capabilities returned by GET /v1/models.
- NEVER fabricates video endpoints, fake progress bars, or fake download links.
- NEVER silently substitutes another provider.
- Provides user-scoped job lookup ready for a future verified async video API.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from db.connection import get_db
from services.arena.client import ArenaClient
from services.arena.exceptions import (
    ArenaConfigurationError,
    ArenaUnsupportedCapabilityError,
    ArenaValidationError,
)
from services.arena.image_generation import validate_reference_image
from services.arena.models import DOCUMENTED_ENDPOINTS, discover_models_and_capabilities

MAX_VIDEO_PROMPT_LENGTH = 1500


def validate_video_prompt(raw_prompt: Any) -> str:
    if not isinstance(raw_prompt, str):
        raise ArenaValidationError("Enter a description for the video.")
    prompt = raw_prompt.strip()
    if not prompt:
        raise ArenaValidationError("Enter a description for the video.")
    if len(prompt) > MAX_VIDEO_PROMPT_LENGTH:
        raise ArenaValidationError(f"Video prompts must be {MAX_VIDEO_PROMPT_LENGTH} characters or fewer.")
    return prompt


def _dispatch_verified_video_generation(
    client: ArenaClient,
    *,
    prompt: str,
    model: str,
    reference_image_bytes: Optional[bytes] = None,
    reference_mime_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Extension hook for a future verified async Arena AI video-generation endpoint.

    Intentionally unimplemented until Arena AI officially documents a REST
    video-generation and job-polling schema on https://platform.arena.ai/docs/api.
    """
    raise ArenaUnsupportedCapabilityError(
        "image_to_video" if reference_image_bytes is not None else "text_to_video",
        (
            "Arena AI reported a video-capable model, but no verified Arena video-generation "
            "and status-polling endpoint schema is officially documented yet on platform.arena.ai/docs/api."
        ),
        documented_endpoints=DOCUMENTED_ENDPOINTS,
    )


def generate_arena_video(
    client: ArenaClient,
    *,
    user_id: int,
    prompt: Any,
    model: Optional[str] = None,
    reference_image_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    """Validate a video request, verify Arena capabilities, and fail honestly if unavailable."""
    clean_prompt = validate_video_prompt(prompt)
    reference_mime = validate_reference_image(reference_image_bytes)
    cap_key = "image_to_video" if reference_mime is not None else "text_to_video"

    if not client.is_configured:
        raise ArenaConfigurationError()

    discovery = discover_models_and_capabilities(client)
    cap_info = discovery["capabilities"].get(cap_key, {})
    if not cap_info.get("available"):
        action_label = "image-to-video generation" if cap_key == "image_to_video" else "text-to-video generation"
        raise ArenaUnsupportedCapabilityError(
            cap_key,
            (
                f"Arena AI {action_label} is not available through the documented public API "
                "(https://api.arena.ai/v1). Only text/chat/code endpoints and GET /v1/models "
                "are currently documented. No fake progress bar or download link was created."
            ),
            documented_endpoints=DOCUMENTED_ENDPOINTS,
        )

    available_models = cap_info.get("models") or []
    selected_model = (model or "").strip() or (available_models[0] if available_models else "")
    if selected_model and available_models and selected_model not in available_models:
        raise ArenaValidationError(
            f"Model '{selected_model}' is not listed as supporting {cap_key.replace('_', ' ')}."
        )

    return _dispatch_verified_video_generation(
        client,
        prompt=clean_prompt,
        model=selected_model,
        reference_image_bytes=reference_image_bytes,
        reference_mime_type=reference_mime,
    )


def get_arena_media_job(user_id: int, job_id: int) -> Optional[Dict[str, Any]]:
    """Return a user-scoped Arena media job record without exposing binary BLOB data."""
    row = get_db().execute(
        """
        SELECT id, media_type, mode, prompt, model, provider, status,
               error_message, external_job_id, mime_type,
               CASE WHEN media_data IS NOT NULL AND length(media_data) > 0 THEN 1 ELSE 0 END AS has_media,
               created_at, updated_at
        FROM arena_media_jobs
        WHERE id = ? AND user_id = ?
        """,
        (job_id, user_id),
    ).fetchone()
    if row is None:
        return None
    item = dict(row)
    has_media = bool(item.pop("has_media", 0))
    if has_media:
        item["media_url"] = f"/api/arena/media/{item['id']}"
        item["download_url"] = f"/api/arena/media/{item['id']}?download=1"
    return item


def list_arena_media_history(user_id: int, *, media_type: Optional[str] = None, limit: int = 30) -> list[Dict[str, Any]]:
    """List user-scoped Arena media generation history entries."""
    safe_limit = max(1, min(100, int(limit)))
    if media_type in ("image", "video"):
        rows = get_db().execute(
            """
            SELECT id, media_type, mode, prompt, model, provider, status,
                   error_message, external_job_id, mime_type,
                   CASE WHEN media_data IS NOT NULL AND length(media_data) > 0 THEN 1 ELSE 0 END AS has_media,
                   created_at, updated_at
            FROM arena_media_jobs
            WHERE user_id = ? AND media_type = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_id, media_type, safe_limit),
        ).fetchall()
    else:
        rows = get_db().execute(
            """
            SELECT id, media_type, mode, prompt, model, provider, status,
                   error_message, external_job_id, mime_type,
                   CASE WHEN media_data IS NOT NULL AND length(media_data) > 0 THEN 1 ELSE 0 END AS has_media,
                   created_at, updated_at
            FROM arena_media_jobs
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_id, safe_limit),
        ).fetchall()

    items: list[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        has_media = bool(item.pop("has_media", 0))
        if has_media:
            item["media_url"] = f"/api/arena/media/{item['id']}"
            item["download_url"] = f"/api/arena/media/{item['id']}?download=1"
        items.append(item)
    return items
