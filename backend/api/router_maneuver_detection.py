from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from backend.api.security import PROTECTED
from service.maneuver_detection_service import maneuver_detection_service

router = APIRouter(prefix="/maneuver-detection", tags=["Maneuver Detection"])


class DetectionRunResponse(BaseModel):
    status: str
    new_events: int


class ManeuverEventSchema(BaseModel):
    id: int
    norad_id: int
    sat_name: Optional[str]
    epoch_before: str
    epoch_after: str
    dt_hours: float
    delta_semi_major_km: float
    delta_inclination_deg: float
    delta_eccentricity: float
    velocity_residual_m_s: float
    maneuver_type: str
    confidence: float
    estimated_dv_m_s: float
    detected_at: str


@router.post("/run", response_model=DetectionRunResponse, dependencies=PROTECTED)
def run_detection():
    """Scan consecutive archived TLE epochs and store newly detected maneuvers."""
    new_count = maneuver_detection_service.detect_all_satellites()
    return {"status": "completed", "new_events": new_count}


@router.get("/events", response_model=Page[ManeuverEventSchema])
def get_events(
        params: PageParams = Depends(page_params),
        sat_id: Optional[int] = Query(None, ge=1),
):
    """Return a page of detected maneuvers, newest first."""
    try:
        items, total = maneuver_detection_service.get_maneuver_events(params.limit, params.offset, sat_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return Page.build(items, total, params)
