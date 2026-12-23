"""Composition root: the only place that creates services and connects them."""

from dataclasses import dataclass

from backend.config import Settings
from service.capacity_planning_service import CapacityPlanningService
from service.conjunction_service import ConjunctionService
from service.maintenance_service import MaintenanceService
from service.maneuver_detection_service import ManeuverDetectionService
from service.maneuver_service import ManeuverService
from service.propagation_service import PropagationService
from service.ssa_service import SSAService
from service.tle_service import TleService


@dataclass(frozen=True)
class Services:
    """Services of one application instance."""
    tle: TleService
    conjunction: ConjunctionService
    maneuver: ManeuverService
    maneuver_detection: ManeuverDetectionService
    propagation: PropagationService
    ssa: SSAService
    capacity_planning: CapacityPlanningService
    maintenance: MaintenanceService


def build_services(settings: Settings) -> Services:
    tle = TleService()
    return Services(
        tle=tle,
        conjunction=ConjunctionService(tle),
        maneuver=ManeuverService(tle),
        maneuver_detection=ManeuverDetectionService(),
        propagation=PropagationService(tle),
        ssa=SSAService(dataset_path=settings.ucs_database_path, model_path=settings.ssa_model_path),
        capacity_planning=CapacityPlanningService(tle),
        maintenance=MaintenanceService(tle),
    )
