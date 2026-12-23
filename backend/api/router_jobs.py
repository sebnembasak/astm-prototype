from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from backend.api.security import PROTECTED
from backend.jobs import JobRunner, JobStatus

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


class JobSchema(BaseModel):
    id: str
    kind: str
    status: JobStatus
    created_at: str
    started_at: Optional[str]
    finished_at: Optional[str]
    result: Any
    error: Optional[str]


def job_runner(request: Request) -> JobRunner:
    return request.app.state.jobs


# Route options shared by the endpoints that start a job.
STARTS_JOB = {"response_model": JobSchema, "status_code": 202, "dependencies": PROTECTED}


@router.get("/{job_id}", response_model=JobSchema, dependencies=PROTECTED)
def get_job(job_id: str, jobs: JobRunner = Depends(job_runner)):
    """Return the state of a job, with its result or error once it has finished."""
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="İş bulunamadı; sunucu yeniden başlatılmış olabilir.")
    return job
