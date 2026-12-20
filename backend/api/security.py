"""API key protection for endpoints that change state or run expensive computations."""

import os
import secrets
from typing import Optional

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader

API_KEY_ENV_VAR = "ASTM_API_KEY"
API_KEY_HEADER = "X-API-Key"

_api_key_header = APIKeyHeader(name=API_KEY_HEADER, auto_error=False)


def configured_api_key() -> Optional[str]:
    """Return the key from ``ASTM_API_KEY``, or ``None`` when it is unset or blank."""
    return os.getenv(API_KEY_ENV_VAR, "").strip() or None


def require_api_key(provided: Optional[str] = Security(_api_key_header)) -> None:
    """Reject the request unless it carries the configured API key.

    Fails closed: without a configured key the protected endpoints are unavailable.

    Raises:
        HTTPException: 503 if no key is configured, 401 if the key is missing or wrong.
    """
    expected = configured_api_key()
    if expected is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"This operation is disabled until {API_KEY_ENV_VAR} is configured on the server.",
        )
    if provided is None or not secrets.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid API key.",
            headers={"WWW-Authenticate": API_KEY_HEADER},
        )


PROTECTED = [Depends(require_api_key)]
