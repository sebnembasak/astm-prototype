from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from backend.api.dependencies import JobRunnerDep, ServicesDep
from backend.api.pagination import Page, PageParams, page_params
from backend.api.router_jobs import STARTS_JOB
from processing.conjunction import EVENT_TYPES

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


class EncounterObject(BaseModel):
    norad_id: int
    name: str
    altitude_km: float
    tle_age_days: float
    orbit_km: List[List[float]]


class EncounterSchema(BaseModel):
    """Geometry of an alert; positions are TEME, the uncertainty is assumed from the TLE age."""
    id: int
    miss_sigma_km: float
    combined_radius_km: float
    objects: List[EncounterObject]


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
            detail=f"Bilinmeyen olay türü: {', '.join(unknown) or '(boş)'}. Geçerli türler: {', '.join(EVENT_TYPES)}.",
        )
    return requested


@router.post("/run-screening", **STARTS_JOB)
def run_screening(jobs: JobRunnerDep, services: ServicesDep):
    """Start catalogue-wide conjunction screening for the next two hours."""
    return jobs.submit("conjunction-screening", services.conjunction.run_conjunction_screening)


@router.get("/alerts", response_model=Page[ConjunctionAlertSchema])
def get_latest_alerts(
        services: ServicesDep,
        event_types: List[str] = Depends(event_types_param),
        min_probability: Optional[float] = Query(None, ge=0, le=1, description="Lowest collision probability."),
        q: Optional[str] = Query(None, max_length=100, description="Part of a satellite name, or a NORAD id."),
        params: PageParams = Depends(page_params),
):
    """Return a page of stored alerts for the requested event types."""
    items, total = services.conjunction.get_alerts(event_types, params.limit, params.offset, min_probability, q)
    return Page.build(items, total, params)


@router.get("/alerts/{alert_id}/encounter", response_model=EncounterSchema)
def get_encounter(alert_id: int, services: ServicesDep):
    """Return both orbits of an alert and the uncertainty of its miss distance."""
    return services.conjunction.get_encounter(alert_id)


@router.get("/alerts/{alert_id}/cdm", response_class=PlainTextResponse)
def download_cdm(alert_id: int, services: ServicesDep):
    """Return an alert as a CCSDS 508.0-B-1 Conjunction Data Message (KVN)."""
    message_id, text = services.conjunction.export_cdm(alert_id)
    return PlainTextResponse(text, headers={"Content-Disposition": f'attachment; filename="{message_id}.cdm"'})
