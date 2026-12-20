"""Voice catalog, female defaults, script-aware routing, text cleanup, and user preferences."""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from db.connection import get_db

DEFAULT_ENGLISH_VOICE = "en-IN-NeerjaExpressiveNeural"
DEFAULT_TELUGU_VOICE = "te-IN-ShrutiNeural"
DEFAULT_HINDI_VOICE = "hi-IN-SwaraNeural"
DEFAULT_TAMIL_VOICE = "ta-IN-PallaviNeural"

VOICE_CATALOG: List[Dict[str, str]] = [
    {
        "id": "auto",
        "name": "Auto (Female · matches text language)",
        "gender": "female",
        "language": "multilingual",
        "locale": "auto",
        "style": "Natural conversational",
    },
    {
        "id": DEFAULT_ENGLISH_VOICE,
        "name": "Neerja (Indian English · Female)",
        "gender": "female",
        "language": "English",
        "locale": "en-IN",
        "style": "Expressive & warm (default)",
    },
    {
        "id": "en-US-AvaMultilingualNeural",
        "name": "Ava (US Multilingual · Female)",
        "gender": "female",
        "language": "English",
        "locale": "en-US",
        "style": "Conversational & crisp",
    },
    {
        "id": "en-GB-SoniaNeural",
        "name": "Sonia (British English · Female)",
        "gender": "female",
        "language": "English",
        "locale": "en-GB",
        "style": "Calm & articulate",
    },
    {
        "id": "en-US-JennyNeural",
        "name": "Jenny (US English · Female)",
        "gender": "female",
        "language": "English",
        "locale": "en-US",
        "style": "Friendly & clear",
    },
    {
        "id": DEFAULT_TELUGU_VOICE,
        "name": "Shruti (Telugu · Female)",
        "gender": "female",
        "language": "Telugu",
        "locale": "te-IN",
        "style": "Natural Telugu (default)",
    },
    {
        "id": DEFAULT_HINDI_VOICE,
        "name": "Swara (Hindi · Female)",
        "gender": "female",
        "language": "Hindi",
        "locale": "hi-IN",
        "style": "Natural Hindi",
    },
    {
        "id": DEFAULT_TAMIL_VOICE,
        "name": "Pallavi (Tamil · Female)",
        "gender": "female",
        "language": "Tamil",
        "locale": "ta-IN",
        "style": "Natural Tamil",
    },
]

VALID_VOICE_IDS = {v["id"] for v in VOICE_CATALOG}

_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_URL_RE = re.compile(r"https?://\S+")
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\([^\)]+\)")
_CITATION_NUM_RE = re.compile(r"\[\s*\d+(?:\s*,\s*\d+)*\s*\]")
_DISPLAY_MATH_RE = re.compile(r"\$\$([\s\S]*?)\$\$")
_INLINE_MATH_RE = re.compile(r"(?<!\\)\$(?!\s|\d+(?:\.\d+)?\s)([^$\n]{1,120})(?<!\s)\$")
_LATEX_CMD_RE = re.compile(r"\\(?:frac|sqrt|times|cdot|div|pm|leq|geq|neq|approx|sum|int|alpha|beta|gamma|delta|theta|pi|sigma|lambda|omega|text|mathrm|mathbf)\b")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)+\s*\|?\s*$", re.M)
_HR_RE = re.compile(r"^\s*([-*_])\1{2,}\s*$", re.M)
_SYMBOL_NOISE_RE = re.compile(r"[*_~#>\\{}^]+")
_PIPE_RE = re.compile(r"\s*\|\s*")
_WHITESPACE_RE = re.compile(r"\s+")

_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_TAMIL_RE = re.compile(r"[\u0B80-\u0BFF]")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def list_voices() -> List[Dict[str, str]]:
    return [dict(v) for v in VOICE_CATALOG]


def _clean_math_fragment(match: re.Match) -> str:
    inner = match.group(1)
    inner = re.sub(r"\\frac\{([^}]+)\}\{([^}]+)\}", r" \1 over \2 ", inner)
    inner = _LATEX_CMD_RE.sub(" ", inner)
    inner = re.sub(r"[{}^_]", " ", inner)
    return f" {inner} "


def sanitize_for_speech(text: str, max_chars: int = 1800) -> str:
    """Strip markdown, code, math delimiters, tables, citations, and URLs for natural speech."""
    if not isinstance(text, str):
        return ""
    cleaned = _CODE_BLOCK_RE.sub(" (code example omitted for speech) ", text)
    cleaned = _TABLE_SEP_RE.sub(" ", cleaned)
    cleaned = _HR_RE.sub(" ", cleaned)
    cleaned = _DISPLAY_MATH_RE.sub(_clean_math_fragment, cleaned)
    cleaned = _INLINE_MATH_RE.sub(_clean_math_fragment, cleaned)
    cleaned = _MARKDOWN_LINK_RE.sub(r"\1", cleaned)
    cleaned = _CITATION_NUM_RE.sub(" ", cleaned)
    cleaned = _INLINE_CODE_RE.sub(r"\1", cleaned)
    cleaned = _URL_RE.sub(" ", cleaned)
    cleaned = _PIPE_RE.sub(", ", cleaned)
    cleaned = _SYMBOL_NOISE_RE.sub(" ", cleaned)
    cleaned = re.sub(r"(?:,\s*){2,}", ", ", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip(" ,")
    return cleaned[:max_chars]


def detect_script_language(text: str) -> Optional[str]:
    if not text:
        return None
    if _TELUGU_RE.search(text):
        return "Telugu"
    if _DEVANAGARI_RE.search(text):
        return "Hindi"
    if _TAMIL_RE.search(text):
        return "Tamil"
    return None


def resolve_voice_id(requested_voice_id: str, text: str = "", preferred_language: str = "English") -> Dict[str, str]:
    """Always resolve to a natural female neural voice matching the text or preference."""
    req = str(requested_voice_id or "auto").strip()
    if req in VALID_VOICE_IDS and req != "auto":
        entry = next(v for v in VOICE_CATALOG if v["id"] == req)
        return {"voice_id": entry["id"], "locale": entry["locale"], "language": entry["language"]}

    detected = detect_script_language(text)
    lang = (detected or preferred_language or "English").strip().lower()

    if "telugu" in lang or lang == "te" or lang == "te-in":
        return {"voice_id": DEFAULT_TELUGU_VOICE, "locale": "te-IN", "language": "Telugu"}
    if "hindi" in lang or lang == "hi" or lang == "hi-in":
        return {"voice_id": DEFAULT_HINDI_VOICE, "locale": "hi-IN", "language": "Hindi"}
    if "tamil" in lang or lang == "ta" or lang == "ta-in":
        return {"voice_id": DEFAULT_TAMIL_VOICE, "locale": "ta-IN", "language": "Tamil"}

    return {"voice_id": DEFAULT_ENGLISH_VOICE, "locale": "en-IN", "language": "English"}


def _clamp_float(value: Any, low: float, high: float, default: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, round(num, 2)))


def get_voice_preferences(user_id: int) -> Dict[str, Any]:
    row = get_db().execute(
        """
        SELECT preferred_language, voice_enabled, voice_id, voice_speed,
               voice_volume, auto_speak, wake_word_enabled
        FROM user_settings
        WHERE user_id = ?
        """,
        (int(user_id),),
    ).fetchone()
    if not row:
        return {
            "voice_enabled": True,
            "voice_id": "auto",
            "voice_speed": 1.0,
            "voice_volume": 1.0,
            "auto_speak": False,
            "wake_word_enabled": False,
            "preferred_language": "English",
            "default_female_voices": {
                "English": DEFAULT_ENGLISH_VOICE,
                "Telugu": DEFAULT_TELUGU_VOICE,
                "Hindi": DEFAULT_HINDI_VOICE,
                "Tamil": DEFAULT_TAMIL_VOICE,
            },
        }
    return {
        "voice_enabled": bool(row["voice_enabled"]),
        "voice_id": row["voice_id"] if row["voice_id"] in VALID_VOICE_IDS else "auto",
        "voice_speed": _clamp_float(row["voice_speed"], 0.7, 1.6, 1.0),
        "voice_volume": _clamp_float(row["voice_volume"], 0.0, 1.0, 1.0),
        "auto_speak": bool(row["auto_speak"]),
        "wake_word_enabled": bool(row["wake_word_enabled"]),
        "preferred_language": row["preferred_language"] or "English",
        "default_female_voices": {
            "English": DEFAULT_ENGLISH_VOICE,
            "Telugu": DEFAULT_TELUGU_VOICE,
            "Hindi": DEFAULT_HINDI_VOICE,
            "Tamil": DEFAULT_TAMIL_VOICE,
        },
    }


def save_voice_preferences(user_id: int, updates: Dict[str, Any]) -> Dict[str, Any]:
    uid = int(user_id)
    current = get_voice_preferences(uid)
    voice_enabled = int(bool(updates["voice_enabled"])) if "voice_enabled" in updates else int(current["voice_enabled"])
    raw_voice_id = str(updates.get("voice_id", current["voice_id"])).strip()
    if raw_voice_id not in VALID_VOICE_IDS:
        raise ValueError("Selected voice is not in the supported catalog.")
    voice_speed = _clamp_float(updates.get("voice_speed", current["voice_speed"]), 0.7, 1.6, current["voice_speed"])
    voice_volume = _clamp_float(updates.get("voice_volume", current["voice_volume"]), 0.0, 1.0, current["voice_volume"])
    auto_speak = int(bool(updates["auto_speak"])) if "auto_speak" in updates else int(current["auto_speak"])
    wake_word = int(bool(updates["wake_word_enabled"])) if "wake_word_enabled" in updates else int(current["wake_word_enabled"])

    conn = get_db()
    conn.execute(
        """
        INSERT INTO user_settings (
            user_id, voice_enabled, voice_id, voice_speed, voice_volume,
            auto_speak, wake_word_enabled, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_id) DO UPDATE SET
            voice_enabled = excluded.voice_enabled,
            voice_id = excluded.voice_id,
            voice_speed = excluded.voice_speed,
            voice_volume = excluded.voice_volume,
            auto_speak = excluded.auto_speak,
            wake_word_enabled = excluded.wake_word_enabled,
            updated_at = excluded.updated_at
        """,
        (uid, voice_enabled, raw_voice_id, voice_speed, voice_volume, auto_speak, wake_word, _utc_now()),
    )
    conn.commit()
    return get_voice_preferences(uid)
