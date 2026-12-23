from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from backend.api.dependencies import JobRunnerDep, ServicesDep
from backend.api.pagination import Page, PageParams, page_params
from backend.api.router_jobs import STARTS_JOB

router = APIRouter(prefix="/maneuver-detection", tags=["Maneuver Detection"])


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
    maneuver_type: str
    confidence: float
    estimated_dv_m_s: float
    detected_at: str


@router.post("/run", **STARTS_JOB)
def run_detection(jobs: JobRunnerDep, services: ServicesDep):
    """Start scanning consecutive archived TLE epochs for new maneuvers."""
    return jobs.submit(
        "maneuver-detection", lambda: {"new_events": services.maneuver_detection.detect_all_satellites()},
    )


@router.get("/events", response_model=Page[ManeuverEventSchema])
def get_events(
        services: ServicesDep,
        params: PageParams = Depends(page_params),
        norad_id: Optional[int] = Query(None, ge=1),
):
    """Return a page of detected maneuvers, newest first."""
    items, total = services.maneuver_detection.get_maneuver_events(params.limit, params.offset, norad_id)
    return Page.build(items, total, params)
