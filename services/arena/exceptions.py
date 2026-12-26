"""Typed exception hierarchy and secret-redaction helpers for Arena AI."""

import re

_SECRET_PATTERN = re.compile(
    r"(sk-arena-[A-Za-z0-9_\-]{6,}|Bearer\s+[A-Za-z0-9._\-]{8,})",
    re.IGNORECASE,
)


def redact_secrets(text: str, explicit_secret: str = "") -> str:
    """Mask Arena API keys and Bearer tokens so credentials never leak into logs or responses."""
    cleaned = str(text or "")
    if explicit_secret:
        cleaned = cleaned.replace(explicit_secret, "[REDACTED]")
    return _SECRET_PATTERN.sub("[REDACTED]", cleaned)


class ArenaError(Exception):
    """Base error for Arena AI integration failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        code: str = "arena_error",
        details: dict | None = None,
    ):
        safe_message = redact_secrets(message)
        super().__init__(safe_message)
        self.message = safe_message
        self.status_code = status_code
        self.code = code
        self.details = details or {}

    def to_dict(self) -> dict:
        payload = {
            "success": False,
            "error": self.message,
            "code": self.code,
            "provider": "arena",
        }
        if self.details:
            payload["details"] = self.details
        return payload


class ArenaConfigurationError(ArenaError):
    """Raised when ARENA_API_KEY or ARENA_API_BASE_URL is missing or invalid."""

    def __init__(self, message: str = "Arena AI is not configured. Set ARENA_API_KEY in your local .env file."):
        super().__init__(message, status_code=503, code="arena_not_configured")


class ArenaAuthError(ArenaError):
    """Raised when Arena AI rejects the configured API credential (401/403)."""

    def __init__(self, message: str = "Arena AI rejected the configured API key. Verify ARENA_API_KEY in .env."):
        super().__init__(message, status_code=401, code="arena_auth_failed")


class ArenaRateLimitError(ArenaError):
    """Raised when Arena AI returns HTTP 429 or an active cooldown is in effect."""

    def __init__(self, message: str = "Arena AI rate limit reached. Please retry shortly.", retry_after: int | None = None):
        details = {"retry_after_seconds": retry_after} if retry_after is not None else {}
        super().__init__(message, status_code=429, code="arena_rate_limited", details=details)
        self.retry_after = retry_after


class ArenaTimeoutError(ArenaError):
    """Raised when an Arena AI request times out."""

    def __init__(self, message: str = "Arena AI request timed out. Please try again."):
        super().__init__(message, status_code=504, code="arena_timeout")


class ArenaValidationError(ArenaError):
    """Raised when user input or uploaded media fails validation."""

    def __init__(self, message: str):
        super().__init__(message, status_code=400, code="arena_validation_error")


class ArenaUnsupportedCapabilityError(ArenaError):
    """Raised when a requested capability is not exposed by the verified Arena API."""

    def __init__(self, capability: str, message: str, *, documented_endpoints: list[str] | None = None):
        details = {"capability": capability}
        if documented_endpoints:
            details["documented_endpoints"] = documented_endpoints
        super().__init__(message, status_code=501, code="capability_unavailable", details=details)
        self.capability = capability


class ArenaUpstreamError(ArenaError):
    """Raised when Arena AI returns an unexpected status or malformed payload."""

    def __init__(self, message: str = "Arena AI returned an unexpected error.", status_code: int = 502):
        super().__init__(message, status_code=status_code, code="arena_upstream_error")
