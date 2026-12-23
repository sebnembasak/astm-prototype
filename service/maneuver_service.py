from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Dict

from sgp4.api import Satrec

from planner.optimizer import MIN_BURN_LEAD_S, plan_avoidance_burn
from processing.conjunction import FORMATION_REL_VELOCITY_KM_S
from processing.propagator import propagate
from processing.timeutil import as_utc, utc_now
from service.errors import FormationFlightError, SatelliteNotFoundError, TooLateToManeuverError
from service.tle_service import TleService

# Time needed to prepare and upload the burn.
PREPARATION_TIME = timedelta(minutes=10)
MAX_DV_M_S = 2.0


class ManeuverOutcome(Enum):
    NOT_NEEDED = "not_needed"
    PLANNED = "planned"
    EXCEEDS_LIMIT = "exceeds_limit"


class ManeuverService:
    """Collision-avoidance maneuver planning for a conjunction pair."""

    def __init__(self, tle: TleService):
        self._tle = tle

    def calculate_avoidance_maneuver(self,
                                     primary_norad_id: int,
                                     secondary_norad_id: int,
                                     tca: datetime,
                                     target_miss_km: float) -> Dict[str, Any]:
        """Plan the smallest burn that makes the encounter safe.

        Args:
            primary_norad_id: Satellite performing the maneuver.
            secondary_norad_id: Conjunction counterpart (debris or satellite).
            tca: Time of closest approach; a naive value is taken as UTC.
            target_miss_km: Required miss distance.

        Raises:
            SatelliteNotFoundError: If either satellite does not exist.
            TooLateToManeuverError: If there is no time left to burn.
            FormationFlightError: If the pair is not a fast encounter.
        """
        tca = as_utc(tca)
        sat1, sat2 = self._satrec(primary_norad_id), self._satrec(secondary_norad_id)

        earliest_burn = utc_now() + PREPARATION_TIME
        if earliest_burn + timedelta(seconds=MIN_BURN_LEAD_S) > tca:
            raise TooLateToManeuverError(f"The encounter at {tca.isoformat()} is too close or past")
        rel_velocity = propagate(sat2, tca)[1] - propagate(sat1, tca)[1]
        if rel_velocity @ rel_velocity < FORMATION_REL_VELOCITY_KM_S ** 2:
            raise FormationFlightError("The objects fly in formation")

        proposal = plan_avoidance_burn(sat1, sat2, tca, earliest_burn, propagate, target_miss_km)

        dv_m_s = proposal.dv_km_s * 1000
        if dv_m_s == 0:
            outcome = ManeuverOutcome.NOT_NEEDED
        elif dv_m_s <= MAX_DV_M_S:
            outcome = ManeuverOutcome.PLANNED
        else:
            outcome = ManeuverOutcome.EXCEEDS_LIMIT

        radial, along_track, cross_track = (proposal.dv_rtn_km_s * 1000).tolist()
        return {
            "outcome": outcome,
            "burn_time": proposal.burn_time.isoformat() if dv_m_s else None,
            "tca_original": tca.isoformat(),
            "tca_predicted": proposal.tca.isoformat(),
            "predicted_miss_km": proposal.miss_distance_km,
            "dv_magnitude_m_s": dv_m_s,
            "dv_rtn_m_s": {"radial": radial, "along_track": along_track, "cross_track": cross_track},
            "probability_before": proposal.probability_before,
            "probability_after": proposal.probability_after,
        }

    def _satrec(self, norad_id: int) -> Satrec:
        satrec = self._tle.get_satrec(norad_id)
        if satrec is None:
            raise SatelliteNotFoundError(norad_id)
        return satrec
