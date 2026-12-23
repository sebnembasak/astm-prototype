"""Failures of the orbital computations."""

from datetime import datetime


class InvalidTleError(ValueError):
    """The TLE lines do not describe a usable orbit."""


class PropagationError(RuntimeError):
    """SGP4 cannot compute a state for the requested time, e.g. because the object has decayed."""

    def __init__(self, time_utc: datetime, sgp4_code: int):
        super().__init__(f"SGP4 error {sgp4_code} at {time_utc.isoformat()}")
        self.time_utc = time_utc
        self.sgp4_code = sgp4_code
