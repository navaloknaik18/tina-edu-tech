"""Shared HTTP client with caching, timeouts, rate-limit handling, and safe normalization."""

from collections import OrderedDict
import hashlib
import json
import logging
import threading
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

import requests

from config.api_config import APIConfig

logger = logging.getLogger("tina.services.http")


class ExternalAPIError(Exception):
    """Raised when an external API request fails safely."""

    def __init__(self, message: str, status_code: int = 502, provider: str = "external"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.provider = provider


class TTLCache:
    """Thread-safe bounded in-memory TTL cache to avoid repeated external calls."""

    def __init__(self, max_items: int = 256):
        self._max_items = max(16, max_items)
        self._store: OrderedDict[str, Tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[Any]:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            expires_at, value = entry
            if now >= expires_at:
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return value

    def set(self, key: str, value: Any, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        expires_at = time.monotonic() + ttl_seconds
        with self._lock:
            if key in self._store:
                self._store.move_to_end(key)
            self._store[key] = (expires_at, value)
            while len(self._store) > self._max_items:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


_cache = TTLCache(APIConfig.CACHE_MAX_ITEMS)
_rate_limit_until: Dict[str, float] = {}
_rate_lock = threading.Lock()


def clear_api_cache() -> None:
    """Clear shared API response cache and rate-limit cooldowns (useful in tests)."""
    _cache.clear()
    with _rate_lock:
        _rate_limit_until.clear()


def _make_cache_key(url: str, params: Optional[Dict[str, Any]]) -> str:
    raw = json.dumps({"url": url, "params": params or {}}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _validate_https_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ExternalAPIError("Only HTTPS external API endpoints are permitted.", 400)


def safe_str(value: Any, max_len: int = 400) -> str:
    if value is None:
        return ""
    return " ".join(str(value).split())[:max_len]


def fetch_json(
    url: str,
    *,
    provider: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: Optional[Tuple[int, int]] = None,
    cache_ttl: int = 300,
    expect_type: Any = (dict, list),
) -> Any:
    """Perform a validated HTTPS GET request and return parsed JSON."""
    _validate_https_url(url)

    cache_key = _make_cache_key(url, params)
    if cache_ttl > 0:
        cached = _cache.get(cache_key)
        if cached is not None:
            return cached

    with _rate_lock:
        blocked_until = _rate_limit_until.get(provider, 0.0)
        if time.monotonic() < blocked_until:
            raise ExternalAPIError(
                f"{provider} rate limit reached. Please retry shortly.",
                status_code=429,
                provider=provider,
            )

    req_headers = {"User-Agent": APIConfig.USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)

    try:
        response = requests.get(
            url,
            params=params,
            headers=req_headers,
            timeout=timeout or APIConfig.DEFAULT_TIMEOUT,
        )
    except requests.Timeout as exc:
        logger.warning("%s request timed out", provider)
        raise ExternalAPIError(f"{provider} timed out.", status_code=504, provider=provider) from exc
    except requests.RequestException as exc:
        logger.warning("%s network error: %s", provider, type(exc).__name__)
        raise ExternalAPIError(f"{provider} is currently unreachable.", status_code=502, provider=provider) from exc

    if response.status_code == 429:
        retry_after = 60
        try:
            retry_after = min(300, max(10, int(response.headers.get("Retry-After", "60"))))
        except (TypeError, ValueError):
            retry_after = 60
        with _rate_lock:
            _rate_limit_until[provider] = time.monotonic() + retry_after
        raise ExternalAPIError(
            f"{provider} rate limit exceeded. Try again later.",
            status_code=429,
            provider=provider,
        )

    if response.status_code >= 400:
        logger.warning("%s returned HTTP %s", provider, response.status_code)
        raise ExternalAPIError(
            f"{provider} returned status {response.status_code}.",
            status_code=502,
            provider=provider,
        )

    try:
        payload = response.json()
    except (ValueError, TypeError) as exc:
        logger.warning("%s returned invalid JSON", provider)
        raise ExternalAPIError(
            f"{provider} returned an invalid JSON response.",
            status_code=502,
            provider=provider,
        ) from exc

    if expect_type and not isinstance(payload, expect_type):
        raise ExternalAPIError(
            f"{provider} returned an unexpected payload format.",
            status_code=502,
            provider=provider,
        )

    if cache_ttl > 0:
        _cache.set(cache_key, payload, cache_ttl)

    return payload


def fetch_text(
    url: str,
    *,
    provider: str,
    params: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: Optional[Tuple[int, int]] = None,
    cache_ttl: int = 300,
) -> str:
    """Perform a validated HTTPS GET request and return plain text or XML."""
    _validate_https_url(url)

    cache_key = _make_cache_key(url, params)
    if cache_ttl > 0:
        cached = _cache.get(cache_key)
        if cached is not None:
            return cached

    with _rate_lock:
        blocked_until = _rate_limit_until.get(provider, 0.0)
        if time.monotonic() < blocked_until:
            raise ExternalAPIError(
                f"{provider} rate limit reached. Please retry shortly.",
                status_code=429,
                provider=provider,
            )

    req_headers = {"User-Agent": APIConfig.USER_AGENT}
    if headers:
        req_headers.update(headers)

    try:
        response = requests.get(
            url,
            params=params,
            headers=req_headers,
            timeout=timeout or APIConfig.DEFAULT_TIMEOUT,
        )
    except requests.Timeout as exc:
        logger.warning("%s request timed out", provider)
        raise ExternalAPIError(f"{provider} timed out.", status_code=504, provider=provider) from exc
    except requests.RequestException as exc:
        logger.warning("%s network error: %s", provider, type(exc).__name__)
        raise ExternalAPIError(f"{provider} is currently unreachable.", status_code=502, provider=provider) from exc

    if response.status_code == 429:
        with _rate_lock:
            _rate_limit_until[provider] = time.monotonic() + 60
        raise ExternalAPIError(f"{provider} rate limit exceeded.", status_code=429, provider=provider)

    if response.status_code >= 400:
        raise ExternalAPIError(f"{provider} returned status {response.status_code}.", status_code=502, provider=provider)

    text = response.text or ""
    if cache_ttl > 0 and text:
        _cache.set(cache_key, text, cache_ttl)
    return text


def run_providers(fetchers, aggregate_name: str):
    """Run multiple provider callables, aggregating results and preserving failure status if all fail."""
    items = []
    providers = []
    warnings = []
    last_error = None

    for name, fn in fetchers:
        try:
            batch = fn()
            if batch:
                providers.append(name)
                items.extend(batch)
        except ExternalAPIError as exc:
            last_error = exc
            warnings.append(exc.message)

    if not items and last_error is not None and not providers:
        raise ExternalAPIError(
            last_error.message,
            status_code=last_error.status_code,
            provider=aggregate_name,
        )

    return items, providers, warnings
