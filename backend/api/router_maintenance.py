from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from backend.api.router_jobs import STARTS_JOB, job_runner
from backend.jobs import JobRunner
from service.maintenance_service import DEFAULT_SATELLITE_LIMIT, maintenance_service

router = APIRouter(prefix="/maintenance", tags=["Maintenance Impact Analysis"])


class AnalyzeRequest(BaseModel):
    station_name: str = Field(..., examples=["Ankara"])
    duration_hours: float = Field(..., gt=0, le=72, examples=[4.0])
    priority_satellite_norad_ids: Optional[List[int]] = Field(
        default=None,
        examples=[[25994, 27540]],
        description="NORAD IDs that must be included regardless of orbit profile.",
    )
    satellite_limit: int = Field(
        default=DEFAULT_SATELLITE_LIMIT, ge=5, le=80,
        description="Total satellites to analyze (higher = slower but more complete).",
    )


@router.post("/analyze", **STARTS_JOB)
def analyze_maintenance_impact(req: AnalyzeRequest, jobs: JobRunner = Depends(job_runner)):
    """Start ranking maintenance windows at a station over the next 7 days by lost contact.

    Window cost is the sum of overlapping pass durations, each weighted by the
    satellite's estimated orbital lifetime: 3.0 below 180 days, 2.0 below 365
    days and 1.0 otherwise or when drag is not measurable.
    """
    return jobs.submit(
        "maintenance-analysis",
        maintenance_service.analyze,
        station_name=req.station_name,
        duration_hours=req.duration_hours,
        priority_norad_ids=req.priority_satellite_norad_ids,
        satellite_limit=req.satellite_limit,
    )
