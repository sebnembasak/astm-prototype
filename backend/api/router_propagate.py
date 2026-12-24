from datetime import datetime, timedelta
from typing import List

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel

from backend.api.dependencies import ServicesDep
from processing.timeutil import as_utc, utc_now

MAX_DURATION_MINUTES = 1440
MAX_STEP_SECONDS = 3600
MAX_POINTS = 2_000

router = APIRouter(prefix="/orbit", tags=["Orbit Propagation & Viz"])


class PositionPoint(BaseModel):
    time: str
    lat: float
    lon: float
    alt_km: float
    position_km: List[float]
    velocity_km_s: List[float]


class CurrentOrbit(BaseModel):
    norad_id: int
    time: str
    is_current: bool  # False when the TLE is too old for the present; ``time`` is its epoch then.
    lat: float
    lon: float
    altitude_km: float
    orbit_km: List[List[float]]


@router.get("/current/{norad_id}", response_model=CurrentOrbit)
def current_orbit(norad_id: int, services: ServicesDep):
    """One revolution of a satellite in TEME, centred on the position that is also given in geodetic coordinates."""
    return services.propagation.current_orbit(norad_id)


@router.get("/propagate/{norad_id}", response_model=List[PositionPoint])
def propagate_satellite_path(
        services: ServicesDep,
        norad_id: int,
        duration_minutes: int = Query(90, ge=1, le=MAX_DURATION_MINUTES),
        step_seconds: int = Query(60, ge=1, le=MAX_STEP_SECONDS),
):
    """Ground track of a satellite from now on, in geodetic coordinates."""
    if duration_minutes * 60 // step_seconds > MAX_POINTS:
        raise HTTPException(
            status_code=422,
            detail=f"İstenen yörünge {MAX_POINTS} noktayı aşıyor. Adımı büyütün ya da süreyi kısaltın.",
        )

    now = utc_now()
    end = now + timedelta(minutes=duration_minutes)

    return services.propagation.propagate_satellite(norad_id, now, end, step_seconds)


@router.get("/states", response_class=Response)
def catalogue_states(services: ServicesDep, time: datetime):
    """States of every object with a recent TLE, as rows of nine little-endian 32-bit floats.

    Columns: NORAD id, orbit regime (VLEO, LEO, MEO, GEO, HEO, OTHER as 0-5),
    TEME position (km) and velocity (km/s), and object type (payload, rocket body,
    debris, unidentified as 0-3).
    """
    states = services.propagation.catalogue_states(as_utc(time))
    return Response(states.astype("<f4").tobytes(), media_type="application/octet-stream")
