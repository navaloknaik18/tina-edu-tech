"""Chatbox AI image generation service with free-first providers, validation, rate limits, and DB storage."""

import base64
from datetime import datetime, timedelta, timezone
from io import BytesIO
import logging
import os
import random
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

from PIL import Image, UnidentifiedImageError
import requests

from config.api_config import APIConfig
from db.connection import get_db
from services.http_client import ExternalAPIError, safe_str

logger = logging.getLogger("tina.services.image")

MAX_PROMPT_LENGTH = 1000
MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_MIME_BY_FORMAT = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def _validate_image_bytes(raw_bytes: bytes, provider_name: str) -> str:
    """Verify image payload is a valid JPEG, PNG, or WebP within size bounds and return its MIME type."""
    if not raw_bytes or len(raw_bytes) > MAX_IMAGE_BYTES:
        raise ExternalAPIError(
            f"{provider_name} returned an empty or oversized image.",
            status_code=502,
            provider=provider_name,
        )
    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            fmt = img.format
            if fmt not in ALLOWED_MIME_BY_FORMAT:
                raise ExternalAPIError(
                    f"{provider_name} returned an unsupported image format.",
                    status_code=502,
                    provider=provider_name,
                )
            img.verify()
        with Image.open(BytesIO(raw_bytes)) as img_check:
            img_check.load()
        return ALLOWED_MIME_BY_FORMAT[fmt]
    except ExternalAPIError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ExternalAPIError(
            f"{provider_name} returned invalid image data.",
            status_code=502,
            provider=provider_name,
        ) from exc


def _generate_pollinations(prompt: str, seed: Optional[int] = None) -> Tuple[bytes, str, str]:
    chosen_seed = seed if isinstance(seed, int) and seed >= 0 else random.randint(1, 999999)
    url = f"{APIConfig.POLLINATIONS_IMAGE_URL}/{quote(prompt, safe='')}"
    params = {"width": 768, "height": 768, "nologo": "true", "seed": chosen_seed}
    headers = {"User-Agent": APIConfig.USER_AGENT}
    api_key = os.getenv("POLLINATIONS_API_KEY", "").strip() or APIConfig.POLLINATIONS_API_KEY
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        response = requests.get(url, params=params, headers=headers, timeout=APIConfig.CHAT_IMAGE_TIMEOUT)
    except requests.Timeout as exc:
        raise ExternalAPIError("Image generation timed out. Please try again.", 504, "Pollinations") from exc
    except requests.RequestException as exc:
        raise ExternalAPIError("The image generation service is currently unreachable.", 502, "Pollinations") from exc

    if response.status_code == 429:
        raise ExternalAPIError("The image service rate limit was reached. Please wait a moment and try again.", 429, "Pollinations")
    if response.status_code >= 400:
        raise ExternalAPIError(f"Image generation failed (status {response.status_code}).", 502, "Pollinations")

    mime_type = _validate_image_bytes(response.content, "Pollinations")
    return response.content, mime_type, "Pollinations.ai"


def _generate_huggingface(prompt: str) -> Tuple[bytes, str, str]:
    token = (os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY") or "").strip() or APIConfig.HF_TOKEN
    if not token:
        raise ExternalAPIError("HF_TOKEN is not configured for Hugging Face image generation.", 503, "Hugging Face")

    model = os.getenv("HUGGINGFACE_IMAGE_MODEL", "").strip() or APIConfig.HUGGINGFACE_IMAGE_MODEL
    url = f"https://router.huggingface.co/hf-inference/models/{model}"
    try:
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}", "Accept": "image/png"},
            json={"inputs": prompt},
            timeout=APIConfig.CHAT_IMAGE_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise ExternalAPIError("Hugging Face image generation timed out.", 504, "Hugging Face") from exc
    except requests.RequestException as exc:
        raise ExternalAPIError("Hugging Face image service is unreachable.", 502, "Hugging Face") from exc

    if response.status_code == 429:
        raise ExternalAPIError("Hugging Face rate limit reached. Try again shortly.", 429, "Hugging Face")
    if response.status_code >= 400:
        raise ExternalAPIError(f"Hugging Face returned status {response.status_code}.", 502, "Hugging Face")

    mime_type = _validate_image_bytes(response.content, "Hugging Face")
    return response.content, mime_type, f"Hugging Face ({model})"


def _generate_cloudflare(prompt: str) -> Tuple[bytes, str, str]:
    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip() or APIConfig.CLOUDFLARE_ACCOUNT_ID
    token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip() or APIConfig.CLOUDFLARE_API_TOKEN
    if not (account_id and token):
        raise ExternalAPIError("Cloudflare Workers AI credentials are not configured.", 503, "Cloudflare")

    model = os.getenv("CLOUDFLARE_IMAGE_MODEL", "").strip() or APIConfig.CLOUDFLARE_IMAGE_MODEL
    url = f"https://api.cloudflare.com/client/v4/accounts/{quote(account_id, safe='')}/ai/run/{model}"
    try:
        response = requests.post(
            url,
            headers={"Authorization": f"Bearer {token}"},
            json={"prompt": prompt},
            timeout=APIConfig.CHAT_IMAGE_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise ExternalAPIError("Cloudflare image generation timed out.", 504, "Cloudflare") from exc
    except requests.RequestException as exc:
        raise ExternalAPIError("Cloudflare image service is unreachable.", 502, "Cloudflare") from exc

    if response.status_code == 429:
        raise ExternalAPIError("Cloudflare free tier limit reached. Try again later.", 429, "Cloudflare")
    if response.status_code >= 400:
        raise ExternalAPIError(f"Cloudflare returned status {response.status_code}.", 502, "Cloudflare")

    raw_bytes = response.content
    if response.headers.get("content-type", "").startswith("application/json"):
        try:
            b64 = response.json().get("result", {}).get("image")
            if isinstance(b64, str):
                raw_bytes = base64.b64decode(b64, validate=True)
        except (ValueError, TypeError) as exc:
            raise ExternalAPIError("Cloudflare returned an unreadable image payload.", 502, "Cloudflare") from exc

    mime_type = _validate_image_bytes(raw_bytes, "Cloudflare")
    return raw_bytes, mime_type, "Cloudflare Workers AI"


def _generate_openai(prompt: str) -> Tuple[bytes, str, str]:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    model = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.5-sunburst").strip()
    if not api_key:
        raise ExternalAPIError("OPENAI_API_KEY is not configured.", 503, "OpenAI")

    try:
        response = requests.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": model, "prompt": prompt, "size": "1024x1024", "quality": "low", "output_format": "jpeg", "n": 1},
            timeout=(5, 90),
        )
    except requests.Timeout as exc:
        raise ExternalAPIError("OpenAI image generation timed out.", 504, "OpenAI") from exc
    except requests.RequestException as exc:
        raise ExternalAPIError("OpenAI image service is unreachable.", 502, "OpenAI") from exc

    if response.status_code == 429:
        raise ExternalAPIError("OpenAI image rate limit reached.", 429, "OpenAI")
    if response.status_code >= 400:
        raise ExternalAPIError(f"OpenAI returned status {response.status_code}.", 502, "OpenAI")

    try:
        b64 = response.json().get("data", [{}])[0].get("b64_json")
        raw_bytes = base64.b64decode(b64, validate=True) if isinstance(b64, str) else b""
    except (ValueError, TypeError) as exc:
        raise ExternalAPIError("OpenAI returned invalid image data.", 502, "OpenAI") from exc

    mime_type = _validate_image_bytes(raw_bytes, "OpenAI")
    return raw_bytes, mime_type, "OpenAI"


def _selected_provider() -> str:
    return (os.getenv("TINA_CHAT_IMAGE_PROVIDER") or APIConfig.TINA_CHAT_IMAGE_PROVIDER or "pollinations").strip().lower()


def refine_image_prompt(
    previous_prompt: str,
    refinement: str,
    ai_client: Any = None,
    model: Optional[str] = None,
) -> str:
    """Combine a previous image prompt with student refinement instructions safely."""
    prev = safe_str(previous_prompt, 600)
    delta = safe_str(refinement, 400)
    if not prev:
        return delta
    if not delta:
        return prev

    if ai_client is not None and model:
        try:
            completion = ai_client.chat.completions.create(
                model=model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Rewrite the previous educational image prompt to incorporate the student's refinement. "
                            "Return ONLY the concise updated image-generation prompt (under 350 characters), no quotes."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"Previous prompt: {prev}\nRefinement: {delta}",
                    },
                ],
                max_completion_tokens=120,
                temperature=0.2,
            )
            refined = safe_str(completion.choices[0].message.content or "", MAX_PROMPT_LENGTH)
            if refined:
                return refined
        except Exception as exc:
            logger.debug("Groq prompt refinement fallback: %s", type(exc).__name__)

    combined = f"{prev}. Update with: {delta}"
    return combined[:MAX_PROMPT_LENGTH]


def generate_chat_image(
    prompt: str,
    *,
    user_id: int,
    seed: Optional[int] = None,
    daily_limit: Optional[int] = None,
) -> Dict[str, Any]:
    """Validate, rate-limit, generate, verify, and store a chatbox image for the active user."""
    clean_prompt = safe_str(prompt, MAX_PROMPT_LENGTH + 1)
    if not clean_prompt:
        raise ExternalAPIError("Enter an image prompt so TINA knows what to illustrate.", 400, "Image Service")
    if len(clean_prompt) > MAX_PROMPT_LENGTH:
        raise ExternalAPIError(f"Image prompts must be {MAX_PROMPT_LENGTH} characters or fewer.", 400, "Image Service")

    provider_key = _selected_provider()
    if provider_key == "none":
        raise ExternalAPIError("Chatbox image generation is disabled by configuration.", 503, "Image Service")

    limit = daily_limit if daily_limit is not None else APIConfig.CHAT_IMAGE_DAILY_LIMIT
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=24)).isoformat()

    conn = get_db()
    conn.execute("BEGIN IMMEDIATE")
    used_count = conn.execute(
        "SELECT COUNT(*) FROM image_generation_usage WHERE user_id = ? AND occurred_at >= ?",
        (user_id, since),
    ).fetchone()[0]
    if used_count >= limit:
        conn.rollback()
        raise ExternalAPIError(
            "You have reached your 24-hour image generation limit. Please try again later.",
            429,
            "Image Service",
        )
    usage_cursor = conn.execute(
        "INSERT INTO image_generation_usage (user_id, occurred_at, succeeded) VALUES (?, ?, 0)",
        (user_id, now.isoformat()),
    )
    conn.commit()

    if provider_key == "pollinations":
        raw_bytes, mime_type, provider_label = _generate_pollinations(clean_prompt, seed=seed)
    elif provider_key == "huggingface":
        raw_bytes, mime_type, provider_label = _generate_huggingface(clean_prompt)
    elif provider_key == "cloudflare":
        raw_bytes, mime_type, provider_label = _generate_cloudflare(clean_prompt)
    elif provider_key == "openai":
        raw_bytes, mime_type, provider_label = _generate_openai(clean_prompt)
    else:
        raise ExternalAPIError(f"Unsupported chat image provider '{provider_key}'.", 503, "Image Service")

    img_cursor = conn.execute(
        """
        INSERT INTO chat_generated_images (user_id, prompt, mime_type, image_data, provider, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, clean_prompt, mime_type, raw_bytes, provider_label, now.isoformat()),
    )
    conn.execute("UPDATE image_generation_usage SET succeeded = 1 WHERE id = ?", (usage_cursor.lastrowid,))
    conn.commit()

    image_id = img_cursor.lastrowid
    return {
        "success": True,
        "image_id": image_id,
        "image_url": f"/api/chat/images/{image_id}",
        "prompt": clean_prompt,
        "mime_type": mime_type,
        "provider": provider_label,
        "remaining_today": max(0, limit - used_count - 1),
    }
