"""Objects of the running application that endpoints can ask for."""

from typing import Annotated

from fastapi import Depends, Request

from backend.jobs import JobRunner
from backend.services import Services


def _services(request: Request) -> Services:
    return request.app.state.services


def _job_runner(request: Request) -> JobRunner:
    return request.app.state.jobs


ServicesDep = Annotated[Services, Depends(_services)]
JobRunnerDep = Annotated[JobRunner, Depends(_job_runner)]
