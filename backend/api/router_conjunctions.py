from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any
from datetime import datetime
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


@router.post("/run-screening", response_model=ScreeningResponse)
async def run_screening():
    """Run catalogue-wide conjunction screening for the next two hours."""
    try:
        return conjunction_service.run_conjunction_screening()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/alerts")
async def get_latest_alerts(limit: int = 50, type: str = "COLLISION", page: int = 1) -> Dict[str, Any]:
    """
    Veritabanındaki uyarıları sayfalı getirir.
    type: virgülle ayrılmış event_type listesi (COLLISION, FORMATION, GEO_NEIGHBOR, DOCKING)
    """
    return conjunction_service.get_alerts(limit=limit, event_type=type, page=page)
