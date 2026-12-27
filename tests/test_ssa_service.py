import random

import pandas as pd
import pytest

from backend.models.db import connection
from backend.repositories import registry
from ingest.gcat import RegisteredPayload
from ingest.tle_fetcher import save_tles
from processing.object_type import object_type, satellite_family
from processing.orbital_elements import MeanElements
from processing.timeutil import utc_now
from service.errors import ModelNotTrainedError
from service.purpose_model import save_model, train_purpose_model
from service.ssa_service import SSAService
from tests.tle_samples import GOES_16, ISS, with_elements, with_norad_id

# Purpose: (inclination deg, eccentricity, period min)
ORBITS = {
    "Communications": (0.1, 0.0002, 1436.1),
    "Earth Observation": (97.5, 0.0012, 97.0),
    "Technology": (51.6, 0.0008, 91.0),
    "Navigation": (55.0, 0.0090, 718.0),
}
FAMILIES_PER_PURPOSE = 6
FAMILY_SIZE = 6


def _registry():
    rng = random.Random(42)
    payloads = []
    for purpose, (inclination, eccentricity, period) in ORBITS.items():
        for family in range(FAMILIES_PER_PURPOSE):
            for number in range(FAMILY_SIZE):
                payloads.append(RegisteredPayload(
                    len(payloads) + 1, f"{purpose[:4]}{'ABCDEFGH'[family]}-{number}", purpose, "US",
                    inclination + rng.uniform(0, 0.5), eccentricity * rng.uniform(0.9, 1.1),
                    period * rng.uniform(0.995, 1.005),
                ))
    payloads.append(RegisteredPayload(2000, "Impossible", "Earth Observation", "US", 97.5, 0.001, 60.0))
    payloads.append(RegisteredPayload(25544, "ISS", "Spaceship", "I-ISS", 51.6, 0.0005, 92.9))
    return payloads


@pytest.fixture(scope="module")
def trained():
    return train_purpose_model(pd.DataFrame(_registry()))


@pytest.fixture
def service(trained, temp_db, tmp_path):
    """Service with a stored registry and a model trained on it."""
    save_model(trained, tmp_path / "model.joblib")
    with connection() as conn:
        registry.replace_all(conn, _registry(), utc_now().isoformat())
    return SSAService(tmp_path / "model.joblib")


def test_model_is_judged_on_unseen_families(trained):
    metrics = trained.metadata

    assert metrics["accuracy"] > 0.9 > metrics["baseline_accuracy"]
    assert metrics["sample_size"] == len(ORBITS) * FAMILIES_PER_PURPOSE * FAMILY_SIZE + 1
    assert metrics["family_count"] == len(ORBITS) * FAMILIES_PER_PURPOSE + 1


def test_unusable_model_file_asks_for_training(temp_db, tmp_path):
    damaged = tmp_path / "damaged.joblib"
    damaged.write_bytes(b"not a model")
    service = SSAService(damaged)

    with pytest.raises(ModelNotTrainedError):
        service.analyze_all_satellites()


def test_purpose_comes_from_the_best_available_source(service):
    save_tles([
        ISS,
        GOES_16,
        with_norad_id(ISS, 90001, "NAVIA-99"),
        with_norad_id(ISS, 90002, "CZ-4C R/B"),
        with_elements(with_norad_id(ISS, 90003, "2026-001A"), bstar="90000-3", mean_motion=15.95),
    ])

    assert service.analyze_all_satellites() == 5

    items, _ = service.list_results(10, 0)
    results = {item["norad_id"]: item for item in items}
    purposes = {norad_id: (item["category"], item["category_source"]) for norad_id, item in results.items()}
    assert purposes == {
        25544: ("Spaceship", "REGISTRY"),
        41866: ("Communications", "MODEL"),
        90001: ("Navigation", "FAMILY"),
        90002: (None, "ROCKET_BODY"),
        90003: (None, "UNIDENTIFIED"),
    }
    assert results[25544]["country"] == "I-ISS"
    assert results[41866]["country"] is None
    assert results[41866]["decay_risk"] == "DÜŞÜK"
    assert results[90003]["decay_risk"] == "YÜKSEK"
    status = service.get_status()
    assert (status["pending"], status["total"], sum(status["purposes"].values())) == (0, 5, 5)
    assert service.list_results(10, 0, purpose="ROCKET_BODY", regime="VLEO")[1] == 1


@pytest.mark.parametrize("period_min, eccentricity, regime", [
    (91.0, 0.001, "VLEO"),
    (97.0, 0.001, "LEO"),
    (718.0, 0.01, "MEO"),
    (1450.0, 0.0002, "GEO"),
    (718.0, 0.7, "HEO"),
    (2880.0, 0.01, "OTHER"),
])
def test_orbit_regime_follows_physical_limits(period_min, eccentricity, regime):
    assert MeanElements(50.0, eccentricity, period_min).regime == regime


@pytest.mark.parametrize("name, kind, family", [
    ("STARLINK-1007", "PAYLOAD", "STARLINK"),
    ("CENTAURI-1", "PAYLOAD", "CENTAURI"),
    ("ATLAS CENTAUR 2", "ROCKET_BODY", "ATLAS"),
    ("COSMOS 2251 DEB", "DEBRIS", "COSMOS"),
    ("GUOWANG OBJECT A", "UNIDENTIFIED", "GUOWANG"),
])
def test_catalogue_names_reveal_type_and_family(name, kind, family):
    assert (object_type(name), satellite_family(name)) == (kind, family)
