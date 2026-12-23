from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from backend.api.security import PROTECTED
from ingest.tle_fetcher import GroupStatus, TleIngestError
from service.tle_service import tle_service

router = APIRouter(prefix="/tle", tags=["TLE Data"])


class SatelliteSchema(BaseModel):
    norad_id: int
    sat_name: str
    epoch: Optional[str]
    source: Optional[str]


class TLEGroupResultSchema(BaseModel):
    group: str
    status: GroupStatus
    received: int
    stored: int
    rejected: int
    error: Optional[str]


class TLEUpdateResponse(BaseModel):
    message: str
    count: int
    groups: List[TLEGroupResultSchema]


class TLEHistoryEntrySchema(BaseModel):
    norad_id: Optional[int]
    sat_name: Optional[str]
    line1: str
    line2: str
    epoch: Optional[str]
    source: Optional[str]
    fetched_at: Optional[str]
    archived_at: Optional[str]


@router.post("/refresh", response_model=TLEUpdateResponse, dependencies=PROTECTED)
def refresh_tles():
    """Refresh the catalogue from every Celestrak group that is due, reporting each group."""
    try:
        report = tle_service.update_tles_from_source()
    except TleIngestError as exc:
        raise HTTPException(status_code=502, detail=str(exc))

    failed = [g.group for g in report.groups if g.status is GroupStatus.FAILED]
    if report.total_stored:
        message = f"{report.total_stored} TLE kaydı güncellendi."
    else:
        message = "Yeni TLE alınmadı; Celestrak grupları en fazla iki saatte bir sorgulanır."
    if failed:
        message += f" Alınamayan gruplar: {', '.join(failed)}."
    return {"message": message, "count": report.total_stored, "groups": report.groups}


@router.get("/list", response_model=Page[SatelliteSchema])
def list_satellites(params: PageParams = Depends(page_params)):
    """Return a page of the catalogue ordered by name."""
    items, total = tle_service.list_satellites(params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/count")
def get_satellite_count():
    """Return the number of catalogued objects."""
    count = tle_service.get_total_count()
    return {"count": count}


@router.get("/search", response_model=Page[SatelliteSchema])
def search_satellites(
        q: str = Query(..., min_length=2, max_length=100),
        params: PageParams = Depends(page_params),
):
    """Search satellites by name."""
    items, total = tle_service.search_satellites(q, params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/history/{norad_id}", response_model=List[TLEHistoryEntrySchema])
def get_tle_history(norad_id: int):
    """Return archived and current TLEs of a satellite in epoch order."""
    history = tle_service.get_tle_history(norad_id)
    if not history:
        raise HTTPException(status_code=404, detail="Uydu bulunamadı")
    return history


# Declared last so that it does not shadow the static paths above.
@router.get("/{norad_id}")
def get_satellite_details(norad_id: int):
    """Return the raw catalogue record of a satellite."""
    sat = tle_service.get_satellite(norad_id)
    if not sat:
        raise HTTPException(status_code=404, detail="Uydu bulunamadı")
    return sat
