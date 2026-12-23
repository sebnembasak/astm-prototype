"""Failures of the orbital computations."""


class InvalidTleError(ValueError):
    """The TLE lines do not describe a usable orbit."""


class PropagationError(RuntimeError):
    """SGP4 cannot compute a state for the requested time, e.g. because the object has decayed."""
