from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.api.dependencies import JobRunnerDep, ServicesDep
from backend.api.pagination import Page, PageParams, page_params
from backend.api.router_jobs import STARTS_JOB
from backend.config import get_settings
from ingest.tle_fetcher import GroupStatus
from processing.orbital_elements import OrbitRegime
from service.errors import SatelliteNotFoundError
from service.tle_service import TleService

router = APIRouter(prefix="/tle", tags=["TLE Data"])


class SatelliteSchema(BaseModel):
    norad_id: int
    sat_name: str
    epoch: Optional[str]
    source: Optional[str]
    # Missing when the stored TLE cannot be parsed.
    regime: Optional[OrbitRegime] = None
    perigee_km: Optional[float] = None
    apogee_km: Optional[float] = None
    inclination_deg: Optional[float] = None
    period_min: Optional[float] = None


class TLEHistoryEntrySchema(BaseModel):
    norad_id: Optional[int]
    sat_name: Optional[str]
    line1: str
    line2: str
    epoch: Optional[str]
    source: Optional[str]
    fetched_at: Optional[str]
    archived_at: Optional[str]


def _refresh_catalogue(tle: TleService) -> Dict[str, Any]:
    report = tle.update_tles_from_source()
    failed = [g.group for g in report.groups if g.status.is_failure]
    if report.total_stored:
        message = f"{report.total_stored} TLE kaydı güncellendi."
    else:
        message = "Yeni TLE alınmadı. Celestrak grupları en fazla iki saatte bir sorgulanır."
    if failed:
        message += f" Alınamayan gruplar: {', '.join(failed)}."
    if any(g.status is GroupStatus.REFUSED for g in report.groups):
        message += " CelesTrak isteği reddetti, iki saat sonra yeniden deneyin."
    return {"message": message, "count": report.total_stored, "groups": report.groups}


@router.post("/refresh", **STARTS_JOB)
def refresh_tles(jobs: JobRunnerDep, services: ServicesDep):
    """Start refreshing the catalogue from every Celestrak group that is due."""
    if get_settings().public_demo:
        raise HTTPException(
            status_code=409,
            detail="Bu tanıtım sürümünde veriler elle güncellenmez, her açılışta hazır dosyadan gelir.",
        )
    return jobs.submit("tle-refresh", lambda: _refresh_catalogue(services.tle))


@router.get("/list", response_model=Page[SatelliteSchema])
def list_satellites(services: ServicesDep, params: PageParams = Depends(page_params)):
    """Return a page of the catalogue ordered by name."""
    items, total = services.tle.list_satellites(params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/count")
def get_satellite_count(services: ServicesDep):
    """Return the number of catalogued objects."""
    count = services.tle.get_total_count()
    return {"count": count}


@router.get("/search", response_model=Page[SatelliteSchema])
def search_satellites(
        services: ServicesDep,
        q: str = Query(..., min_length=2, max_length=100),
        params: PageParams = Depends(page_params),
):
    """Search satellites by part of the name or by NORAD id."""
    items, total = services.tle.search_satellites(q, params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/history/{norad_id}", response_model=List[TLEHistoryEntrySchema])
def get_tle_history(norad_id: int, services: ServicesDep):
    """Return archived and current TLEs of a satellite in epoch order."""
    history = services.tle.get_tle_history(norad_id)
    if not history:
        raise SatelliteNotFoundError(norad_id)
    return history


# Declared last so that it does not shadow the static paths above.
@router.get("/{norad_id}")
def get_satellite_details(norad_id: int, services: ServicesDep):
    """Return the raw catalogue record of a satellite."""
    sat = services.tle.get_satellite(norad_id)
    if not sat:
        raise SatelliteNotFoundError(norad_id)
    return sat
