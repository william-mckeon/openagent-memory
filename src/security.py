"""Inbound authentication for openagent-memory.

A single transport secret (`MEMORY_API_KEY`) gates the api -> memory boundary.
There is deliberately no HMAC layer here: unlike openagent-logger, memory is not
an append-only, offline-re-verifiable ledger. Its vectors are derived, regenerable
data, so payload-signing would buy nothing. The transport key is the right amount
of auth for this boundary.

Compromise containment: a memory compromise exposes only MEMORY_API_KEY (this
boundary) and INFRA_API_KEY (the outbound /embed boundary). It cannot reach the
frontend boundary, the logger, or the compute provider directly.
"""

from __future__ import annotations

import hmac
import logging

from fastapi import Header, HTTPException, status

logger = logging.getLogger("openagent_memory.security")


class APIKeyValidator:
    """Validates the inbound X-API-Key header against the configured secret.

    The comparison is constant-time (`hmac.compare_digest`) so a timing side
    channel cannot be used to recover the key byte by byte.
    """

    def __init__(self, expected_key: str) -> None:
        if not expected_key:
            # Fail loudly at construction rather than silently accepting every caller.
            raise RuntimeError("MEMORY_API_KEY is required but was empty.")
        self._expected_key = expected_key

    def verify(self, provided_key: str | None) -> None:
        if provided_key is None or not hmac.compare_digest(provided_key, self._expected_key):
            logger.warning("Rejected request: missing or invalid X-API-Key")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing API key",
            )


# Populated once at application startup (see backend/api.py lifespan).
_validator: APIKeyValidator | None = None


def configure(expected_key: str) -> None:
    """Install the process-wide validator. Called from the FastAPI lifespan."""
    global _validator
    _validator = APIKeyValidator(expected_key)


async def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    """FastAPI dependency: raises 401 unless a valid X-API-Key is present."""
    if _validator is None:  # pragma: no cover - misconfiguration guard
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Auth not configured",
        )
    _validator.verify(x_api_key)
