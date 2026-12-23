from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from backend.api.router_jobs import STARTS_JOB, job_runner
from backend.jobs import JobRunner
from processing.conjunction import EVENT_TYPES
from service.conjunction_service import conjunction_service

router = APIRouter(prefix="/conjunctions", tags=["Conjunction Analysis"])


class ConjunctionAlertSchema(BaseModel):
    id: int
    sat1_norad_id: int
    sat1_name: str
    sat2_norad_id: int
    sat2_name: str
    tca: str
    miss_distance_km: float
    rel_velocity_km_s: float
    collision_probability: Optional[float]
    created_at: str
    event_type: str


def event_types_param(
        type: str = Query(
            "COLLISION",
            description=f"Comma-separated event types: {', '.join(EVENT_TYPES)}.",
        ),
) -> List[str]:
    requested = list(dict.fromkeys(t.strip().upper() for t in type.split(",") if t.strip()))
    unknown = [t for t in requested if t not in EVENT_TYPES]
    if not requested or unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown event type(s): {', '.join(unknown) or '(empty)'}. Allowed: {', '.join(EVENT_TYPES)}.",
        )
    return requested


@router.post("/run-screening", **STARTS_JOB)
def run_screening(jobs: JobRunner = Depends(job_runner)):
    """Start catalogue-wide conjunction screening for the next two hours."""
    return jobs.submit("conjunction-screening", conjunction_service.run_conjunction_screening)


@router.get("/alerts", response_model=Page[ConjunctionAlertSchema])
def get_latest_alerts(
        event_types: List[str] = Depends(event_types_param),
        min_probability: Optional[float] = Query(None, ge=0, le=1, description="Lowest collision probability."),
        params: PageParams = Depends(page_params),
):
    """Return a page of stored alerts for the requested event types."""
    items, total = conjunction_service.get_alerts(event_types, params.limit, params.offset, min_probability)
    return Page.build(items, total, params)
