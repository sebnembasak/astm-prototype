from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from backend.api.dependencies import JobRunnerDep
from backend.api.security import JOB_ACCESS, reject_in_public_demo
from backend.jobs import JobStatus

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


# Route options shared by the endpoints that start a job.
STARTS_JOB = {"response_model": JobSchema, "status_code": 202, "dependencies": JOB_ACCESS}
RENEWS_DATA = {**STARTS_JOB, "dependencies": [*JOB_ACCESS, Depends(reject_in_public_demo)]}


@router.get("", response_model=List[JobSchema], dependencies=JOB_ACCESS)
def list_unfinished_jobs(jobs: JobRunnerDep):
    """Return the queued and running jobs, including those the server started itself."""
    return jobs.list_unfinished()


@router.get("/{job_id}", response_model=JobSchema, dependencies=JOB_ACCESS)
def get_job(job_id: str, jobs: JobRunnerDep):
    """Return the state of a job, with its result or error once it has finished."""
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="İş bulunamadı. Sunucu yeniden başlatılmış olabilir.")
    return job
