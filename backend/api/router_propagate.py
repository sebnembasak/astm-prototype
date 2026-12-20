from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from service.propagation_service import propagation_service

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


@router.get("/propagate/{sat_id}", response_model=List[PositionPoint])
async def propagate_satellite_path(
        sat_id: int,
        duration_minutes: int = Query(90, ge=1, le=MAX_DURATION_MINUTES),
        step_seconds: int = Query(60, ge=1, le=MAX_STEP_SECONDS),
):
    """
    Belirtilen uydu için şimdiki zamandan başlayarak Lat/Lon/Alt yörüngesini hesaplar.
    Frontend tarafında harita çizimi için kullanılır.
    """
    if duration_minutes * 60 // step_seconds > MAX_POINTS:
        raise HTTPException(
            status_code=422,
            detail=f"Requested track exceeds {MAX_POINTS} points; increase step_seconds or shorten the duration.",
        )

    now = datetime.now(timezone.utc)
    end = now + timedelta(minutes=duration_minutes)

    try:
        path = propagation_service.propagate_satellite(
            sat_id, now, end, step_seconds
        )
        return path
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))