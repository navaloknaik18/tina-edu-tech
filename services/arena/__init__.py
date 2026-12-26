"""Arena AI integration package for TINA AI.

Provides dynamic model discovery via the verified Arena API (`GET /v1/models`),
honest capability reporting, strict credential protection, and modular hooks
for future verified image and video generation endpoints.
"""

from services.arena.client import ArenaClient
from services.arena.exceptions import (
    ArenaAuthError,
    ArenaConfigurationError,
    ArenaError,
    ArenaRateLimitError,
    ArenaTimeoutError,
    ArenaUnsupportedCapabilityError,
    ArenaUpstreamError,
    ArenaValidationError,
    redact_secrets,
)
from services.arena.models import (
    DOCUMENTED_ENDPOINTS,
    DOCUMENTED_LIMITATIONS,
    discover_models_and_capabilities,
)

__all__ = [
    "ArenaAuthError",
    "ArenaClient",
    "ArenaConfigurationError",
    "ArenaError",
    "ArenaRateLimitError",
    "ArenaTimeoutError",
    "ArenaUnsupportedCapabilityError",
    "ArenaUpstreamError",
    "ArenaValidationError",
    "DOCUMENTED_ENDPOINTS",
    "DOCUMENTED_LIMITATIONS",
    "discover_models_and_capabilities",
    "redact_secrets",
]
