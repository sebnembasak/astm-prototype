from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from backend.api.security import PROTECTED
from service.tle_service import tle_service

router = APIRouter(prefix="/tle", tags=["TLE Data"])


class SatelliteSchema(BaseModel):
    id: int
    sat_name: str
    epoch: Optional[str]
    source: Optional[str]


class TLEUpdateResponse(BaseModel):
    message: str
    count: int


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
    """Fetch the latest TLEs from Celestrak and update the catalogue."""
    try:
        count = tle_service.update_tles_from_source()
        return {"message": "TLE verileri başarıyla yüklendi", "count": count}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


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


@router.get("/history/{sat_id}", response_model=List[TLEHistoryEntrySchema])
def get_tle_history(sat_id: int):
    """Return archived and current TLEs of a satellite in epoch order."""
    history = tle_service.get_tle_history(sat_id)
    if not history:
        raise HTTPException(status_code=404, detail="Uydu bulunamadı")
    return history


# Declared last so that it does not shadow the static paths above.
@router.get("/{sat_id}")
def get_satellite_details(sat_id: int):
    """Return the raw catalogue record of a satellite."""
    sat = tle_service.get_satellite_by_id(sat_id)
    if not sat:
        raise HTTPException(status_code=404, detail="Uydu bulunamadı")
    return sat
