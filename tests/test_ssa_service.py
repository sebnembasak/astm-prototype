import csv
import random
import shutil

import pytest

from backend.config import get_settings
from ingest.tle_fetcher import save_tles
from processing.object_type import object_type, satellite_family
from processing.orbital_elements import MeanElements
from service.errors import SSANotReadyError
from service.ssa_service import SSAService
from tests.tle_samples import GOES_16, ISS, with_elements, with_norad_id

# Purpose: (inclination deg, eccentricity, period min)
ORBITS = {
    "Communications": (0.1, 0.0002, 1436.1),
    "Earth Observation": (97.5, 0.0012, 97.0),
    "Technology Development": (51.6, 0.0008, 91.0),
    "Navigation": (55.0, 0.0090, 718.0),
}
FAMILIES_PER_PURPOSE = 6
FAMILY_SIZE = 6


def _write_ucs_dataset(path):
    rng = random.Random(42)
    rows = []
    for purpose, (inclination, eccentricity, period) in ORBITS.items():
        for family in range(FAMILIES_PER_PURPOSE):
            for number in range(FAMILY_SIZE):
                name = f"{purpose[:4]}{'ABCDEFGH'[family]}-{number}"
                rows.append([
                    name, purpose, inclination + rng.uniform(0, 0.5), eccentricity * rng.uniform(0.9, 1.1),
                    period * rng.uniform(0.995, 1.005), "USA", len(rows) + 1,
                ])
    rows.append(["Impossible", "Earth Observation", 97.5, 0.001, 60.0, "USA", 2000])
    rows.append(["ISS", "Space Science/Educational", 51.6, 0.0005, 92.9, "Multinational", 25544])

    with open(path, "w", newline="", encoding="latin-1") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([
            "Name of Satellite, Alternate Names", "Purpose", "Inclination (degrees)", "Eccentricity",
            "Period (minutes)", "Country of Operator/Owner", "NORAD Number",
        ])
        for row in rows:
            # The original dataset uses decimal commas.
            writer.writerow([str(v).replace(".", ",") if isinstance(v, float) else v for v in row])


@pytest.fixture(scope="module")
def trained_data_dir(tmp_path_factory):
    """Data directory holding a synthetic dataset and the model trained on it."""
    data_dir = tmp_path_factory.mktemp("ssa")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ASTM_DATA_DIR", str(data_dir))
        get_settings.cache_clear()
        _write_ucs_dataset(get_settings().ucs_database_path)
        SSAService().train_model()
    get_settings.cache_clear()
    return data_dir


@pytest.fixture
def service(trained_data_dir, isolated_settings, temp_db):
    shutil.copytree(trained_data_dir, get_settings().data_dir, dirs_exist_ok=True)
    return SSAService()


def test_model_is_judged_on_unseen_families(service):
    metrics = service.get_metrics()

    assert metrics["accuracy"] > 0.9 > metrics["baseline_accuracy"]
    assert metrics["sample_size"] == len(ORBITS) * FAMILIES_PER_PURPOSE * FAMILY_SIZE + 1
    assert metrics["family_count"] == len(ORBITS) * FAMILIES_PER_PURPOSE + 1
    assert len(metrics["dataset_sha256"]) == 64


def test_unusable_model_file_asks_for_training(service):
    get_settings().ssa_model_path.write_bytes(b"not a model")

    assert service.get_metrics() is None
    with pytest.raises(SSANotReadyError):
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
        25544: ("Space Science", "REGISTRY"),
        41866: ("Communications", "MODEL"),
        90001: ("Navigation", "FAMILY"),
        90002: (None, "ROCKET_BODY"),
        90003: (None, "UNIDENTIFIED"),
    }
    assert results[25544]["country"] == "Multinational"
    assert results[41866]["country"] is None
    assert results[41866]["decay_risk"] == "DÜŞÜK"
    assert results[90003]["decay_risk"] == "YÜKSEK"
    assert service.get_pending_classification_count() == {"pending": 0, "total": 5}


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
