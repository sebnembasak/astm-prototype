import logging
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from backend.models.db import connection
from backend.repositories import intelligence, satellites
from backend.repositories import registry as registry_repository
from ingest.gcat import fetch_registry
from processing.errors import InvalidTleError
from processing.object_type import object_type, satellite_family
from processing.orbital_elements import MeanElements
from processing.propagator import tle_to_satrec
from processing.timeutil import parse_utc, utc_now
from service.errors import ModelNotTrainedError, RegistryUnavailableError
from service.purpose_model import PurposeModel, load_model, save_model, train_purpose_model

logger = logging.getLogger(__name__)

ANOMALY_SHARE = 0.03
MAX_REGISTRY_AGE = timedelta(days=1)
# A family lends its purpose to new members when enough known ones agree on it.
MIN_FAMILY_SIZE = 5
MIN_FAMILY_AGREEMENT = 0.9

Purpose = Tuple[Optional[str], Optional[str], Optional[float]]  # Category, source and confidence.


class SSAService:
    """Space situational awareness: satellite purpose, orbit regime, unusual orbits and decay risk."""

    def __init__(self, model_path: Path):
        self._model_path = model_path
        self._model: Optional[PurposeModel] = None

    def _loaded_model(self) -> Optional[PurposeModel]:
        if self._model is None:
            self._model = load_model(self._model_path)
        return self._model

    def _registry(self, max_age: Optional[timedelta] = None) -> pd.DataFrame:
        """The stored payload registry, renewed first if it is missing or older than ``max_age``.

        Raises:
            RegistryUnavailableError: If there is no stored registry and GCAT cannot be read.
        """
        with connection() as conn:
            fetched_at = registry_repository.fetched_at(conn)
        if fetched_at is None or (max_age is not None and utc_now() - parse_utc(fetched_at) > max_age):
            try:
                payloads = fetch_registry()
            except (httpx.HTTPError, ValueError) as e:
                if fetched_at is None:
                    raise RegistryUnavailableError("The payload registry could not be downloaded") from e
                logger.warning("Keeping the payload registry of %s: %s", fetched_at, e)
            else:
                with connection() as conn:
                    registry_repository.replace_all(conn, payloads, utc_now().isoformat())
        with connection() as conn:
            return pd.DataFrame(registry_repository.list_all(conn))

    def train_model(self) -> float:
        """Train and store the purpose model; returns its accuracy on unseen satellite families.

        Raises:
            RegistryUnavailableError: If there is no payload registry to learn from.
        """
        model = train_purpose_model(self._registry(MAX_REGISTRY_AGE))
        save_model(model, self._model_path)
        with connection() as conn:
            intelligence.save_model_report(conn, model.metadata)
        self._model = model
        return model.metadata["accuracy"]

    def analyze_all_satellites(self) -> int:
        """Assess every catalogued object and store the results; returns the number processed.

        Raises:
            ModelNotTrainedError: If there is no usable model.
            RegistryUnavailableError: If there is no payload registry.
        """
        model = self._loaded_model()
        if model is None:
            raise ModelNotTrainedError("There is no usable purpose model")
        registry = self._registry()

        with connection() as conn:
            catalogue = satellites.list_all(conn)

        rows, elements, bstars = [], [], []
        for sat in catalogue:
            try:
                satrec = tle_to_satrec(sat["line1"], sat["line2"])
            except InvalidTleError as e:
                logger.warning("Skipped catalogue entry %s: %s", sat["norad_id"], e)
                continue
            rows.append(sat)
            elements.append(MeanElements.from_satrec(satrec))
            bstars.append(satrec.bstar)

        # Same order as ORBIT_FEATURES.
        features = [
            [e.inclination_deg, e.eccentricity, e.period_min, e.perigee_km, e.apogee_km] for e in elements
        ]
        countries = registry.dropna(subset=["country"]).set_index("norad_id")["country"].to_dict()
        predicted_at = utc_now().isoformat()
        assessments = [
            {
                "norad_id": sat["norad_id"],
                "category": category,
                "category_source": source,
                "confidence": confidence,
                "country": countries.get(sat["norad_id"]),
                "regime": element.regime,
                "is_anomaly": is_anomaly,
                "decay_risk": self._decay_risk(element.mean_altitude_km, bstar),
                "predicted_at": predicted_at,
            }
            for sat, element, bstar, is_anomaly, (category, source, confidence) in zip(
                rows, elements, bstars, self._unusual_orbits(features), self._purposes(rows, features, registry, model),
            )
        ]

        # The write lock is held only for this step, not during the analysis.
        with connection() as conn:
            intelligence.upsert_many(conn, assessments)

        logger.info("SSA analysis finished: %d of %d objects", len(assessments), len(catalogue))
        return len(assessments)

    @staticmethod
    def _purposes(
            rows: List[Dict[str, Any]], features: List[List[float]], registry: pd.DataFrame, model: PurposeModel,
    ) -> List[Purpose]:
        """Purpose of each object from the best available source.

        The registry comes first, then the purpose shared by the satellite's
        family. The model only judges the remaining payloads.
        """
        known = registry.set_index("norad_id")["purpose"].to_dict()
        families = registry["name"].map(satellite_family)
        shares = registry["purpose"].groupby(families).value_counts(normalize=True)
        sizes = families.value_counts()
        by_family = {
            family: (purpose, share) for (family, purpose), share in shares.items()
            if share >= MIN_FAMILY_AGREEMENT and sizes[family] >= MIN_FAMILY_SIZE
        }

        purposes: List[Optional[Purpose]] = []
        for sat in rows:
            kind = object_type(sat["sat_name"])
            if sat["norad_id"] in known:
                purposes.append((known[sat["norad_id"]], "REGISTRY", None))
            elif kind != "PAYLOAD":
                purposes.append((None, kind, None))
            elif shared := by_family.get(satellite_family(sat["sat_name"])):
                purposes.append((shared[0], "FAMILY", float(shared[1])))
            else:
                purposes.append(None)

        # One batch: predicting row by row is hundreds of times slower.
        open_indices = [i for i, purpose in enumerate(purposes) if purpose is None]
        if open_indices:
            predictions = model.predict([features[i] for i in open_indices])
            for i, (category, confidence) in zip(open_indices, predictions):
                purposes[i] = (category, "MODEL", confidence)
        return purposes

    @staticmethod
    def _unusual_orbits(features: List[List[float]]) -> List[int]:
        """Flag the orbits that stand out most from the current catalogue."""
        if not features:
            return []
        forest = IsolationForest(contamination=ANOMALY_SHARE, random_state=42)
        return (forest.fit_predict(np.array(features)) == -1).astype(int).tolist()

    @staticmethod
    def _decay_risk(altitude_km: float, bstar: float) -> str:
        if altitude_km < 350 and bstar > 0.0005:
            return "YÜKSEK"
        if altitude_km < 400:
            return "ORTA"
        return "DÜŞÜK"

    def get_metrics(self) -> Optional[Dict[str, Any]]:
        """Return how the last trained model performed, or ``None`` before the first training."""
        with connection() as conn:
            return intelligence.get_model_report(conn)

    def list_results(
            self, limit: int, offset: int, query: Optional[str] = None, regime: Optional[str] = None,
            purpose: Optional[str] = None, anomalies_only: bool = False,
    ) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of the stored assessments that match every given filter, ordered by name."""
        with connection() as conn:
            return intelligence.list_page(conn, limit, offset, query, regime, purpose, anomalies_only)

    def get_prediction(self, norad_id: int) -> Optional[Dict[str, Any]]:
        """Return the stored assessment of a satellite, if any."""
        with connection() as conn:
            return intelligence.get(conn, norad_id)

    def get_status(self) -> Dict[str, Any]:
        """Return how much of the catalogue is assessed and a summary of the assessments."""
        with connection() as conn:
            return {
                "pending": intelligence.count_unclassified(conn),
                "total": satellites.count(conn),
                "purposes": intelligence.count_purposes(conn),
                "anomalies": intelligence.count_anomalies(conn),
            }

    def get_regime_heatmap_data(self) -> List[Dict[str, Any]]:
        """Return the inclination, mean altitude and orbit regime of every catalogued object."""
        with connection() as conn:
            catalogue = satellites.list_all(conn)

        points = []
        for sat in catalogue:
            try:
                elements = MeanElements.from_satrec(tle_to_satrec(sat["line1"], sat["line2"]))
            except InvalidTleError:
                continue
            points.append({
                "x": round(elements.inclination_deg, 1),
                "y": round(elements.mean_altitude_km, -1),
                "regime": elements.regime,
            })
        return points
