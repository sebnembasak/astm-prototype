from datetime import timedelta
from typing import List

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backend.api.dependencies import ServicesDep
from processing.timeutil import utc_now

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


class CatalogueOrbits(BaseModel):
    norad_ids: List[int]
    regimes: List[int]
    types: List[int]
    lines1: List[str]
    lines2: List[str]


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


@router.get("/catalogue", response_model=CatalogueOrbits)
def catalogue_orbits(request: Request, services: ServicesDep):
    """Orbits of the whole catalogue as parallel columns, for clients that run SGP4 themselves.

    Regimes are VLEO, LEO, MEO, GEO, HEO, OTHER as 0-5; types are payload, rocket body,
    debris, unidentified as 0-3. Answers 304 while the catalogue is unchanged.
    """
    headers = {"ETag": f'W/"{services.propagation.catalogue_revision()}"', "Cache-Control": "no-cache"}
    if request.headers.get("If-None-Match") == headers["ETag"]:
        return Response(status_code=304, headers=headers)
    return JSONResponse(services.propagation.catalogue_orbits()._asdict(), headers=headers)
