"""Secure backend HTTP client for the official Arena AI API gateway.

Verified base URL: https://api.arena.ai/v1
Verified discovery endpoint: GET /v1/models
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import requests

from services.arena.exceptions import (
    ArenaAuthError,
    ArenaConfigurationError,
    ArenaError,
    ArenaRateLimitError,
    ArenaTimeoutError,
    ArenaUpstreamError,
    redact_secrets,
)

logger = logging.getLogger("tina.services.arena")

DEFAULT_ARENA_BASE_URL = "https://api.arena.ai/v1"
DEFAULT_CONNECT_TIMEOUT = 6
DEFAULT_READ_TIMEOUT = 20
DEFAULT_MAX_RETRIES = 2
DEFAULT_MODELS_CACHE_TTL = 300
RETRYABLE_STATUS_CODES = {502, 503, 504}


def _validate_base_url(raw_url: str) -> str:
    url = (raw_url or DEFAULT_ARENA_BASE_URL).strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ArenaConfigurationError("ARENA_API_BASE_URL must be a valid HTTPS URL.")
    return url


def _safe_int(value: Any, default: int, *, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


class _ArenaCache:
    """Lightweight thread-safe TTL cache scoped to Arena model discovery."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: Dict[str, Tuple[float, Any]] = {}
        self._rate_limit_until: float = 0.0

    def get(self, key: str) -> Optional[Any]:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if not entry:
                return None
            expires_at, payload = entry
            if now >= expires_at:
                self._entries.pop(key, None)
                return None
            return payload

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        with self._lock:
            self._entries[key] = (time.monotonic() + ttl_seconds, value)

    def rate_limit_remaining(self) -> int:
        with self._lock:
            remaining = self._rate_limit_until - time.monotonic()
        return max(0, int(round(remaining))) if remaining > 0 else 0

    def set_rate_limit(self, retry_after_seconds: int) -> None:
        bounded = max(1, min(300, retry_after_seconds))
        with self._lock:
            self._rate_limit_until = time.monotonic() + bounded

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._rate_limit_until = 0.0


_shared_cache = _ArenaCache()


def clear_arena_cache() -> None:
    """Clear cached Arena model discovery responses and rate-limit cooldowns."""
    _shared_cache.clear()


class ArenaClient:
    """Minimal, security-hardened client for Arena AI's OpenAI-compatible gateway."""

    def __init__(
        self,
        *,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        timeout: Optional[Tuple[int, int]] = None,
        max_retries: Optional[int] = None,
        models_cache_ttl: Optional[int] = None,
    ) -> None:
        env_key = os.getenv("ARENA_API_KEY", "").strip()
        self._api_key = (env_key if api_key is None else api_key).strip()

        raw_base = os.getenv("ARENA_API_BASE_URL", DEFAULT_ARENA_BASE_URL) if base_url is None else base_url
        self.base_url = _validate_base_url(raw_base)

        read_timeout = _safe_int(
            os.getenv("ARENA_TIMEOUT_SECONDS", DEFAULT_READ_TIMEOUT),
            DEFAULT_READ_TIMEOUT,
            minimum=3,
            maximum=120,
        )
        self.timeout = timeout or (DEFAULT_CONNECT_TIMEOUT, read_timeout)

        env_retries = _safe_int(
            os.getenv("ARENA_MAX_RETRIES", DEFAULT_MAX_RETRIES),
            DEFAULT_MAX_RETRIES,
            minimum=0,
            maximum=3,
        )
        self.max_retries = env_retries if max_retries is None else max(0, min(3, int(max_retries)))

        env_ttl = _safe_int(
            os.getenv("ARENA_MODELS_CACHE_TTL", DEFAULT_MODELS_CACHE_TTL),
            DEFAULT_MODELS_CACHE_TTL,
            minimum=0,
            maximum=3600,
        )
        self.models_cache_ttl = env_ttl if models_cache_ttl is None else max(0, int(models_cache_ttl))

    @classmethod
    def from_app_config(cls, config: Dict[str, Any]) -> "ArenaClient":
        """Build a client from Flask app config while falling back cleanly to environment vars."""
        raw_key = config.get("ARENA_API_KEY")
        if raw_key is None:
            raw_key = os.getenv("ARENA_API_KEY", "")
        raw_base = config.get("ARENA_API_BASE_URL") or os.getenv("ARENA_API_BASE_URL", DEFAULT_ARENA_BASE_URL)
        raw_timeout = config.get("ARENA_TIMEOUT_SECONDS")
        timeout = None
        if raw_timeout is not None:
            read_t = _safe_int(raw_timeout, DEFAULT_READ_TIMEOUT, minimum=3, maximum=120)
            timeout = (DEFAULT_CONNECT_TIMEOUT, read_t)
        return cls(
            api_key=str(raw_key or "").strip(),
            base_url=str(raw_base or DEFAULT_ARENA_BASE_URL),
            timeout=timeout,
            max_retries=config.get("ARENA_MAX_RETRIES"),
            models_cache_ttl=config.get("ARENA_MODELS_CACHE_TTL"),
        )

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def _auth_headers(self) -> Dict[str, str]:
        if not self._api_key:
            raise ArenaConfigurationError()
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Accept": "application/json",
            "User-Agent": "TINA-AI-EduPlatform/2.0 (ArenaIntegration)",
        }

    def _safe_error_message(self, raw_message: str) -> str:
        return redact_secrets(raw_message, self._api_key)

    def _parse_retry_after(self, response: requests.Response) -> int:
        raw = response.headers.get("Retry-After", "")
        try:
            return max(1, min(300, int(raw)))
        except (TypeError, ValueError):
            return 30

    def _request_json(self, method: str, path: str, *, json_body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Execute an authenticated HTTPS request against Arena with retries and secret-safe errors."""
        cooldown = _shared_cache.rate_limit_remaining()
        if cooldown > 0:
            raise ArenaRateLimitError(
                f"Arena AI rate limit active. Please retry in about {cooldown} seconds.",
                retry_after=cooldown,
            )

        clean_path = path if path.startswith("/") else f"/{path}"
        url = f"{self.base_url}{clean_path}"
        headers = self._auth_headers()
        attempts = self.max_retries + 1

        for attempt in range(attempts):
            try:
                response = requests.request(
                    method=method.upper(),
                    url=url,
                    headers=headers,
                    json=json_body,
                    timeout=self.timeout,
                )
            except requests.Timeout as exc:
                logger.warning("Arena API request timed out (%s %s)", method.upper(), clean_path)
                if attempt + 1 < attempts:
                    time.sleep(0.25 * (2 ** attempt))
                    continue
                raise ArenaTimeoutError() from exc
            except requests.RequestException as exc:
                logger.warning(
                    "Arena API network failure (%s %s): %s",
                    method.upper(),
                    clean_path,
                    self._safe_error_message(type(exc).__name__),
                )
                raise ArenaUpstreamError("Unable to reach Arena AI right now. Please try again later.") from exc

            status = int(response.status_code)
            if status in (401, 403):
                logger.warning("Arena API rejected credentials (status=%s)", status)
                raise ArenaAuthError()

            if status == 429:
                retry_after = self._parse_retry_after(response)
                _shared_cache.set_rate_limit(retry_after)
                logger.warning("Arena API rate limit hit (retry_after=%ss)", retry_after)
                raise ArenaRateLimitError(
                    f"Arena AI rate limit exceeded. Please retry after {retry_after} seconds.",
                    retry_after=retry_after,
                )

            if status in RETRYABLE_STATUS_CODES and attempt + 1 < attempts:
                logger.warning("Arena API transient HTTP %s on attempt %s; retrying", status, attempt + 1)
                time.sleep(0.25 * (2 ** attempt))
                continue

            if status >= 400:
                logger.warning("Arena API returned HTTP %s for %s %s", status, method.upper(), clean_path)
                raise ArenaUpstreamError(f"Arena AI returned HTTP {status}.", status_code=502)

            try:
                payload = response.json()
            except (ValueError, TypeError) as exc:
                logger.warning("Arena API returned invalid JSON for %s %s", method.upper(), clean_path)
                raise ArenaUpstreamError("Arena AI returned an invalid JSON response.") from exc

            if not isinstance(payload, dict):
                raise ArenaUpstreamError("Arena AI returned an unexpected response payload.")

            return payload

        raise ArenaUpstreamError("Arena AI request failed after retries.")

    def list_models(self, *, use_cache: bool = True) -> Dict[str, Any]:
        """Dynamically fetch available models via Arena's verified GET /v1/models endpoint."""
        if not self.is_configured:
            raise ArenaConfigurationError()

        cache_key = f"models:{self.base_url}"
        if use_cache and self.models_cache_ttl > 0:
            cached = _shared_cache.get(cache_key)
            if cached is not None:
                return cached

        payload = self._request_json("GET", "/models")
        if use_cache and self.models_cache_ttl > 0:
            _shared_cache.set(cache_key, payload, self.models_cache_ttl)
        return payload

    def __repr__(self) -> str:
        status = "configured" if self._api_key else "unconfigured"
        return f"<ArenaClient base_url={self.base_url!r} status={status}>"
