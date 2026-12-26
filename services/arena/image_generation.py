"""Arena AI image generation service adapter.

Honesty & safety contract:
- Validates prompt length, optional model id, and optional uploaded image bytes.
- Verifies dynamic capabilities returned by GET /v1/models.
- NEVER calls undocumented/fabricated image endpoints.
- NEVER treats a text completion as a generated image.
- NEVER silently substitutes another provider (e.g. Pollinations, OpenAI, HF).
- Keeps persistence helpers ready for future verified Arena image endpoints.
"""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Dict, Optional

from PIL import Image, UnidentifiedImageError

from db.connection import get_db
from services.arena.client import ArenaClient
from services.arena.exceptions import (
    ArenaConfigurationError,
    ArenaUnsupportedCapabilityError,
    ArenaValidationError,
)
from services.arena.models import DOCUMENTED_ENDPOINTS, discover_models_and_capabilities

MAX_PROMPT_LENGTH = 1500
MAX_REFERENCE_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def validate_image_prompt(raw_prompt: Any) -> str:
    if not isinstance(raw_prompt, str):
        raise ArenaValidationError("Enter a text description for the image.")
    prompt = raw_prompt.strip()
    if not prompt:
        raise ArenaValidationError("Enter a text description for the image.")
    if len(prompt) > MAX_PROMPT_LENGTH:
        raise ArenaValidationError(f"Image prompts must be {MAX_PROMPT_LENGTH} characters or fewer.")
    return prompt


def validate_reference_image(image_bytes: Optional[bytes]) -> Optional[str]:
    """Validate optional uploaded image bytes via Pillow and return MIME type."""
    if image_bytes is None:
        return None
    if not image_bytes:
        raise ArenaValidationError("The uploaded image file is empty.")
    if len(image_bytes) > MAX_REFERENCE_IMAGE_BYTES:
        raise ArenaValidationError("Uploaded image must be 5 MB or smaller.")
    try:
        with Image.open(BytesIO(image_bytes)) as img:
            fmt = img.format
            if fmt not in ALLOWED_IMAGE_FORMATS:
                raise ArenaValidationError("Unsupported image format. Upload a JPG, PNG, or WebP image.")
            img.verify()
        with Image.open(BytesIO(image_bytes)) as img_check:
            img_check.load()
        return ALLOWED_IMAGE_FORMATS[fmt]
    except ArenaValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ArenaValidationError("The uploaded file is not a valid image.") from exc


def _record_media_result(
    *,
    user_id: int,
    media_type: str,
    mode: str,
    prompt: str,
    model: str,
    status: str,
    mime_type: str = "",
    media_data: Optional[bytes] = None,
    external_job_id: str = "",
    error_message: str = "",
) -> int:
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db()
    cursor = conn.execute(
        """
        INSERT INTO arena_media_jobs (
            user_id, media_type, mode, prompt, model, provider, status,
            error_message, external_job_id, mime_type, media_data, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, 'arena', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            media_type,
            mode,
            prompt,
            model,
            status,
            error_message,
            external_job_id,
            mime_type,
            media_data,
            now,
            now,
        ),
    )
    conn.commit()
    return int(cursor.lastrowid)


def _dispatch_verified_image_generation(
    client: ArenaClient,
    *,
    prompt: str,
    model: str,
    reference_image_bytes: Optional[bytes] = None,
    reference_mime_type: Optional[str] = None,
) -> Dict[str, Any]:
    """Extension hook for a future verified Arena AI image-generation endpoint.

    Intentionally unimplemented until Arena AI officially documents a REST
    image-generation/editing schema on https://platform.arena.ai/docs/api.
    """
    raise ArenaUnsupportedCapabilityError(
        "image_editing" if reference_image_bytes is not None else "image_generation",
        (
            "Arena AI reported an image-capable model, but no verified Arena image-generation "
            "REST endpoint schema is officially documented yet on platform.arena.ai/docs/api."
        ),
        documented_endpoints=DOCUMENTED_ENDPOINTS,
    )


def generate_arena_image(
    client: ArenaClient,
    *,
    user_id: int,
    prompt: Any,
    model: Optional[str] = None,
    reference_image_bytes: Optional[bytes] = None,
) -> Dict[str, Any]:
    """Validate an image request, verify Arena capabilities, and dispatch only if verified."""
    clean_prompt = validate_image_prompt(prompt)
    reference_mime = validate_reference_image(reference_image_bytes)
    mode = "image_edit" if reference_mime is not None else "text_to_image"
    cap_key = "image_editing" if reference_mime is not None else "image_generation"

    if not client.is_configured:
        raise ArenaConfigurationError()

    discovery = discover_models_and_capabilities(client)
    cap_info = discovery["capabilities"].get(cap_key, {})
    if not cap_info.get("available"):
        action_label = "image editing" if cap_key == "image_editing" else "image generation"
        raise ArenaUnsupportedCapabilityError(
            cap_key,
            (
                f"Arena AI {action_label} is not available through the documented public API "
                "(https://api.arena.ai/v1). Only text/chat/code endpoints and GET /v1/models "
                "are currently documented. TINA did not fabricate an endpoint or switch providers."
            ),
            documented_endpoints=DOCUMENTED_ENDPOINTS,
        )

    available_models = cap_info.get("models") or []
    selected_model = (model or "").strip() or (available_models[0] if available_models else "")
    if selected_model and available_models and selected_model not in available_models:
        raise ArenaValidationError(
            f"Model '{selected_model}' is not listed as supporting {cap_key.replace('_', ' ')}."
        )

    result = _dispatch_verified_image_generation(
        client,
        prompt=clean_prompt,
        model=selected_model,
        reference_image_bytes=reference_image_bytes,
        reference_mime_type=reference_mime,
    )

    media_bytes = result.get("media_bytes")
    mime_type = str(result.get("mime_type") or "image/png")
    if not isinstance(media_bytes, (bytes, bytearray)) or not media_bytes:
        raise ArenaUnsupportedCapabilityError(
            cap_key,
            "Arena AI did not return verified binary image data.",
            documented_endpoints=DOCUMENTED_ENDPOINTS,
        )

    media_id = _record_media_result(
        user_id=user_id,
        media_type="image",
        mode=mode,
        prompt=clean_prompt,
        model=selected_model,
        status="completed",
        mime_type=mime_type,
        media_data=bytes(media_bytes),
    )
    return {
        "success": True,
        "media_id": media_id,
        "media_type": "image",
        "mode": mode,
        "prompt": clean_prompt,
        "model": selected_model,
        "provider": "arena",
        "mime_type": mime_type,
        "media_url": f"/api/arena/media/{media_id}",
        "download_url": f"/api/arena/media/{media_id}?download=1",
    }
