from typing import Annotated, List

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator

from backend.api.router_jobs import STARTS_JOB, job_runner
from backend.api.security import PROTECTED
from backend.jobs import JobRunner
from backend.models.db import connection
from backend.repositories import ground_stations
from ground_scheduling_config import (
    CANDIDATE_GROUND_STATIONS,
    DEFAULT_CONTACT_MINUTES_PER_DAY,
    DEFAULT_MIN_ELEVATION_DEG,
    DEFAULT_SCENARIO_DURATION_HOURS,
    DEFAULT_STATION_ALT_KM,
    SCENARIO_SATELLITE_COUNTS,
    SCENARIO_STATION_COUNTS,
)
from processing.timeutil import utc_now
from service.capacity_planning_service import capacity_planning_service

router = APIRouter(prefix="/ground-scheduling", tags=["Ground Station Scheduling"])

MAX_SCENARIO_SATELLITES = 200
MAX_SCENARIO_STATIONS = len(CANDIDATE_GROUND_STATIONS)
MAX_SCENARIO_DURATION_HOURS = 72
MAX_SCENARIO_GRID_SIZE = 20
MAX_CONTACT_MINUTES_PER_DAY = 240


class GroundStationIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    alt_km: float = Field(DEFAULT_STATION_ALT_KM, ge=-0.5, le=10)
    min_elevation_deg: float = Field(DEFAULT_MIN_ELEVATION_DEG, ge=0, lt=90)


class GroundStationOut(GroundStationIn):
    id: int
    created_at: str


SatelliteCount = Annotated[int, Field(ge=1, le=MAX_SCENARIO_SATELLITES)]
StationCount = Annotated[int, Field(ge=1, le=MAX_SCENARIO_STATIONS)]
DurationHours = Annotated[int, Field(ge=1, le=MAX_SCENARIO_DURATION_HOURS)]
ContactMinutes = Annotated[int, Field(ge=1, le=MAX_CONTACT_MINUTES_PER_DAY)]


class ScenarioRequest(BaseModel):
    num_satellites: SatelliteCount
    num_stations: StationCount
    duration_hours: DurationHours = DEFAULT_SCENARIO_DURATION_HOURS
    contact_minutes_per_day: ContactMinutes = DEFAULT_CONTACT_MINUTES_PER_DAY


class ScenarioGridRequest(BaseModel):
    satellite_counts: List[SatelliteCount] = Field(SCENARIO_SATELLITE_COUNTS, min_length=1)
    station_counts: List[StationCount] = Field(SCENARIO_STATION_COUNTS, min_length=1)
    duration_hours: DurationHours = DEFAULT_SCENARIO_DURATION_HOURS
    contact_minutes_per_day: ContactMinutes = DEFAULT_CONTACT_MINUTES_PER_DAY

    @model_validator(mode="after")
    def _limit_combinations(self) -> "ScenarioGridRequest":
        if len(self.satellite_counts) * len(self.station_counts) > MAX_SCENARIO_GRID_SIZE:
            raise ValueError(f"Scenario grid is limited to {MAX_SCENARIO_GRID_SIZE} combinations.")
        return self


@router.get("/stations", response_model=List[GroundStationOut])
def list_ground_stations():
    """Return user-registered ground stations."""
    with connection() as conn:
        return ground_stations.list_all(conn)


@router.post("/stations", response_model=GroundStationOut, dependencies=PROTECTED)
def create_ground_station(station: GroundStationIn):
    """Register a ground station."""
    created_at = utc_now().isoformat()
    with connection() as conn:
        station_id = ground_stations.insert(conn, station.model_dump(), created_at)
    return {**station.model_dump(), "id": station_id, "created_at": created_at}


@router.get("/candidate-stations")
def get_candidate_stations():
    """Return the candidate station pool used by capacity-planning scenarios."""
    return CANDIDATE_GROUND_STATIONS


@router.post("/scenario", **STARTS_JOB)
def run_single_scenario(req: ScenarioRequest, jobs: JobRunner = Depends(job_runner)):
    """Start a contact capacity scenario for one satellite and station count."""
    return jobs.submit("ground-scenario", capacity_planning_service.run_scenario, **req.model_dump())


@router.post("/scenarios", **STARTS_JOB)
def run_scenario_grid(req: ScenarioGridRequest, jobs: JobRunner = Depends(job_runner)):
    """Start contact capacity scenarios for every satellite and station count combination."""
    return jobs.submit("ground-scenario-grid", capacity_planning_service.run_all_scenarios, **req.model_dump())
