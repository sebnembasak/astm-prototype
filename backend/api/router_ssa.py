from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.api.dependencies import JobRunnerDep, ServicesDep
from backend.api.pagination import Page, PageParams, page_params
from backend.api.router_jobs import RENEWS_DATA
from processing.orbital_elements import OrbitRegime
from service.ssa_service import SSAService

router = APIRouter(prefix="/ssa", tags=["SSA Intelligence"])


class SSAAssessmentSchema(BaseModel):
    norad_id: int
    category: Optional[str]
    category_source: str = Field(
        description="REGISTRY, FAMILY or MODEL; for objects without a purpose the object type.",
    )
    confidence: Optional[float]
    country: Optional[str]
    regime: OrbitRegime
    is_anomaly: bool
    decay_risk: str


class SSAResultSchema(SSAAssessmentSchema):
    sat_name: Optional[str]


def _train(ssa: SSAService) -> Dict[str, str]:
    accuracy = ssa.train_model()
    return {"message": f"Model eğitildi. Daha önce görmediği uydu ailelerinde doğruluk: %{accuracy * 100:.1f}"}


@router.post("/train", **RENEWS_DATA)
def train_ssa(jobs: JobRunnerDep, services: ServicesDep):
    """Start training the purpose model on the payload registry."""
    return jobs.submit("ssa-training", lambda: _train(services.ssa))


@router.post("/run-analysis", **RENEWS_DATA)
def run_analysis(jobs: JobRunnerDep, services: ServicesDep):
    """Start assessing the whole catalogue."""
    return jobs.submit("ssa-analysis", lambda: {"processed_satellites": services.ssa.analyze_all_satellites()})


@router.get("/results", response_model=Page[SSAResultSchema])
def get_ssa_results(
        services: ServicesDep,
        q: Optional[str] = Query(None, max_length=100, description="Part of a satellite name, or a NORAD id."),
        regime: Optional[OrbitRegime] = None,
        purpose: Optional[str] = Query(None, max_length=50, description="A key of `purposes` in /ssa/status."),
        anomalies_only: bool = False,
        params: PageParams = Depends(page_params),
):
    """Return a page of the stored assessments that match every given filter."""
    items, total = services.ssa.list_results(params.limit, params.offset, q, regime, purpose, anomalies_only)
    return Page.build(items, total, params)


@router.get("/prediction/{norad_id}", response_model=SSAAssessmentSchema)
def get_ssa_prediction(norad_id: int, services: ServicesDep):
    prediction = services.ssa.get_prediction(norad_id)
    if prediction is None:
        raise HTTPException(status_code=404, detail=f"Bu uydu için değerlendirme yok. NORAD ID: {norad_id}")
    return prediction


@router.get("/status")
def get_ssa_status(services: ServicesDep):
    """Return the number of unclassified and total objects, and of classified ones by purpose."""
    return services.ssa.get_status()


@router.get("/heatmap")
def get_heatmap(services: ServicesDep):
    return services.ssa.get_regime_heatmap_data()


@router.get("/performance-report")
def get_performance_report(services: ServicesDep):
    report = services.ssa.get_metrics()
    if not report:
        raise HTTPException(status_code=404, detail="Henüz bir eğitim yapılmadı.")
    return report
