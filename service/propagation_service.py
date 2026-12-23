from datetime import datetime, timedelta
from typing import Any, Dict, List

from processing.coord_utils import teme_to_geodetic
from processing.propagator import propagate_grid
from service.errors import NotFoundError
from service.tle_service import TleService


class PropagationService:
    """Ground-track generation for map visualisation."""

    def __init__(self, tle: TleService):
        self._tle = tle

    def propagate_satellite(self, norad_id: int, start_time: datetime, end_time: datetime, step_seconds: int = 60) -> \
            List[Dict[str, Any]]:
        """Propagate a satellite over ``[start_time, end_time]`` at a fixed step.

        Returns:
            One point per step with TEME position/velocity and geodetic lat/lon/alt.

        Raises:
            ValueError: If ``step_seconds`` is not positive.
            NotFoundError: If the satellite does not exist.
            PropagationError: If the satellite cannot be propagated over the interval.
        """
        if step_seconds <= 0:
            raise ValueError("step_seconds must be positive")

        satrec = self._tle.get_satrec(norad_id)
        if not satrec:
            raise NotFoundError(f"Uydu bulunamadı. NORAD ID: {norad_id}")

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
