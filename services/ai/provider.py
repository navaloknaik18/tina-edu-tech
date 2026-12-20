"""Configurable AI provider abstraction supporting standard & streaming completions.

Reuses the existing Groq client and Config without hardcoding any API keys.
Additional providers (e.g., OpenAI-compatible or local Ollama) can be registered here
without rewriting chatbot routes.
"""

import os
from typing import Any, Dict, Generator, List, Optional, Tuple


class AIProviderError(RuntimeError):
    """Raised when an AI provider fails or returns an invalid/empty response."""


def _fallback_models(primary: str) -> List[str]:
    raw = os.getenv("TINA_AI_FALLBACK_MODELS", "").strip()
    extras = [m.strip() for m in raw.split(",") if m.strip() and m.strip() != primary]
    return [primary, *extras] if primary else extras


def get_provider_info(ai_client: Any, config: Dict[str, Any]) -> Dict[str, Any]:
    provider_name = os.getenv("TINA_AI_PROVIDER", "groq").strip().lower() or "groq"
    primary_model = str(config.get("GROQ_MODEL", "openai/gpt-oss-20b"))
    return {
        "provider": provider_name,
        "configured": ai_client is not None,
        "primary_model": primary_model if ai_client is not None else None,
        "verify_model": str(config.get("GROQ_VERIFY_MODEL", primary_model)),
        "vision_model": str(config.get("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")),
        "fallback_models": _fallback_models(primary_model),
        "streaming_supported": True,
        "free_tier_note": "Groq provides a rate-limited free tier; configure GROQ_API_KEY in .env for live answers.",
    }


def complete_chat(
    ai_client: Any,
    messages: List[Dict[str, Any]],
    *,
    model: str,
    temperature: float = 0.25,
    max_tokens: int = 3000,
) -> Tuple[str, str]:
    """Generate a non-streaming reply, trying configured fallback models cleanly."""
    if ai_client is None:
        raise AIProviderError("AI provider is not configured. Add GROQ_API_KEY in .env.")

    last_exc: Optional[Exception] = None
    for candidate in _fallback_models(model):
        try:
            completion = ai_client.chat.completions.create(
                model=candidate,
                messages=messages,
                max_completion_tokens=max_tokens,
                temperature=temperature,
            )
            choices = getattr(completion, "choices", None) or []
            if not choices or not getattr(choices[0], "message", None):
                raise AIProviderError("The AI provider returned an invalid response structure.")
            text = (getattr(choices[0].message, "content", None) or "").strip()
            if not text:
                raise AIProviderError("The AI provider returned an empty answer.")
            return text, candidate
        except AIProviderError as exc:
            last_exc = exc
        except Exception as exc:
            last_exc = AIProviderError(f"AI provider error ({type(exc).__name__}).")
    raise last_exc or AIProviderError("AI provider failed to generate a response.")


def stream_chat(
    ai_client: Any,
    messages: List[Dict[str, Any]],
    *,
    model: str,
    temperature: float = 0.25,
    max_tokens: int = 3000,
) -> Generator[str, None, None]:
    """Yield progressive text tokens from the configured provider with safe fallbacks."""
    if ai_client is None:
        raise AIProviderError("AI provider is not configured. Add GROQ_API_KEY in .env.")

    last_exc: Optional[Exception] = None
    for candidate in _fallback_models(model):
        emitted = False
        try:
            stream = ai_client.chat.completions.create(
                model=candidate,
                messages=messages,
                max_completion_tokens=max_tokens,
                temperature=temperature,
                stream=True,
            )
            for chunk in stream:
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta = getattr(choices[0], "delta", None)
                token = getattr(delta, "content", None) if delta is not None else None
                if token:
                    emitted = True
                    yield str(token)
            if emitted:
                return
            last_exc = AIProviderError("The AI stream ended without returning any content.")
        except AIProviderError as exc:
            last_exc = exc
            if emitted:
                raise
        except Exception as exc:
            last_exc = AIProviderError(f"AI provider stream error ({type(exc).__name__}).")
            if emitted:
                raise last_exc from exc
    raise last_exc or AIProviderError("The AI stream ended without returning any content.")
