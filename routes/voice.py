"""Flask blueprint exposing TINA natural female voice assistant APIs."""

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

from flask import Blueprint, Response, current_app, g, jsonify, request

from services.voice import speech_to_text, text_to_speech, voice_manager

voice_bp = Blueprint("voice", __name__)

_RATE_LOCK = threading.Lock()
_TTS_HITS: Dict[int, Deque[float]] = defaultdict(deque)
_STT_HITS: Dict[int, Deque[float]] = defaultdict(deque)
TTS_LIMIT_PER_MIN = 30
STT_LIMIT_PER_MIN = 20


def _uid() -> int:
    return int(g.get("user_id") or 1)


def _error(message: str, status: int = 400, **extra):
    payload = {"success": False, "error": message, **extra}
    return jsonify(payload), status


def _allow_rate(buckets: Dict[int, Deque[float]], uid: int, limit: int, window: float = 60.0) -> bool:
    now = time.monotonic()
    with _RATE_LOCK:
        dq = buckets[uid]
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit:
            return False
        dq.append(now)
        return True


def reset_voice_rate_limits() -> None:
    """Helper for tests."""
    with _RATE_LOCK:
        _TTS_HITS.clear()
        _STT_HITS.clear()


@voice_bp.get("/api/voice/status")
def voice_status():
    prefs = voice_manager.get_voice_preferences(_uid())
    edge_ready = text_to_speech.edge_tts_installed()
    groq_stt_ready = bool(current_app.extensions.get("tina_ai_client"))
    return jsonify({
        "success": True,
        "default_gender": "female",
        "neural_tts_available": edge_ready,
        "tts_provider": "edge-tts" if edge_ready else "browser-fallback",
        "server_stt_available": groq_stt_ready,
        "stt_provider": "groq-whisper" if groq_stt_ready else "browser-web-speech",
        "preferences": prefs,
        "voices": voice_manager.list_voices(),
    })


@voice_bp.get("/api/voice/voices")
def voice_catalog():
    return jsonify({
        "success": True,
        "default_english": voice_manager.DEFAULT_ENGLISH_VOICE,
        "default_telugu": voice_manager.DEFAULT_TELUGU_VOICE,
        "voices": voice_manager.list_voices(),
    })


@voice_bp.get("/api/voice/preferences")
def get_preferences():
    return jsonify({"success": True, "preferences": voice_manager.get_voice_preferences(_uid())})


@voice_bp.put("/api/voice/preferences")
def update_preferences():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")
    try:
        prefs = voice_manager.save_voice_preferences(_uid(), data)
        return jsonify({"success": True, "preferences": prefs})
    except ValueError as exc:
        return _error(str(exc), 400)


@voice_bp.post("/api/voice/synthesize")
def synthesize():
    uid = _uid()
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return _error("Send a valid JSON request.")

    prefs = voice_manager.get_voice_preferences(uid)
    if not prefs["voice_enabled"]:
        return _error("Voice output is disabled in your settings.", 403, fallback="disabled")

    raw_text = data.get("text", "")
    cleaned = voice_manager.sanitize_for_speech(raw_text)
    if not cleaned:
        return _error("Provide text to speak.")

    if not _allow_rate(_TTS_HITS, uid, TTS_LIMIT_PER_MIN):
        return _error("Too many speech requests. Please wait a moment.", 429)

    requested_voice = data.get("voice_id") or prefs["voice_id"]
    resolved = voice_manager.resolve_voice_id(
        requested_voice,
        text=cleaned,
        preferred_language=str(data.get("language") or prefs["preferred_language"]),
    )
    speed = data.get("speed", prefs["voice_speed"])
    volume = data.get("volume", prefs["voice_volume"])

    try:
        audio_bytes, mime = text_to_speech.synthesize_mp3(
            cleaned,
            resolved["voice_id"],
            speed=float(speed),
            volume=float(volume),
        )
    except text_to_speech.TTSUnavailableError as exc:
        return _error(
            str(exc),
            503,
            fallback="browser",
            recommended_voice=resolved["voice_id"],
            recommended_locale=resolved["locale"],
            sanitized_text=cleaned,
        )
    except ValueError as exc:
        return _error(str(exc), 400)

    response = Response(audio_bytes, mimetype=mime)
    response.headers["Cache-Control"] = "private, max-age=300"
    response.headers["X-Tina-Voice-Id"] = resolved["voice_id"]
    response.headers["X-Tina-Voice-Locale"] = resolved["locale"]
    return response


@voice_bp.post("/api/voice/transcribe")
def transcribe():
    uid = _uid()
    if not _allow_rate(_STT_HITS, uid, STT_LIMIT_PER_MIN):
        return _error("Too many transcription requests. Please wait a moment.", 429)

    uploaded = request.files.get("audio")
    if not uploaded:
        return _error("Please attach an audio clip.")

    audio_bytes = uploaded.read(speech_to_text.MAX_AUDIO_BYTES + 1)
    language = request.form.get("language", "").strip() or None
    try:
        result = speech_to_text.transcribe_audio(
            audio_bytes,
            uploaded.mimetype or "",
            ai_client=current_app.extensions.get("tina_ai_client"),
            language=language,
        )
        return jsonify({"success": True, **result})
    except speech_to_text.STTUnavailableError as exc:
        return _error(str(exc), 503, fallback="browser")
    except ValueError as exc:
        return _error(str(exc), 400)
    except Exception:
        current_app.logger.exception("Voice transcription failed")
        return _error("Could not transcribe audio right now.", 502, fallback="browser")
