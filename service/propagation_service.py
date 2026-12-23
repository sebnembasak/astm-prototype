from datetime import datetime, timedelta
from typing import List, Dict, Any
from service.errors import NotFoundError
from service.tle_service import tle_service
from processing.propagator import propagate_satrec
from processing.coord_utils import teme_pos_to_latlon


class PropagationService:
    """Ground-track generation for map visualisation."""

    def propagate_satellite(self, sat_id: int, start_time: datetime, end_time: datetime, step_seconds: int = 60) -> \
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

        satrec = tle_service.get_satrec_by_id(sat_id)
        if not satrec:
            raise NotFoundError(f"Bu id ile uydu bulunamadı. ID: {sat_id}")

        times = []
        current = start_time
        while current <= end_time:
            times.append(current)
            current += timedelta(seconds=step_seconds)

        states = propagate_satrec(satrec, times)

        results = []
        for state in states:
            r_km = state["r_km"]
            t_utc = state["time"]
            lat, lon, alt = teme_pos_to_latlon(r_km, t_utc)

            results.append({
                "time": t_utc.isoformat(),
                "position_km": list(r_km),
                "velocity_km_s": list(state["v_km_s"]),
                "lat": lat,
                "lon": lon,
                "alt_km": alt
            })

        return results


propagation_service = PropagationService()
