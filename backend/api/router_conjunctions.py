from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from backend.api.security import PROTECTED
from processing.conjunction import EVENT_TYPES
from service.conjunction_service import conjunction_service

router = APIRouter(prefix="/conjunctions", tags=["Conjunction Analysis"])


class ConjunctionAlertSchema(BaseModel):
    id: int
    sat1_id: int
    sat1_name: str
    sat2_id: int
    sat2_name: str
    tca: str
    miss_distance_km: float
    rel_velocity_km_s: float
    score: float
    created_at: str
    event_type: str


class ScreeningResponse(BaseModel):
    status: str
    processed_pairs: int
    alerts_saved: int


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


@router.post("/run-screening", response_model=ScreeningResponse, dependencies=PROTECTED)
def run_screening():
    """Run catalogue-wide conjunction screening for the next two hours."""
    try:
        return conjunction_service.run_conjunction_screening()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/alerts", response_model=Page[ConjunctionAlertSchema])
def get_latest_alerts(
        event_types: List[str] = Depends(event_types_param),
        params: PageParams = Depends(page_params),
):
    """Return a page of stored alerts for the requested event types."""
    items, total = conjunction_service.get_alerts(event_types, params.limit, params.offset)
    return Page.build(items, total, params)
