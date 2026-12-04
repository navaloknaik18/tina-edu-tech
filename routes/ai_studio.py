import base64
from io import BytesIO
from datetime import datetime, timedelta, timezone

import requests
from flask import Blueprint, current_app, g, jsonify, request
from PIL import Image, UnidentifiedImageError

from db.connection import get_db

ai_studio_bp = Blueprint("ai_studio", __name__)
MAX_PROMPT = 1200
DAILY_IMAGE_LIMIT = 3
MAX_IMAGE_BYTES = 12 * 1024 * 1024


class ImageProvider:
    name = "image provider"

    def configured(self):
        raise NotImplementedError

    def generate(self, prompt):
        raise NotImplementedError


class OpenAIImageProvider(ImageProvider):
    name = "OpenAI"

    def __init__(self, api_key, model):
        self.api_key = api_key
        self.model = model

    def configured(self):
        return bool(self.api_key and self.model)

    def generate(self, prompt):
        response = requests.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "prompt": prompt,
                "size": "1024x1024",
                "quality": "low",
                "output_format": "jpeg",
                "n": 1,
            },
            timeout=(5, 90),
        )
        response.raise_for_status()
        payload = response.json()
        image_data = payload.get("data", [{}])[0].get("b64_json")
        if not isinstance(image_data, str):
            raise ValueError("The image provider returned no image data.")
        decoded = base64.b64decode(image_data, validate=True)
        if not decoded or len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError("The image provider returned an unsupported image size.")
        try:
            with Image.open(BytesIO(decoded)) as image:
                if image.format != "JPEG":
                    raise ValueError("The image provider returned an unsupported image format.")
                image.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("The image provider returned invalid image data.") from exc
        return "data:image/jpeg;base64," + image_data


def _provider():
    if current_app.config.get("TINA_IMAGE_PROVIDER", "none") == "openai":
        return OpenAIImageProvider(
            current_app.config.get("OPENAI_API_KEY", ""),
            current_app.config.get("OPENAI_IMAGE_MODEL", ""),
        )
    return None


@ai_studio_bp.get("/api/studio/status")
def status():
    provider = _provider()
    image_available = bool(provider and provider.configured())
    return jsonify({
        "success": True,
        "image": {"available": image_available, "provider": provider.name if image_available else None,
                  "reason": None if image_available else "Image generation is unavailable until a supported image provider and server-side API key are configured."},
        "video": {"available": False, "reason": "No video generation provider is connected to this TINA installation."},
        "daily_image_limit": DAILY_IMAGE_LIMIT if image_available else 0,
    })


@ai_studio_bp.post("/api/studio/image")
def generate_image():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("prompt"), str):
        return jsonify({"success": False, "error": "Enter an image description."}), 400
    prompt = data["prompt"].strip()
    if not prompt or len(prompt) > MAX_PROMPT:
        return jsonify({"success": False, "error": f"Image descriptions must be 1–{MAX_PROMPT} characters."}), 400
    provider = _provider()
    if not provider or not provider.configured():
        return jsonify({"success": False, "error": "Image generation is unavailable because no image provider is configured."}), 503

    uid = int(g.get("user_id") or 1)
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=24)).isoformat()
    conn = get_db()
    # Reserve a slot before the provider request so parallel requests cannot
    # exceed the small per-user daily allowance. Failed requests also use a slot.
    conn.execute("BEGIN IMMEDIATE")
    count = conn.execute(
        "SELECT COUNT(*) FROM image_generation_usage WHERE user_id = ? AND occurred_at >= ?",
        (uid, since),
    ).fetchone()[0]
    if count >= DAILY_IMAGE_LIMIT:
        conn.rollback()
        return jsonify({"success": False, "error": "You have reached the image limit for the last 24 hours. Please try again later."}), 429
    cursor = conn.execute(
        "INSERT INTO image_generation_usage (user_id, occurred_at) VALUES (?, ?)",
        (uid, now.isoformat()),
    )
    conn.commit()
    try:
        image = provider.generate(prompt)
    except requests.Timeout:
        current_app.logger.warning("AI Studio image request timed out")
        return jsonify({"success": False, "error": "Image generation took too long. Please try again later."}), 504
    except requests.RequestException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        current_app.logger.warning("AI Studio provider request failed (status=%s)", status_code)
        return jsonify({"success": False, "error": "The image provider could not complete this request. Please try again later."}), 502
    except (ValueError, TypeError):
        current_app.logger.warning("AI Studio provider returned an unusable image response")
        return jsonify({"success": False, "error": "The image provider returned an unusable result."}), 502
    get_db().execute("UPDATE image_generation_usage SET succeeded = 1 WHERE id = ?", (cursor.lastrowid,))
    get_db().commit()
    return jsonify({"success": True, "image": image, "format": "jpeg", "remaining_today": DAILY_IMAGE_LIMIT - count - 1})
