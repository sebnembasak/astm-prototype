from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from backend.api.router_jobs import STARTS_JOB, job_runner
from backend.jobs import JobRunner
from service.maneuver_detection_service import maneuver_detection_service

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
    velocity_residual_m_s: float
    maneuver_type: str
    confidence: float
    estimated_dv_m_s: float
    detected_at: str


@router.post("/run", **STARTS_JOB)
def run_detection(jobs: JobRunner = Depends(job_runner)):
    """Start scanning consecutive archived TLE epochs for new maneuvers."""
    return jobs.submit(
        "maneuver-detection", lambda: {"new_events": maneuver_detection_service.detect_all_satellites()},
    )


@router.get("/events", response_model=Page[ManeuverEventSchema])
def get_events(
        params: PageParams = Depends(page_params),
        norad_id: Optional[int] = Query(None, ge=1),
):
    """Return a page of detected maneuvers, newest first."""
    items, total = maneuver_detection_service.get_maneuver_events(params.limit, params.offset, norad_id)
    return Page.build(items, total, params)
