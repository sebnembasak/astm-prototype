"""Mapping of domain errors to HTTP responses."""

from typing import Dict, Type

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from ingest.tle_fetcher import TleIngestError
from processing.errors import InvalidTleError, PropagationError
from service.errors import (
    EmptyCatalogueError,
    ManeuverNotPossibleError,
    NotFoundError,
    OutdatedAlertError,
    SSANotReadyError,
    UnknownStationError,
)

ERROR_STATUS: Dict[Type[Exception], int] = {
    NotFoundError: status.HTTP_404_NOT_FOUND,
    SSANotReadyError: status.HTTP_409_CONFLICT,
    OutdatedAlertError: status.HTTP_409_CONFLICT,
    UnknownStationError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    ManeuverNotPossibleError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    InvalidTleError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    PropagationError: status.HTTP_422_UNPROCESSABLE_ENTITY,
    TleIngestError: status.HTTP_502_BAD_GATEWAY,
    EmptyCatalogueError: status.HTTP_503_SERVICE_UNAVAILABLE,
}
UNEXPECTED_ERROR_MESSAGE = "Beklenmeyen bir sunucu hatası oluştu."


def public_message(exc: Exception) -> str:
    """Message that may be shown to the client; internals of unexpected errors stay in the log."""
    return str(exc) if isinstance(exc, tuple(ERROR_STATUS)) else UNEXPECTED_ERROR_MESSAGE


def _domain_error(_: Request, exc: Exception) -> JSONResponse:
    status_code = next(code for error, code in ERROR_STATUS.items() if isinstance(exc, error))
    return JSONResponse({"detail": str(exc)}, status_code=status_code)


def _unexpected_error(_: Request, __: Exception) -> JSONResponse:
    # The traceback is logged by the server; the client must not see internals.
    return JSONResponse(
        {"detail": UNEXPECTED_ERROR_MESSAGE},
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def register_error_handlers(app: FastAPI) -> None:
    for error in ERROR_STATUS:
        app.add_exception_handler(error, _domain_error)
    app.add_exception_handler(Exception, _unexpected_error)
