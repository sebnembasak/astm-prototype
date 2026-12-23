from datetime import datetime
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from backend.api.dependencies import ServicesDep

router = APIRouter(prefix="/maneuver", tags=["Maneuver Optimization"])


class ManeuverRequest(BaseModel):
    primary_norad_id: int = Field(..., ge=1)
    secondary_norad_id: int = Field(..., ge=1)
    tca: datetime
    target_miss_km: float = Field(1.0, gt=0, le=100)


class DeltaV(BaseModel):
    """Burn components in the orbit frame at the burn time."""
    radial: float
    along_track: float
    cross_track: float


class ManeuverResponse(BaseModel):
    success: bool
    message: str
    burn_time: Optional[str]  # None when no burn is needed.
    tca_original: str
    tca_predicted: str
    predicted_miss_km: float
    dv_magnitude_m_s: float
    dv_rtn_m_s: DeltaV
    probability_before: float
    probability_after: float


@router.post("/calculate", response_model=ManeuverResponse)
def calculate_maneuver(req: ManeuverRequest, services: ServicesDep):
    """Plan the smallest burn that brings the miss distance and collision probability to a safe level."""
    return services.maneuver.calculate_avoidance_maneuver(
        primary_norad_id=req.primary_norad_id,
        secondary_norad_id=req.secondary_norad_id,
        tca=req.tca,
        target_miss_km=req.target_miss_km,
    )
