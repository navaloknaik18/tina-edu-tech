import os
import secrets
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Centralized application configuration."""

    BASE_DIR = BASE_DIR
    DB_PATH = Path(os.getenv("TINA_DB_PATH", str(BASE_DIR / "tina.db")))
    ENVIRONMENT = os.getenv("TINA_ENV", "development").strip().lower()
    SECRET_KEY = os.getenv("SECRET_KEY", "").strip() or secrets.token_urlsafe(32)
    MAX_CONTENT_LENGTH = 6 * 1024 * 1024  # 6 MB

    # Session & Cookie Security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = ENVIRONMENT == "production" or os.getenv("SESSION_COOKIE_SECURE", "0").lower() in ("1", "true", "yes")
    PERMANENT_SESSION_LIFETIME = timedelta(days=int(os.getenv("SESSION_LIFETIME_DAYS", "7")))

    # Google OAuth 2.0
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    GOOGLE_REDIRECT_URI = os.getenv(
        "GOOGLE_REDIRECT_URI",
        "http://127.0.0.1:5000/auth/google/callback",
    ).strip()

    # AI Configuration
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b").strip()
    GROQ_VERIFY_MODEL = os.getenv("GROQ_VERIFY_MODEL", GROQ_MODEL).strip()
    GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()

    # Optional provider-backed image generation. Video remains unavailable
    # until a real video provider adapter is added and configured.
    TINA_IMAGE_PROVIDER = os.getenv("TINA_IMAGE_PROVIDER", "none").strip().lower()
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
    OPENAI_IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.5-sunburst").strip()
    YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "").strip()

    # Arena AI Gateway Configuration (https://platform.arena.ai/docs/api)
    # Credentials must come strictly from environment variables / local .env.
    ARENA_API_KEY = os.getenv("ARENA_API_KEY", "").strip()
    ARENA_API_BASE_URL = os.getenv("ARENA_API_BASE_URL", "https://api.arena.ai/v1").strip().rstrip("/")
    ARENA_TIMEOUT_SECONDS = int(os.getenv("ARENA_TIMEOUT_SECONDS", "20"))
    ARENA_MAX_RETRIES = int(os.getenv("ARENA_MAX_RETRIES", "2"))
    ARENA_MODELS_CACHE_TTL = int(os.getenv("ARENA_MODELS_CACHE_TTL", "300"))

    AI_TEMPERATURE = float(os.getenv("AI_TEMPERATURE", "0.2"))
    MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "12"))
    MAX_QUESTION_LENGTH = int(os.getenv("MAX_QUESTION_LENGTH", "4000"))

    # Image Configuration
    MAX_IMAGE_SIZE = 5 * 1024 * 1024  # 5 MB
    ALLOWED_IMAGE_FORMATS = {
        "JPEG": "image/jpeg",
        "PNG": "image/png",
        "WEBP": "image/webp",
    }


if Config.ENVIRONMENT == "production" and not os.getenv("SECRET_KEY", "").strip():
    raise RuntimeError("SECRET_KEY must be configured when TINA_ENV=production.")
