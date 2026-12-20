import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import List

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.api import (
    router_conjunctions,
    router_ground_scheduling,
    router_maintenance,
    router_maneuver,
    router_maneuver_detection,
    router_propagate,
    router_ssa,
    router_tle,
)
from backend.api.security import API_KEY_HEADER
from backend.models.db import init_db

BASE_DIR = Path(__file__).resolve().parent
DASHBOARD_DIR = BASE_DIR / "dashboard"

DEFAULT_ALLOWED_ORIGINS = ("http://localhost:8000", "http://127.0.0.1:8000")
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
)


def allowed_origins() -> List[str]:
    """Origins permitted by CORS, from the comma-separated ``ALLOWED_ORIGINS`` variable.

    Falls back to the local dashboard origins when the variable is unset.
    """
    configured = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    return configured or list(DEFAULT_ALLOWED_ORIGINS)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="ASTM Prototype API",
        description="Advanced Space Traffic Management",
        version="2.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins(),
        allow_methods=list(ALLOWED_METHODS),
        allow_headers=list(ALLOWED_HEADERS),
    )

    for module in ROUTERS:
        app.include_router(module.router)

    app.mount("/assets", StaticFiles(directory=DASHBOARD_DIR / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def read_dashboard() -> FileResponse:
        return FileResponse(DASHBOARD_DIR / "index.html")

    @app.get("/health", tags=["Root"])
    async def health_check():
        return {"status": "OK", "services": ["api", "database"]}

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
