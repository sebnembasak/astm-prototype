from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.api.pagination import Page, PageParams, page_params
from backend.api.router_jobs import STARTS_JOB, job_runner
from backend.jobs import JobRunner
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


@router.post("/train", **STARTS_JOB)
def train_ssa(jobs: JobRunner = Depends(job_runner)):
    """Start training the SSA models on the UCS dataset."""
    return jobs.submit("ssa-training", lambda: {"message": ssa_service.train_model()})


@router.post("/run-analysis", **STARTS_JOB)
def run_analysis(jobs: JobRunner = Depends(job_runner)):
    """Start classifying the whole catalogue with the trained models."""
    return jobs.submit("ssa-analysis", lambda: {"processed_satellites": ssa_service.analyze_all_satellites()})


@router.get("/results", response_model=Page[SSAResultSchema])
def get_ssa_results(params: PageParams = Depends(page_params)):
    items, total = ssa_service.list_results(params.limit, params.offset)
    return Page.build(items, total, params)


@router.get("/regimes")
def get_regimes():
    """Return the cluster id to orbit regime mapping derived from the trained model."""
    ssa_service.ensure_models_loaded()
    return ssa_service.regime_map


@router.get("/prediction/{norad_id}", response_model=SSAPredictionSchema)
def get_ssa_prediction(norad_id: int):
    prediction = ssa_service.get_prediction(norad_id)
    if prediction is None:
        raise HTTPException(status_code=404, detail=f"No prediction for satellite {norad_id}")
    return prediction


@router.get("/status")
def get_ssa_status():
    """Return the number of unclassified and total catalogued objects."""
    return ssa_service.get_pending_classification_count()


@router.get("/heatmap")
def get_heatmap():
    return ssa_service.get_regime_heatmap_data()


@router.get("/performance-report")
def get_performance_report():
    report = ssa_service.get_metrics()
    if not report:
        raise HTTPException(status_code=404, detail="Henüz bir eğitim yapılmadı.")
    return report

