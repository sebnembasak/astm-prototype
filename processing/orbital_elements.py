"""Mean orbital elements of a TLE and the two-body relations derived from them."""

import math
from dataclasses import dataclass
from typing import Literal

from sgp4.api import Satrec

EARTH_MU_KM3_S2 = 398600.4418
EARTH_RADIUS_KM = 6378.137  # WGS84 equatorial radius

OrbitRegime = Literal["VLEO", "LEO", "MEO", "GEO", "HEO", "OTHER"]

HEO_MIN_ECCENTRICITY = 0.25
VLEO_MAX_ALTITUDE_KM = 450.0
LEO_MAX_ALTITUDE_KM = 2000.0
SIDEREAL_DAY_MIN = 1436.07
GEO_PERIOD_TOLERANCE_MIN = 60.0  # Includes graveyard orbits and drifting satellites.


def semi_major_axis_km(period_min):
    """Semi-major axis from the orbital period by Kepler's third law; accepts scalars and arrays."""
    mean_motion_rad_s = 2 * math.pi / (period_min * 60.0)
    return (EARTH_MU_KM3_S2 / mean_motion_rad_s ** 2) ** (1.0 / 3.0)


@dataclass(frozen=True)
class MeanElements:
    """Mean elements at the TLE epoch.

    They do not depend on orbital phase, so TLEs with different epochs can be
    compared directly. Altitudes are measured from the equatorial radius.
    """
    inclination_deg: float
    eccentricity: float
    period_min: float

    @classmethod
    def from_satrec(cls, satrec: Satrec) -> "MeanElements":
        return cls(
            inclination_deg=math.degrees(satrec.inclo),
            eccentricity=satrec.ecco,
            period_min=2 * math.pi / satrec.no_kozai,
        )

    @property
    def semi_major_axis_km(self) -> float:
        return semi_major_axis_km(self.period_min)

    @property
    def mean_altitude_km(self) -> float:
        return self.semi_major_axis_km - EARTH_RADIUS_KM

    @property
    def perigee_km(self) -> float:
        return self.semi_major_axis_km * (1 - self.eccentricity) - EARTH_RADIUS_KM

    @property
    def apogee_km(self) -> float:
        return self.semi_major_axis_km * (1 + self.eccentricity) - EARTH_RADIUS_KM

    @property
    def regime(self) -> OrbitRegime:
        """Orbit regime by eccentricity, period and mean altitude; GEO includes inclined geosynchronous orbits."""
        if self.eccentricity >= HEO_MIN_ECCENTRICITY:
            return "HEO"
        if abs(self.period_min - SIDEREAL_DAY_MIN) <= GEO_PERIOD_TOLERANCE_MIN:
            return "GEO"
        if self.mean_altitude_km < VLEO_MAX_ALTITUDE_KM:
            return "VLEO"
        if self.mean_altitude_km < LEO_MAX_ALTITUDE_KM:
            return "LEO"
        return "MEO" if self.period_min < SIDEREAL_DAY_MIN else "OTHER"
