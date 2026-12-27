"""API key protection for endpoints that change state or run expensive computations."""

import secrets
from typing import Optional
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader

from backend.config import get_settings

API_KEY_ENV_VAR = "ASTM_API_KEY"
API_KEY_HEADER = "X-API-Key"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

_api_key_header = APIKeyHeader(name=API_KEY_HEADER, auto_error=False)


def _is_local(request: Request) -> bool:
    """Whether the request was addressed to this computer, by a page of this computer if by any.

    The origin keeps other websites open in the browser from starting operations.
    """
    origin = request.headers.get("origin")
    return request.url.hostname in LOCAL_HOSTS and (origin is None or urlsplit(origin).hostname in LOCAL_HOSTS)


def require_api_key(request: Request, provided: Optional[str] = Security(_api_key_header)) -> None:
    """Reject the request unless it carries the configured API key.

    Without a configured key, the protected endpoints only serve the local computer.

    Raises:
        HTTPException: 403 for remote use without a configured key, 401 if the key is missing or wrong.
    """
    expected = get_settings().api_key
    if expected is None:
        if _is_local(request):
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Sunucuda {API_KEY_ENV_VAR} tanımlı değil. "
                "İşlemler yalnızca sunucunun kendi bilgisayarından başlatılabilir."
            ),
        )
    if provided is None or not secrets.compare_digest(provided.encode(), expected.get_secret_value().encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API anahtarı eksik ya da geçersiz.",
            headers={"WWW-Authenticate": API_KEY_HEADER},
        )


def require_job_access(request: Request, provided: Optional[str] = Security(_api_key_header)) -> None:
    """Like ``require_api_key``, but open to every visitor of a public demo."""
    if not get_settings().public_demo:
        require_api_key(request, provided)


def reject_in_public_demo() -> None:
    """Keep visitors of a public demo from renewing data that the snapshot already brings.

    Raises:
        HTTPException: 409 in a public demo.
    """
    if get_settings().public_demo:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu işlem tanıtım sürümünde kapalı. Veriler günde iki kez kendiliğinden yenilenir.",
        )


PROTECTED = [Depends(require_api_key)]
JOB_ACCESS = [Depends(require_job_access)]
