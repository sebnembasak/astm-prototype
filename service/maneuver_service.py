from datetime import datetime, timedelta
from typing import Dict, Any
from processing.timeutil import as_utc
from service.errors import NotFoundError
from service.tle_service import tle_service
from planner.optimizer import find_minimal_dv
from processing.propagate_wrapper import propagate_satrec_single


class ManeuverService:
    """Collision-avoidance maneuver planning for a conjunction pair."""

    def calculate_avoidance_maneuver(self,
                                     primary_norad_id: int,
                                     secondary_norad_id: int,
                                     tca: datetime,
                                     target_miss_km: float = 2.0) -> Dict[str, Any]:
        """Find the minimal impulsive burn that raises the miss distance to ``target_miss_km``.

        Args:
            primary_norad_id: Satellite performing the maneuver.
            secondary_norad_id: Conjunction counterpart (debris or satellite).
            tca: Time of closest approach; a naive value is taken as UTC.
            target_miss_km: Required miss distance at TCA.

        Raises:
            NotFoundError: If either satellite does not exist.
        """
        tca = as_utc(tca)
        sat1 = tle_service.get_satrec(primary_norad_id)
        sat2 = tle_service.get_satrec(secondary_norad_id)

        if not sat1 or not sat2:
            raise NotFoundError("Uydular bulunamadı")

        # Burning earlier gives more along-track drift per unit delta-v.
        burn_time = tca - timedelta(seconds=3600)

        proposal = find_minimal_dv(
            satrec_target=sat2,
            satrec_our=sat1,
            burn_time=burn_time,
            tca_time=tca,
            propagate_func=propagate_satrec_single,
            target_miss_km=target_miss_km,
            dv_bound_km_s=0.002,  # Per-axis budget of 2 m/s.
            penalty_lambda=100000.0,  # Reaching the miss distance outweighs fuel savings.
            verbose=False
        )

        return {
            "success": proposal.success,
            "burn_time": proposal.burn_time.isoformat(),
            "tca_original": tca.isoformat(),
            "predicted_miss_km": proposal.predicted_miss_km,
            "dv_vector_m_s": (proposal.dv_km_s * 1000).tolist(),
            "dv_magnitude_m_s": proposal.dv_mag_m_s,
            "message": proposal.message
        }


maneuver_service = ManeuverService()
