from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.models.db import get_conn
from ground_scheduling_config import (
    CANDIDATE_GROUND_STATIONS,
    DEFAULT_MIN_ELEVATION_DEG,
    DEFAULT_SCENARIO_DURATION_HOURS,
    DEFAULT_STATION_ALT_KM,
    SCENARIO_SATELLITE_COUNTS,
    SCENARIO_STATION_COUNTS,
)
from service.capacity_planning_service import capacity_planning_service

router = APIRouter(prefix="/ground-scheduling", tags=["Ground Station Scheduling"])

MAX_SCENARIO_SATELLITES = 200
MAX_SCENARIO_STATIONS = len(CANDIDATE_GROUND_STATIONS)
MAX_SCENARIO_DURATION_HOURS = 72
MAX_SCENARIO_GRID_SIZE = 20


class GroundStationIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    alt_km: float = Field(DEFAULT_STATION_ALT_KM, ge=-0.5, le=10)
    min_elevation_deg: float = Field(DEFAULT_MIN_ELEVATION_DEG, ge=0, lt=90)


class GroundStationOut(GroundStationIn):
    id: int
    created_at: str


class ScenarioResultOut(BaseModel):
    num_satellites: int
    actual_satellites_used: int
    num_stations: int
    total_passes: int
    missed_passes: int
    capacity_loss_pct: float
    additional_stations_for_target: Optional[int]
    additional_stations_path: Optional[List[str]]


def _parse_counts(raw: Optional[str], name: str, upper: int) -> List[int]:
    """Parse a comma-separated list of positive integers bounded by ``upper``."""
    if not raw:
        return []
    try:
        values = [int(part) for part in raw.split(",") if part.strip()]
    except ValueError:
        raise HTTPException(status_code=422, detail=f"{name} must be a comma-separated list of integers.")
    if not values or any(not 1 <= v <= upper for v in values):
        raise HTTPException(status_code=422, detail=f"{name} values must be between 1 and {upper}.")
    return values


@router.get("/stations", response_model=List[GroundStationOut])
async def list_ground_stations():
    """Kullanıcı tarafından kaydedilmiş gerçek yer istasyonlarını döner."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT id, name, lat, lon, alt_km, min_elevation_deg, created_at FROM ground_stations ORDER BY id")
    rows = [dict(row) for row in cur.fetchall()]
    conn.close()
    return rows


@router.post("/stations", response_model=GroundStationOut)
async def create_ground_station(station: GroundStationIn):
    """Yeni bir yer istasyonu kaydeder (Dashboard'daki Leaflet harita üzerinde gösterim için)."""
    conn = get_conn()
    cur = conn.cursor()
    now = datetime.now(timezone.utc).isoformat()
    cur.execute("""
        INSERT INTO ground_stations (name, lat, lon, alt_km, min_elevation_deg, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (station.name, station.lat, station.lon, station.alt_km, station.min_elevation_deg, now))
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return {**station.model_dump(), "id": new_id, "created_at": now}


@router.get("/candidate-stations")
async def get_candidate_stations():
    """
    Kapasite planlama senaryolarında 'ek istasyon' aranırken kullanılan
    aday istasyon havuzunu döner (dashboard haritasında referans gösterim için).
    """
    return CANDIDATE_GROUND_STATIONS


@router.get("/scenario", response_model=ScenarioResultOut)
async def run_single_scenario(
        num_satellites: int = Query(..., ge=1, le=MAX_SCENARIO_SATELLITES),
        num_stations: int = Query(..., ge=1, le=MAX_SCENARIO_STATIONS),
        duration_hours: int = Query(DEFAULT_SCENARIO_DURATION_HOURS, ge=1, le=MAX_SCENARIO_DURATION_HOURS),
):
    """Tek bir (uydu sayısı, istasyon sayısı) kombinasyonu için kapasite kaybı senaryosu çalıştırır."""
    try:
        result = capacity_planning_service.run_scenario(num_satellites, num_stations, duration_hours)
        return result.__dict__
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/scenarios", response_model=List[ScenarioResultOut])
async def run_scenario_grid(
        satellite_counts: Optional[str] = Query(None, description="Virgülle ayrılmış uydu sayıları, örn: 3,10,30,80"),
        station_counts: Optional[str] = Query(None, description="Virgülle ayrılmış istasyon sayıları, örn: 1,2,3"),
        duration_hours: int = Query(DEFAULT_SCENARIO_DURATION_HOURS, ge=1, le=MAX_SCENARIO_DURATION_HOURS),
):
    """
    Büyüme hedefine paralel uydu sayıları (varsayılan 3/10/30/80)
    x istasyon sayıları (varsayılan 1/2/3) ızgarasını tarayıp, her kombinasyon
    için kapasite kaybı senaryosu üretir. Dashboard'daki senaryo karşılaştırma
    grafiğinin veri kaynağıdır.
    """
    sat_counts = _parse_counts(satellite_counts, "satellite_counts", MAX_SCENARIO_SATELLITES) or SCENARIO_SATELLITE_COUNTS
    stat_counts = _parse_counts(station_counts, "station_counts", MAX_SCENARIO_STATIONS) or SCENARIO_STATION_COUNTS
    if len(sat_counts) * len(stat_counts) > MAX_SCENARIO_GRID_SIZE:
        raise HTTPException(
            status_code=422,
            detail=f"Scenario grid is limited to {MAX_SCENARIO_GRID_SIZE} combinations.",
        )

    try:
        results = capacity_planning_service.run_all_scenarios(sat_counts, stat_counts, duration_hours)
        return [r.__dict__ for r in results]
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
