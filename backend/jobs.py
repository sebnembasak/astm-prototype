"""In-process background execution of long-running operations."""

import logging
import queue
import threading
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from processing.timeutil import utc_now

logger = logging.getLogger(__name__)

MAX_FINISHED_JOBS = 50
MAX_UNFINISHED_JOBS = 10


class JobQueueFullError(RuntimeError):
    """Too many jobs are waiting already."""


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


@dataclass
class Job:
    """One requested operation; ``result`` or ``error`` is set once it has finished."""

    kind: str
    params: Dict[str, Any]
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: JobStatus = JobStatus.QUEUED
    created_at: str = field(default_factory=lambda: utc_now().isoformat())
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    result: Any = None
    error: Optional[str] = None

    @property
    def is_finished(self) -> bool:
        return self.status in (JobStatus.SUCCEEDED, JobStatus.FAILED)


class JobRunner:
    """Runs jobs one at a time, in submission order.

    The operations are CPU-bound and share the database and the SSA models, so
    running them in parallel would add contention without saving time. Jobs live
    in memory: they are lost on restart and require a single server process.
    """

    def __init__(self, describe_error: Callable[[Exception], str] = str):
        """``describe_error`` turns an exception into the message shown to the client."""
        self._describe_error = describe_error
        self._jobs: Dict[str, Job] = {}
        self._queue: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None

    def submit(self, kind: str, operation: Callable[..., Any], **params: Any) -> Job:
        """Queue ``operation(**params)``, or return the unfinished job that already does the same.

        Raises:
            JobQueueFullError: If ``MAX_UNFINISHED_JOBS`` other jobs are queued or running.
        """
        with self._lock:
            unfinished = [job for job in self._jobs.values() if not job.is_finished]
            for job in unfinished:
                if (job.kind, job.params) == (kind, params):
                    return job
            if len(unfinished) >= MAX_UNFINISHED_JOBS:
                raise JobQueueFullError(f"{len(unfinished)} jobs are waiting")
            self._discard_oldest_finished()
            job = Job(kind, params)
            self._jobs[job.id] = job
            self._queue.put((job, operation))
            if self._worker is None:
                # A daemon thread does not delay server shutdown until the job ends.
                self._worker = threading.Thread(target=self._work, name="jobs", daemon=True)
                self._worker.start()
        return job

    def get(self, job_id: str) -> Optional[Job]:
        with self._lock:
            return self._jobs.get(job_id)

    def list_unfinished(self) -> List[Job]:
        """Return queued and running jobs in submission order."""
        with self._lock:
            return [job for job in self._jobs.values() if not job.is_finished]

    def _discard_oldest_finished(self) -> None:
        finished = [job.id for job in self._jobs.values() if job.is_finished]
        for job_id in finished[:max(0, len(finished) - MAX_FINISHED_JOBS + 1)]:
            del self._jobs[job_id]

    def _work(self) -> None:
        while True:
            self._run(*self._queue.get())

    def _run(self, job: Job, operation: Callable[..., Any]) -> None:
        job.started_at = utc_now().isoformat()
        job.status = JobStatus.RUNNING
        try:
            job.result = operation(**job.params)
            outcome = JobStatus.SUCCEEDED
        except Exception as exc:  # The worker must survive any failing job.
            logger.warning("Job %s (%s) failed", job.kind, job.id, exc_info=True)
            job.error = self._describe_error(exc)
            outcome = JobStatus.FAILED
        job.finished_at = utc_now().isoformat()
        # Set last: readers treat a finished status as "result and error are final".
        job.status = outcome
