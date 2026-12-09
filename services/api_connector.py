"""Resilient HTTP connector with TTL caching, rate limiting, retries, and SSRF allowlisting."""

import logging
import threading
import time
from urllib.parse import urlparse

import requests

logger = logging.getLogger(__name__)

ALLOWED_HOSTS = {
    "en.wikipedia.org",
    "openlibrary.org",
    "export.arxiv.org",
    "pubchem.ncbi.nlm.nih.gov",
    "api.open-meteo.com",
    "geocoding-api.open-meteo.com",
    "api.dictionaryapi.dev",
    "api.github.com",
    "api.spaceflightnewsapi.net",
}


class RateLimitExceeded(Exception):
    """Raised when an internal per-API rate limit is exceeded."""


class SafeAPIConnector:
    """Central HTTP client for registered public APIs with caching, retries, and rate limits."""

    def __init__(self, default_timeout=6.0, cache_ttl=300, max_retries=2):
        self.default_timeout = default_timeout
        self.cache_ttl = cache_ttl
        self.max_retries = max_retries
        self._cache = {}
        self._rate_windows = {}
        self._lock = threading.Lock()
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": "TINA-EduTech/1.0 (Educational Assistant; https://github.com/navaloknaik18/tina-edu-tech)"
        })

    def _validate_url(self, url):
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS:
            raise ValueError(f"Blocked disallowed or non-HTTPS host: {parsed.hostname}")

    def _check_rate_limit(self, api_id, max_per_minute=30):
        now = time.monotonic()
        with self._lock:
            timestamps = [t for t in self._rate_windows.get(api_id, []) if now - t < 60.0]
            if len(timestamps) >= max_per_minute:
                raise RateLimitExceeded(f"Rate limit reached for {api_id}")
            timestamps.append(now)
            self._rate_windows[api_id] = timestamps

    def _get_cached(self, cache_key):
        with self._lock:
            entry = self._cache.get(cache_key)
            if not entry:
                return None
            expires_at, value = entry
            if time.monotonic() > expires_at:
                del self._cache[cache_key]
                return None
            return value

    def _set_cached(self, cache_key, value):
        with self._lock:
            if len(self._cache) > 256:
                self._cache.clear()
            self._cache[cache_key] = (time.monotonic() + self.cache_ttl, value)

    def fetch_json(self, api_id, url, params=None, max_per_minute=30, use_cache=True):
        """Fetch and validate a JSON response with retries, caching, and rate limiting."""
        raw = self.fetch_text(
            api_id=api_id,
            url=url,
            params=params,
            max_per_minute=max_per_minute,
            use_cache=use_cache,
            expect_json=True,
        )
        return raw

    def fetch_text(self, api_id, url, params=None, max_per_minute=30, use_cache=True, expect_json=False):
        """Fetch text or JSON from an allowlisted HTTPS endpoint."""
        self._validate_url(url)
        param_tuple = tuple(sorted((params or {}).items()))
        cache_key = (api_id, url, param_tuple, expect_json)

        if use_cache:
            cached = self._get_cached(cache_key)
            if cached is not None:
                return cached

        self._check_rate_limit(api_id, max_per_minute=max_per_minute)

        last_err = None
        for attempt in range(self.max_retries + 1):
            try:
                resp = self._session.get(url, params=params, timeout=self.default_timeout)
                resp.raise_for_status()
                data = resp.json() if expect_json else resp.text
                if use_cache:
                    self._set_cached(cache_key, data)
                return data
            except (requests.RequestException, ValueError) as exc:
                last_err = exc
                logger.warning("API call failed (%s, attempt %d): %s", api_id, attempt + 1, exc)
                if attempt < self.max_retries:
                    time.sleep(0.25 * (attempt + 1))

        raise RuntimeError(f"{api_id} request failed: {last_err}") from last_err


connector = SafeAPIConnector()
