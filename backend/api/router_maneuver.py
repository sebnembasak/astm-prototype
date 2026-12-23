from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from service.maneuver_service import maneuver_service

router = APIRouter(prefix="/maneuver", tags=["Maneuver Optimization"])


class ManeuverRequest(BaseModel):
    primary_norad_id: int = Field(..., ge=1)
    secondary_norad_id: int = Field(..., ge=1)
    tca: datetime
    target_miss_km: float = Field(1.0, gt=0, le=100)


class ManeuverResponse(BaseModel):
    success: bool
    burn_time: str
    tca_original: str
    predicted_miss_km: float
    dv_vector_m_s: list
    dv_magnitude_m_s: float
    message: str


@router.post("/calculate", response_model=ManeuverResponse)
def calculate_maneuver(req: ManeuverRequest):
    """Compute the minimum-ΔV avoidance burn for a conjunction."""
    return maneuver_service.calculate_avoidance_maneuver(
        primary_norad_id=req.primary_norad_id,
        secondary_norad_id=req.secondary_norad_id,
        tca=req.tca,
        target_miss_km=req.target_miss_km,
    )
