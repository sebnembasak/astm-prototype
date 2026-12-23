import csv
import random
import shutil

import joblib
import pandas as pd
import pytest

from backend.config import get_settings
from backend.models.db import connection
from ingest.tle_fetcher import save_tles
from service.ssa_service import SSAService
from tests.tle_samples import GOES_16, ISS, with_elements, with_norad_id

SAMPLES_PER_PURPOSE = 40
# Purpose: (inclination deg, eccentricity, period min)
ORBITS = {
    "Communications": (0.1, 0.0002, 1436.1),
    "Earth Observation": (97.5, 0.0012, 97.0),
    "Technology Development": (51.6, 0.0008, 91.0),
    "Navigation": (55.0, 0.0090, 718.0),
    "Space Science": (63.4, 0.7200, 717.0),
}
REENTERING = with_elements(
    with_norad_id(ISS, 90001, "REENTERING"), bstar="90000-3", mean_motion=15.95,
)


def _write_ucs_dataset(path):
    rng = random.Random(42)
    rows = []
    for purpose, (inclination, eccentricity, period) in ORBITS.items():
        for _ in range(SAMPLES_PER_PURPOSE):
            rows.append([
                purpose, inclination + rng.uniform(0, 0.5), eccentricity * rng.uniform(0.9, 1.1),
                period * rng.uniform(0.995, 1.005), "USA", len(rows) + 1,
            ])
    rows += [["Rare Purpose", 28.5, 0.001, 100.0 + i, "USA", 1000 + i] for i in range(5)]
    rows.append(["Earth Observation", 97.5, 0.001, 60.0, "USA", 2000])  # Below any stable orbit.
    rows.append(["Technology Development", 51.6, 0.0005, 92.9, "Multinational", 25544])

    with open(path, "w", newline="", encoding="latin-1") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([
            "Purpose", "Inclination (degrees)", "Eccentricity", "Period (minutes)",
            "Country of Operator/Owner", "NORAD Number",
        ])
        for row in rows:
            # The original dataset uses decimal commas.
            writer.writerow([str(v).replace(".", ",") if isinstance(v, float) else v for v in row])


@pytest.fixture(scope="module")
def trained_data_dir(tmp_path_factory):
    """Data directory holding a synthetic dataset and the models trained on it."""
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


def _regime(service, satellite_name):
    items, _ = service.list_results(10, 0)
    return next(item["regime_label"] for item in items if item["sat_name"] == satellite_name).split(" ")[0]


def test_training_and_analysis_compute_the_same_features():
    features, _ = SSAService._orbit_features(ISS[1], ISS[2])
    inclination, eccentricity, period, perigee, apogee = features
    dataset = pd.DataFrame([{
        "Purpose": "Any", "Inclination (degrees)": inclination,
        "Eccentricity": eccentricity, "Period (minutes)": period,
    }])

    df, names = SSAService()._preprocess(dataset)

    assert df[names].iloc[0].tolist() == pytest.approx(features, rel=1e-6)
    assert apogee - perigee == pytest.approx(2 * eccentricity * 6797, rel=0.01)


def test_training_reports_metrics(service):
    metrics = service.get_metrics()

    assert metrics["accuracy"] > 0.9
    assert metrics["calibration_applied"] is True
    # The five rare rows are merged into one class; the impossible orbit is dropped.
    assert metrics["classes"] == sorted([*ORBITS, "Other"])
    assert metrics["sample_size"] == len(ORBITS) * SAMPLES_PER_PURPOSE + 5 + 1


def test_each_cluster_maps_to_a_distinct_regime(service):
    assert service.ensure_models_loaded()

    assert sorted(service.regime_map) == [0, 1, 2, 3, 4]
    assert len({regime["name"] for regime in service.regime_map.values()}) == 5


def test_analysis_classifies_the_catalogue(service):
    save_tles([ISS, GOES_16, REENTERING])
    assert service.get_pending_classification_count() == {"pending": 3, "total": 3}

    assert service.analyze_all_satellites() == 3

    assert service.get_pending_classification_count() == {"pending": 0, "total": 3}
    assert service.get_prediction(25544)["category"] == "Technology Development"
    assert service.get_prediction(41866)["category"] == "Communications"
    assert _regime(service, "GOES 16") == "GEO"
    items, total = service.list_results(10, 0)
    results = {item["sat_name"]: item for item in items}
    assert total == 3
    assert results["ISS (ZARYA)"]["predicted_country"] == "Multinational"
    assert results["GOES 16"]["predicted_country"] == "Bilinmiyor"
    assert results["GOES 16"]["decay_risk"] == "DÜŞÜK"
    assert results["REENTERING"]["decay_risk"] == "YÜKSEK"


def test_repeated_analysis_updates_predictions(service):
    save_tles([ISS])

    service.analyze_all_satellites()
    service.analyze_all_satellites()

    assert service.list_results(10, 0)[1] == 1


def test_analysis_skips_malformed_tles(service, caplog):
    save_tles([ISS])
    with connection() as conn:
        conn.execute("INSERT INTO raw_tles (norad_id, sat_name, line1, line2) VALUES (1, 'BROKEN', 'x', 'x')")

    assert service.analyze_all_satellites() == 1
    assert "Skipped catalogue entry 1" in caplog.text


def test_regime_heatmap_uses_the_catalogued_orbit(service):
    save_tles([ISS])
    service.analyze_all_satellites()

    (point,) = service.get_regime_heatmap_data()

    assert (point["x"], point["y"]) == (51.6, pytest.approx(420, abs=10))
    assert point["cluster_id"] == service.get_prediction(25544)["cluster_id"]


def test_model_file_without_regime_map_is_supported(service):
    path = get_settings().ssa_model_path
    *models, regime_map = joblib.load(path)
    joblib.dump(tuple(models), path)

    assert service.ensure_models_loaded()
    assert service.regime_map == regime_map


@pytest.mark.parametrize("altitude_km, bstar, risk", [
    (300, 0.001, "YÜKSEK"),
    (300, 0.0001, "ORTA"),
    (399, 0.001, "ORTA"),
    (400, 0.001, "DÜŞÜK"),
])
def test_decay_risk_depends_on_altitude_and_drag(service, altitude_km, bstar, risk):
    service.ensure_models_loaded()

    assert service._classify([51.6, 0.0005, 91.0, altitude_km, altitude_km], bstar)["decay_risk"] == risk
