from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from service.ssa_service import ssa_service

router = APIRouter(prefix="/ssa", tags=["SSA Intelligence"])


class SSAResultSchema(BaseModel):
    sat_name: Optional[str]
    predicted_category: Optional[str]
    confidence: Optional[float]
    cluster_id: Optional[int]
    is_anomaly: Optional[int]
    predicted_country: Optional[str]
    decay_risk: Optional[str]
    regime_label: str


class SSAPredictionSchema(BaseModel):
    category: Optional[str]
    confidence: Optional[float]
    cluster_id: Optional[int]


@router.post("/train")
async def train_ssa():
    msg = ssa_service.train_model()
    return {"message": msg}


@router.post("/run-analysis")
async def run_analysis():
    count = ssa_service.analyze_all_satellites()
    return {"status": "Analysis completed", "processed_satellites": count}


@router.get("/results", response_model=Page[SSAResultSchema])
async def get_ssa_results(params: PageParams = Depends(page_params)):
    items, total = ssa_service.list_results(params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/regimes")
async def get_regimes():
    """cluster_id -> {name, color, icon} eşlemesi (küme merkezlerinden dinamik hesaplanır)."""
    ssa_service.ensure_models_loaded()
    return ssa_service.regime_map


@router.get("/prediction/{sat_id}", response_model=SSAPredictionSchema)
async def get_ssa_prediction(sat_id: int):
    prediction = ssa_service.get_prediction(sat_id)
    if prediction is None:
        raise HTTPException(status_code=404, detail=f"No prediction for satellite {sat_id}")
    return prediction


@router.get("/status")
async def get_ssa_status():
    """Kaç uydu sınıflandırılmamış, toplam kaç uydu var."""
    return ssa_service.get_pending_classification_count()


@router.get("/heatmap")
async def get_heatmap():
    return ssa_service.get_regime_heatmap_data()


@router.get("/performance-report")
async def get_performance_report():
    report = ssa_service.get_metrics()
    if not report:
        raise HTTPException(status_code=404, detail="Henüz bir eğitim yapılmadı.")
    return report

