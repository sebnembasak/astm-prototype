"""Expected failures of the service layer; messages are shown to the user."""


class ServiceError(Exception):
    """Base class of expected service failures."""


class NotFoundError(ServiceError):
    """A requested catalogue entry does not exist."""


class UnknownStationError(ServiceError):
    """A ground station name matches neither the database nor the candidate list."""


class EmptyCatalogueError(ServiceError):
    """The operation needs satellites but the catalogue has none."""


class ManeuverNotPossibleError(ServiceError):
    """No avoidance maneuver can be planned for the encounter."""


class OutdatedAlertError(ServiceError):
    """The orbits changed after the alert was computed."""


class SSANotReadyError(ServiceError):
    """The SSA training data or trained model is not available."""
