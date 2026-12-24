from datetime import datetime, timedelta
from typing import Any, Dict, List, NamedTuple, Optional, Tuple, get_args

import numpy as np
from sgp4.api import SatrecArray

from processing.coord_utils import teme_to_geodetic
from processing.errors import InvalidTleError
from processing.object_type import ObjectType, object_type
from processing.orbital_elements import MeanElements, OrbitRegime
from processing.propagator import (
    orbit_path,
    propagate,
    propagate_catalogue,
    propagate_grid,
    tle_age_days,
    tle_to_satrec,
    utc_dt_to_jd,
)
from processing.timeutil import utc_now
from service.errors import SatelliteNotFoundError
from service.tle_service import MAX_TLE_AGE, TleService

REGIMES = get_args(OrbitRegime)
OBJECT_TYPES = get_args(ObjectType)


class _Catalogue(NamedTuple):
    """Catalogue prepared for propagation; one row per object."""
    norad_ids: np.ndarray
    regimes: np.ndarray  # Index into REGIMES.
    types: np.ndarray  # Index into OBJECT_TYPES.
    epochs_jd: np.ndarray
    satrecs: SatrecArray


class PropagationService:
    """Satellite positions for the map and the globe."""

    def __init__(self, tle: TleService):
        self._tle = tle
        self._cache: Optional[Tuple[Any, _Catalogue]] = None

    def catalogue_states(self, time: datetime) -> np.ndarray:
        """TEME states of every object whose TLE is recent at ``time``.

        Returns:
            One row per object: NORAD id, index into ``REGIMES``, position (km), velocity (km/s),
            index into ``OBJECT_TYPES``.
        """
        catalogue = self._catalogue()
        if not catalogue.norad_ids.size:
            return np.empty((0, 9))
        errors, r_km, v_km_s = propagate_catalogue(catalogue.satrecs, time)
        age_days = np.abs(sum(utc_dt_to_jd(time)) - catalogue.epochs_jd)
        usable = (errors == 0) & (age_days <= MAX_TLE_AGE / timedelta(days=1))
        return np.column_stack([catalogue.norad_ids, catalogue.regimes, r_km, v_km_s, catalogue.types])[usable]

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

    def _catalogue(self) -> _Catalogue:
        """Parse the TLEs once per catalogue refresh."""
        revision = self._tle.get_revision()
        if self._cache is None or self._cache[0] != revision:
            self._cache = (revision, self._parse_catalogue())
        return self._cache[1]

    def _parse_catalogue(self) -> _Catalogue:
        norad_ids, types, satrecs = [], [], []
        for row in self._tle.get_all_tles():
            try:
                satrecs.append(tle_to_satrec(row["line1"], row["line2"]))
            except InvalidTleError:
                continue
            norad_ids.append(row["norad_id"])
            types.append(OBJECT_TYPES.index(object_type(row["sat_name"] or "")))
        return _Catalogue(
            norad_ids=np.array(norad_ids),
            regimes=np.array([REGIMES.index(MeanElements.from_satrec(s).regime) for s in satrecs]),
            types=np.array(types),
            epochs_jd=np.array([s.jdsatepoch + s.jdsatepochF for s in satrecs]),
            satrecs=SatrecArray(satrecs),
        )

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
