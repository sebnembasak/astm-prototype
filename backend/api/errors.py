"""HTTP status and user message of every expected failure."""

from typing import Dict, Optional, Tuple, Type

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.jobs import JobQueueFullError
from ingest.tle_fetcher import TleIngestError
from processing.errors import InvalidTleError, PropagationError
from service.errors import (
    AlertNotFoundError,
    EmptyCatalogueError,
    FormationFlightError,
    ManeuverEventNotFoundError,
    ModelNotTrainedError,
    NoReferenceSatelliteError,
    OutdatedAlertError,
    RegistryUnavailableError,
    SatelliteNotFoundError,
    StaleCatalogueError,
    TooLateToManeuverError,
    UnknownStationError,
)

# Message templates are formatted with the exception as ``e``.
ERROR_RESPONSES: Dict[Type[Exception], Tuple[int, str]] = {
    SatelliteNotFoundError: (status.HTTP_404_NOT_FOUND, "Uydu bulunamadı. NORAD ID: {e.norad_id}"),
    AlertNotFoundError: (
        status.HTTP_404_NOT_FOUND, "Uyarı bulunamadı. Liste yeni bir taramayla değişmiş olabilir.",
    ),
    ManeuverEventNotFoundError: (
        status.HTTP_404_NOT_FOUND, "Manevra bulunamadı. Liste yeni bir taramayla değişmiş olabilir.",
    ),
    OutdatedAlertError: (
        status.HTTP_409_CONFLICT, "TLE verileri bu taramadan sonra güncellendi. Yeni tarama başlatın.",
    ),
    RegistryUnavailableError: (
        status.HTTP_502_BAD_GATEWAY, "Uydu görev kaydı (GCAT) indirilemedi. Birkaç dakika sonra yeniden deneyin.",
    ),
    ModelNotTrainedError: (status.HTTP_409_CONFLICT, "SSA modeli hazır değil. Önce modeli eğitin."),
    JobQueueFullError: (
        status.HTTP_429_TOO_MANY_REQUESTS, "Sırada bekleyen çok işlem var. Birkaç dakika sonra yeniden deneyin.",
    ),
    UnknownStationError: (status.HTTP_422_UNPROCESSABLE_ENTITY, "Yer istasyonu bulunamadı: {e.name}"),
    TooLateToManeuverError: (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "Yakınlaşma geçmişte ya da manevra için çok yakın. Yeni tarama başlatın.",
    ),
    FormationFlightError: (
        status.HTTP_422_UNPROCESSABLE_ENTITY, "Birlikte uçan nesneler için kaçınma manevrası hesaplanamaz.",
    ),
    InvalidTleError: (status.HTTP_422_UNPROCESSABLE_ENTITY, "Uydunun TLE verisi geçersiz."),
    PropagationError: (
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "Uydu konumu {e.time_utc:%Y-%m-%d %H:%M} UTC için hesaplanamadı (SGP4 hata kodu {e.sgp4_code}).",
    ),
    TleIngestError: (status.HTTP_502_BAD_GATEWAY, "Hiçbir Celestrak grubu alınamadı ({e.failures})."),
    EmptyCatalogueError: (
        status.HTTP_503_SERVICE_UNAVAILABLE, "Katalogda uydu yok. Önce TLE verilerini güncelleyin.",
    ),
    NoReferenceSatelliteError: (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Referans yörüngeye uygun uydu yok. Önce TLE verilerini güncelleyin.",
    ),
    StaleCatalogueError: (
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Taranacak güncel TLE yok; {e.stale_count} kayıt {e.max_age_days} günden eski."
        " Önce TLE verilerini güncelleyin.",
    ),
}
UNEXPECTED_ERROR_MESSAGE = "Beklenmeyen bir sunucu hatası oluştu."


def _expected_response(exc: Exception) -> Optional[Tuple[int, str]]:
    for error in type(exc).__mro__:
        if error in ERROR_RESPONSES:
            status_code, template = ERROR_RESPONSES[error]
            return status_code, template.format(e=exc)
    return None


def public_message(exc: Exception) -> str:
    """Message that may be shown to the client; internals of unexpected errors stay in the log."""
    expected = _expected_response(exc)
    return expected[1] if expected else UNEXPECTED_ERROR_MESSAGE


def _error_response(_: Request, exc: Exception) -> JSONResponse:
    # The server logs the traceback of unexpected errors.
    status_code, message = _expected_response(exc) or (
        status.HTTP_500_INTERNAL_SERVER_ERROR, UNEXPECTED_ERROR_MESSAGE,
    )
    return JSONResponse({"detail": message}, status_code=status_code)


def register_error_handlers(app: FastAPI) -> None:
    for error in (*ERROR_RESPONSES, Exception):
        app.add_exception_handler(error, _error_response)
