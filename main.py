from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import __version__
from backend.api import (
    router_conjunctions,
    router_ground_scheduling,
    router_jobs,
    router_maintenance,
    router_maneuver,
    router_maneuver_detection,
    router_propagate,
    router_ssa,
    router_tle,
)
from backend.api.errors import public_message, register_error_handlers
from backend.api.security import API_KEY_HEADER
from backend.config import get_settings
from backend.jobs import JobRunner
from backend.logging_config import configure_logging
from backend.models.db import init_db, is_database_ready
from backend.services import Services, build_services
from backend.snapshot import restore_snapshot
from backend.startup import queue_startup_jobs

ALLOWED_METHODS = ("GET", "POST")
ALLOWED_HEADERS = ("Content-Type", API_KEY_HEADER)

ROUTERS = (
    router_tle,
    router_conjunctions,
    router_maneuver,
    router_maneuver_detection,
    router_propagate,
    router_ssa,
    router_ground_scheduling,
    router_maintenance,
    router_jobs,
)


class DashboardFiles(StaticFiles):
    """Makes browsers revalidate, so that modules of different versions are never mixed."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    restore_snapshot(get_settings())
    init_db()
    queue_startup_jobs(app.state.services, app.state.jobs)
    yield


def create_app(services: Optional[Services] = None) -> FastAPI:
    """Build the application, with its own services unless others are given."""
    settings = get_settings()
    app = FastAPI(
        title="ASTM Prototype API",
        description="Advanced Space Traffic Management",
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(GZipMiddleware, compresslevel=6)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=list(ALLOWED_METHODS),
        allow_headers=list(ALLOWED_HEADERS),
    )

    app.state.services = services or build_services(settings)
    app.state.jobs = JobRunner(describe_error=public_message)
    register_error_handlers(app)
    for module in ROUTERS:
        app.include_router(module.router)

    app.mount("/assets", DashboardFiles(directory=settings.dashboard_dir / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def read_dashboard() -> FileResponse:
        return FileResponse(settings.dashboard_dir / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/health", tags=["Root"])
    def health_check(response: Response):
        """Report whether the API can read its database; 503 if it cannot."""
        database_ok = is_database_ready()
        if not database_ok:
            response.status_code = 503
        return {
            "status": "OK" if database_ok else "UNAVAILABLE",
            "version": __version__,
            "database": "OK" if database_ok else "UNAVAILABLE",
            "public_demo": settings.public_demo,
        }

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
