"""Neural female text-to-speech adapter using free edge-tts with graceful fallback."""

import asyncio
import importlib.util
from typing import Tuple


class TTSUnavailableError(RuntimeError):
    """Raised when server-side neural TTS is unavailable (triggers browser fallback)."""


def edge_tts_installed() -> bool:
    return importlib.util.find_spec("edge_tts") is not None


def _speed_to_edge_rate(speed: float) -> str:
    pct = int(round((max(0.7, min(1.6, float(speed))) - 1.0) * 100))
    return f"{pct:+d}%"


def _volume_to_edge_volume(volume: float) -> str:
    pct = int(round((max(0.0, min(1.0, float(volume))) - 1.0) * 100))
    return f"{pct:+d}%"


async def _synthesize_async(text: str, voice_id: str, rate: str, volume: str) -> bytes:
    import edge_tts  # type: ignore

    communicate = edge_tts.Communicate(text=text, voice=voice_id, rate=rate, volume=volume)
    chunks = bytearray()
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio":
            chunks.extend(chunk["data"])
    return bytes(chunks)


def synthesize_mp3(
    text: str,
    voice_id: str,
    *,
    speed: float = 1.0,
    volume: float = 1.0,
    timeout_seconds: float = 18.0,
) -> Tuple[bytes, str]:
    """Return (mp3_bytes, 'audio/mpeg') or raise TTSUnavailableError for graceful fallback."""
    if not text or not text.strip():
        raise ValueError("Cannot synthesize empty text.")
    if not edge_tts_installed():
        raise TTSUnavailableError(
            "Server neural TTS (edge-tts) is not installed; using natural browser female voice fallback."
        )

    rate = _speed_to_edge_rate(speed)
    vol = _volume_to_edge_volume(volume)

    try:
        audio = asyncio.run(
            asyncio.wait_for(
                _synthesize_async(text, voice_id, rate, vol),
                timeout=timeout_seconds,
            )
        )
    except Exception as exc:
        raise TTSUnavailableError(f"Neural TTS temporarily unavailable: {type(exc).__name__}") from exc

    if not audio:
        raise TTSUnavailableError("Neural TTS returned empty audio.")
    return audio, "audio/mpeg"
