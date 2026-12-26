from datetime import datetime, timedelta
from typing import Any, Dict, List, NamedTuple, Optional, Tuple, get_args

import numpy as np

from processing.coord_utils import teme_to_geodetic
from processing.errors import InvalidTleError
from processing.object_type import ObjectType, object_type
from processing.orbital_elements import MeanElements, OrbitRegime
from processing.propagator import (
    orbit_path,
    propagate,
    propagate_grid,
    tle_age_days,
    tle_to_satrec,
)
from processing.timeutil import utc_now
from service.errors import SatelliteNotFoundError
from service.tle_service import MAX_TLE_AGE, TleService

REGIMES = get_args(OrbitRegime)
OBJECT_TYPES = get_args(ObjectType)


class CatalogueOrbits(NamedTuple):
    """TLE lines and class of every object with a usable TLE, as parallel columns."""
    norad_ids: List[int]
    regimes: List[int]  # Index into REGIMES.
    types: List[int]  # Index into OBJECT_TYPES.
    lines1: List[str]
    lines2: List[str]


class PropagationService:
    """Satellite positions for the map and the globe."""

    def __init__(self, tle: TleService):
        self._tle = tle
        self._cache: Optional[Tuple[Any, CatalogueOrbits]] = None

    def catalogue_revision(self) -> str:
        """Text that changes whenever ``catalogue_orbits`` does."""
        return "-".join(map(str, self._tle.get_revision()))

    def catalogue_orbits(self) -> CatalogueOrbits:
        """Orbits of the whole catalogue, parsed once per catalogue refresh."""
        revision = self._tle.get_revision()
        if self._cache is None or self._cache[0] != revision:
            self._cache = (revision, self._parse_catalogue())
        return self._cache[1]

    def current_orbit(self, norad_id: int) -> Dict[str, Any]:
        """One revolution of a satellite around the present, or around its TLE epoch when the TLE is old.

        Raises:
            SatelliteNotFoundError: If the satellite does not exist.
            PropagationError: If the satellite cannot be propagated.
        """
        satrec = self._tle.get_satrec(norad_id)
        if not satrec:
            raise SatelliteNotFoundError(norad_id)

        time = utc_now()
        age = timedelta(days=tle_age_days(satrec, time))
        is_current = abs(age) <= MAX_TLE_AGE
        if not is_current:
            time -= age
        r_km, _ = propagate(satrec, time)
        (lat,), (lon,), (altitude_km,) = teme_to_geodetic(r_km[np.newaxis], [time])
        return {
            "norad_id": norad_id,
            "time": time.isoformat(),
            "is_current": is_current,
            "lat": lat,
            "lon": lon,
            "altitude_km": altitude_km,
            "orbit_km": orbit_path(satrec, time).round(1).tolist(),
        }

    def _parse_catalogue(self) -> CatalogueOrbits:
        orbits = CatalogueOrbits([], [], [], [], [])
        for row in self._tle.get_all_tles():
            try:
                satrec = tle_to_satrec(row["line1"], row["line2"])
            except InvalidTleError:
                continue
            orbits.norad_ids.append(row["norad_id"])
            orbits.regimes.append(REGIMES.index(MeanElements.from_satrec(satrec).regime))
            orbits.types.append(OBJECT_TYPES.index(object_type(row["sat_name"] or "")))
            orbits.lines1.append(row["line1"])
            orbits.lines2.append(row["line2"])
        return orbits

    def propagate_satellite(self, norad_id: int, start_time: datetime, end_time: datetime, step_seconds: int = 60) -> \
            List[Dict[str, Any]]:
        """Propagate a satellite over ``[start_time, end_time]`` at a fixed step.

        Returns:
            One point per step with TEME position/velocity and geodetic lat/lon/alt.

        Raises:
            ValueError: If ``step_seconds`` is not positive.
            SatelliteNotFoundError: If the satellite does not exist.
            PropagationError: If the satellite cannot be propagated over the interval.
        """
        if step_seconds <= 0:
            raise ValueError("step_seconds must be positive")

        satrec = self._tle.get_satrec(norad_id)
        if not satrec:
            raise SatelliteNotFoundError(norad_id)

        times = []
        current = start_time
        while current <= end_time:
            times.append(current)
            current += timedelta(seconds=step_seconds)

        (positions,), (velocities,) = propagate_grid([satrec], times)
        lats, lons, altitudes = teme_to_geodetic(positions, times)

        return [
            {
                "time": time.isoformat(),
                "position_km": r_km,
                "velocity_km_s": v_km_s,
                "lat": lat,
                "lon": lon,
                "alt_km": alt_km,
            }
            for time, r_km, v_km_s, lat, lon, alt_km in zip(
                times, positions.tolist(), velocities.tolist(), lats.tolist(), lons.tolist(), altitudes.tolist(),
            )
        ]
