"""Satellite purpose classifier and its versioned model file."""

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import StratifiedGroupKFold

from backend import __version__
from ingest.gcat import OTHER_PURPOSE
from processing.object_type import satellite_family
from processing.orbital_elements import EARTH_RADIUS_KM, semi_major_axis_km
from processing.timeutil import utc_now

logger = logging.getLogger(__name__)

FORMAT_VERSION = 2
ORBIT_FEATURES = ["inclination_deg", "eccentricity", "period_min", "perigee_km", "apogee_km"]
MIN_PERIOD_MIN = 84.4  # Orbital period at the Earth's surface.
MIN_CLASS_SIZE = 20
CV_FOLDS = 5
RANDOM_STATE = 42


@dataclass(frozen=True)
class PurposeModel:
    """Trained classifier with the facts needed to reproduce and judge it."""
    classifier: RandomForestClassifier
    metadata: Dict[str, Any]

    def predict(self, features: List[List[float]]) -> List[tuple]:
        """Most likely purpose and its probability for each row of ``ORBIT_FEATURES``."""
        probabilities = self.classifier.predict_proba(np.array(features))
        best = probabilities.argmax(axis=1)
        return list(zip(self.classifier.classes_[best].tolist(), probabilities.max(axis=1).tolist()))


def _new_classifier() -> RandomForestClassifier:
    return RandomForestClassifier(n_estimators=200, min_samples_leaf=10, random_state=RANDOM_STATE, n_jobs=-1)


def _evaluate(x: np.ndarray, y: np.ndarray, families: np.ndarray, weights: np.ndarray) -> Dict[str, Any]:
    """Cross-validate with whole families held out.

    Satellites of one constellation share an orbit and a purpose, so a random
    split would only measure how well the model remembers Starlink. For the
    same reason every family counts once, whatever its size.
    """
    predicted = np.empty_like(y)
    folds = StratifiedGroupKFold(CV_FOLDS, shuffle=True, random_state=RANDOM_STATE)
    for train, test in folds.split(x, y, families):
        classifier = _new_classifier().fit(x[train], y[train], sample_weight=weights[train])
        predicted[test] = classifier.predict(x[test])

    classes = sorted(set(y))
    report = classification_report(y, predicted, sample_weight=weights, output_dict=True, zero_division=0)
    return {
        "accuracy": accuracy_score(y, predicted, sample_weight=weights),
        "baseline_accuracy": float(max(weights[y == label].sum() for label in classes) / weights.sum()),
        "f1_score": report["macro avg"]["f1-score"],
        "classes": classes,
        "confusion_matrix": confusion_matrix(y, predicted, labels=classes, sample_weight=weights).round(1).tolist(),
        "classification_report": report,
    }


def _training_data(registry: pd.DataFrame) -> pd.DataFrame:
    """Registered payloads with a usable orbit; altitudes are derived from the period, as they are for TLEs."""
    data = registry.dropna(subset=["inclination_deg", "eccentricity", "period_min"])
    data = data[(data["period_min"] > MIN_PERIOD_MIN) & data["eccentricity"].between(0, 1, inclusive="left")]
    semi_major = semi_major_axis_km(data["period_min"])
    return data.assign(
        family=data["name"].map(satellite_family),
        perigee_km=semi_major * (1 - data["eccentricity"]) - EARTH_RADIUS_KM,
        apogee_km=semi_major * (1 + data["eccentricity"]) - EARTH_RADIUS_KM,
    )


def train_purpose_model(registry: pd.DataFrame) -> PurposeModel:
    """Train on the payload registry and record how the model performs on unseen satellite families."""
    data = _training_data(registry)
    class_sizes = data["purpose"].map(data["purpose"].value_counts())
    x = data[ORBIT_FEATURES].to_numpy()
    y = data["purpose"].where(class_sizes >= MIN_CLASS_SIZE, OTHER_PURPOSE).to_numpy(dtype=object)
    families = data["family"].to_numpy(dtype=object)
    weights = 1.0 / data["family"].map(data["family"].value_counts()).to_numpy()

    metrics = _evaluate(x, y, families, weights)
    classifier = _new_classifier().fit(x, y, sample_weight=weights)
    metadata = {
        **metrics,
        "feature_importance": dict(zip(ORBIT_FEATURES, classifier.feature_importances_.tolist())),
        "sample_size": len(data),
        "family_count": int(data["family"].nunique()),
        "app_version": __version__,
        "timestamp": utc_now().isoformat(),
    }
    logger.info("Purpose model trained on %d satellites, accuracy %.3f", len(data), metrics["accuracy"])
    return PurposeModel(classifier, metadata)


def save_model(model: PurposeModel, path: Path) -> None:
    """Write the model and its metadata as one file, replacing the previous one atomically."""
    content = {
        "format_version": FORMAT_VERSION,
        "sklearn_version": sklearn.__version__,
        "classifier": model.classifier,
        "metadata": model.metadata,
    }
    temporary = path.with_suffix(".tmp")
    joblib.dump(content, temporary, compress=3)
    os.replace(temporary, path)


def load_model(path: Path) -> Optional[PurposeModel]:
    """Load the model, or return ``None`` if it is missing or was written by an incompatible version."""
    if not path.exists():
        return None
    try:
        content = joblib.load(path)
    except Exception:  # A damaged or incompatible pickle can raise almost any type.
        logger.exception("SSA model file could not be loaded")
        return None
    if not isinstance(content, dict) or content.get("format_version") != FORMAT_VERSION:
        logger.warning("SSA model file has an old format; train the model again")
        return None
    if content["sklearn_version"] != sklearn.__version__:
        logger.warning("SSA model was trained with scikit-learn %s; train it again", content["sklearn_version"])
        return None
    return PurposeModel(content["classifier"], content["metadata"])
