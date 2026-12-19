"""Speech-to-text service supporting optional Groq Whisper with safe validation."""

from io import BytesIO
from typing import Any, Dict, Optional

MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_AUDIO_EXTS = {
    "audio/webm": "audio.webm",
    "audio/ogg": "audio.ogg",
    "audio/mpeg": "audio.mp3",
    "audio/mp4": "audio.m4a",
    "audio/wav": "audio.wav",
    "audio/x-wav": "audio.wav",
}


class STTUnavailableError(RuntimeError):
    """Raised when server-side STT is unavailable (client falls back to Web Speech API)."""


def transcribe_audio(
    audio_bytes: bytes,
    mime_type: str,
    *,
    ai_client: Any = None,
    language: Optional[str] = None,
    model: str = "whisper-large-v3-turbo",
) -> Dict[str, Any]:
    """Transcribe uploaded audio via Groq Whisper when configured."""
    if ai_client is None:
        raise STTUnavailableError(
            "Server STT is not configured (set GROQ_API_KEY in .env). Using browser speech recognition."
        )
    if not audio_bytes:
        raise ValueError("Audio clip is empty.")
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise ValueError("Audio clip is too large (max 5 MB).")

    base_mime = str(mime_type or "").split(";")[0].strip().lower()
    filename = ALLOWED_AUDIO_EXTS.get(base_mime)
    if not filename:
        raise ValueError("Unsupported audio format. Use WebM, OGG, MP3, M4A, or WAV.")

    buf = BytesIO(audio_bytes)
    buf.name = filename
    kwargs: Dict[str, Any] = {"file": (filename, buf, base_mime), "model": model}
    if language:
        lang_code = language.strip().lower()[:2]
        if lang_code in ("en", "te", "hi", "ta"):
            kwargs["language"] = lang_code

    result = ai_client.audio.transcriptions.create(**kwargs)
    text = (getattr(result, "text", "") or "").strip()
    return {"text": text, "provider": "groq-whisper", "model": model}
