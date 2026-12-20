from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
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


@router.post("/refresh", response_model=TLEUpdateResponse)
async def refresh_tles():
    """Celestraktan TLE verilerini çeker ve veritabanını günceller."""
    try:
        count = tle_service.update_tles_from_source()
        return {"message": "TLE verileri başarıyla yüklendi", "count": count}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/list", response_model=Page[SatelliteSchema])
async def list_satellites(params: PageParams = Depends(page_params)):
    """Sistemdeki uyduları sayfalı listeler."""
    items, total = tle_service.list_satellites(params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/count")
async def get_satellite_count():
    """Toplam uydu sayısını döner"""
    count = tle_service.get_total_count()
    return {"count": count}


@router.get("/search", response_model=Page[SatelliteSchema])
async def search_satellites(
        q: str = Query(..., min_length=2, max_length=100),
        params: PageParams = Depends(page_params),
):
    """Uydu ismine göre arama yapar, sayfalı döner."""
    items, total = tle_service.search_satellites(q, params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/history/{sat_id}", response_model=List[TLEHistoryEntrySchema])
async def get_tle_history(sat_id: int):
    """Bir uydunun epoch'a göre sıralı geçmiş + güncel TLE'lerini döner (manevra tespiti için)."""
    history = tle_service.get_tle_history(sat_id)
    if not history:
        raise HTTPException(status_code=404, detail="Uydu bulunamadı")
    return history


# --- Bu ID endpointi en sonda olmalı
# --- Eğer üstte olursa "/count" isteğini de ID sanıp yakalar ve hata verir
@router.get("/{sat_id}")
async def get_satellite_details(sat_id: int):
    """IDye göre raw TLE verisini döner."""
    sat = tle_service.get_satellite_by_id(sat_id)
    if not sat:
        raise HTTPException(status_code=404, detail="Uydu bulunamadı")
    return sat
