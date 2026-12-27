"""Expected failures of the service layer. The API decides what the user reads."""


class ServiceError(Exception):
    """Base class of expected service failures."""


class SatelliteNotFoundError(ServiceError):
    """The catalogue has no satellite with this NORAD id."""

    def __init__(self, norad_id: int):
        super().__init__(f"No satellite with NORAD id {norad_id}")
        self.norad_id = norad_id


class AlertNotFoundError(ServiceError):
    """The conjunction alert does not exist, or a newer screening replaced it."""


class ManeuverEventNotFoundError(ServiceError):
    """The detected maneuver does not exist, or a newer scan replaced it."""


class OutdatedAlertError(ServiceError):
    """The orbits changed after the alert was computed."""


class UnknownStationError(ServiceError):
    """A ground station name matches neither the database nor the candidate list."""

    def __init__(self, name: str):
        super().__init__(f"No ground station named {name!r}")
        self.name = name


class EmptyCatalogueError(ServiceError):
    """The operation needs satellites but the catalogue has none."""


class NoReferenceSatelliteError(ServiceError):
    """No catalogued satellite is close to the reference orbit."""


class StaleCatalogueError(ServiceError):
    """Too few TLEs are recent enough to be screened."""

    def __init__(self, stale_count: int, max_age_days: int):
        super().__init__(f"{stale_count} TLEs are older than {max_age_days} days")
        self.stale_count = stale_count
        self.max_age_days = max_age_days


class TooLateToManeuverError(ServiceError):
    """The encounter is in the past or too close to prepare a burn."""


class FormationFlightError(ServiceError):
    """The objects move together, so there is no single encounter to avoid."""


class RegistryUnavailableError(ServiceError):
    """There is no stored payload registry and it cannot be downloaded."""


class ModelNotTrainedError(ServiceError):
    """There is no usable purpose model yet."""
