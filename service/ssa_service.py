import pandas as pd
import numpy as np
import json
import logging
import sqlite3
import joblib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.mixture import GaussianMixture
from sklearn.neighbors import LocalOutlierFactor
from sklearn.calibration import CalibratedClassifierCV
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score, confusion_matrix, classification_report
from backend.config import get_settings
from backend.models.db import get_conn
from processing.errors import InvalidTleError
from processing.propagator import tle_to_satrec
from service.errors import SSANotReadyError

logger = logging.getLogger(__name__)


class SSAService:
    """Space situational awareness: purpose classification, regime clustering and anomaly detection."""

    def __init__(self):
        self.model = None
        self.cluster_model = None
        self.iso_forest = None
        self.lof = None
        self.label_encoder = LabelEncoder()
        self.scaler = StandardScaler()

        self.REGIME_STYLES = {
            "VLEO": {"name": "VLEO - Çok Alçak Yörünge", "color": "#ff0055", "icon": "fa-meteor"},
            "LEO": {"name": "LEO - Alçak Yörünge", "color": "#00f3ff", "icon": "fa-layer-group"},
            "MEO": {"name": "MEO - Orta Yörünge (Navigasyon)", "color": "#ffae00", "icon": "fa-satellite-dish"},
            "GEO": {"name": "GEO - Yer Sabit (Haberleşme Kuşağı)", "color": "#bc13fe", "icon": "fa-broadcast-tower"},
            "HEO": {"name": "HEO - Yüksek Eliptik (Stratejik)", "color": "#0aff60", "icon": "fa-shield-alt"},
        }

        self.REGIME_ANCHORS = {
            "VLEO": (350, 0.001),
            "LEO": (700, 0.001),
            "MEO": (20200, 0.01),
            "GEO": (35786, 0.0005),
            "HEO": (26000, 0.72),
        }
        self.regime_map = {}

    def _build_regime_map(self, cluster_model):
        """Assign each mixture component to exactly one orbit regime via the Hungarian algorithm.

        Component means are expected in the ``train_model`` feature order:
        inclination, eccentricity, period, perigee, apogee.
        """
        from scipy.optimize import linear_sum_assignment

        centers = self.scaler.inverse_transform(cluster_model.means_)
        regime_keys = list(self.REGIME_STYLES.keys())
        n_clusters = len(centers)

        cost = np.zeros((n_clusters, len(regime_keys)))
        for i, center in enumerate(centers):
            _, ecc_c, _, perigee_c, apogee_c = center
            alt_c = max((perigee_c + apogee_c) / 2, 1.0)
            for j, key in enumerate(regime_keys):
                alt_a, ecc_a = self.REGIME_ANCHORS[key]
                d_alt = np.log10(alt_c) - np.log10(max(alt_a, 1.0))
                # HEO mean altitude overlaps MEO; eccentricity is the discriminator, hence the weight.
                d_ecc = (ecc_c - ecc_a) * 5
                cost[i, j] = d_alt ** 2 + d_ecc ** 2

        row_idx, col_idx = linear_sum_assignment(cost)
        regime_map = {}
        for cid, ridx in zip(row_idx, col_idx):
            style = self.REGIME_STYLES[regime_keys[ridx]]
            regime_map[int(cid)] = dict(style)
        return regime_map

    def _preprocess(self, df):
        """Build the feature matrix from the raw UCS CSV; perigee/apogee are derived from period and eccentricity."""
        mapping = {
            'Purpose': 'Purpose',
            'Inclination (degrees)': 'Inclination',
            'Eccentricity': 'Eccentricity',
            'Period (minutes)': 'Period_minutes',
            'Perigee (km)': 'Perigee',
            'Apogee (km)': 'Apogee'
        }
        df = df.rename(columns=mapping)

        for col in ['Inclination', 'Eccentricity', 'Period_minutes']:
            df[col] = (df[col].astype(str)
                       .str.replace(',', '.', regex=False)
                       .str.replace('"', '', regex=False))
            df[col] = pd.to_numeric(df[col], errors='coerce')

        df = df[['Purpose', 'Inclination', 'Eccentricity', 'Period_minutes']].dropna()
        df = df[df['Period_minutes'] > 84.4]
        df = df[df['Eccentricity'] < 1]

        mu, Re = 398600.4418, 6378.137
        semi_major = (mu * (df['Period_minutes'] * 60 / (2 * np.pi)) ** 2) ** (1 / 3)
        df['Perigee'] = semi_major * (1 - df['Eccentricity']) - Re
        df['Apogee'] = semi_major * (1 + df['Eccentricity']) - Re

        features = ['Inclination', 'Eccentricity', 'Period_minutes', 'Perigee', 'Apogee']
        df = df.dropna(subset=features)
        return df, features

    def _compute_class_weights(self, y, label_encoder):
        """Inverse square-root class frequency weights, normalised to a mean of 1."""
        counts = np.bincount(y)
        weights = 1.0 / np.sqrt(np.maximum(counts, 1))
        weights = weights / weights.sum() * len(weights)
        return {i: w for i, w in enumerate(weights)}

    def _consolidate_rare_purposes(self, df, min_samples=10):
        """Merge purposes with fewer than ``min_samples`` rows into ``Other``."""
        counts = df['Purpose'].value_counts()
        rare = counts[counts < min_samples].index
        df = df.copy()
        df['Purpose'] = df['Purpose'].apply(lambda p: 'Other' if p in rare else p)
        return df

    def train_model(self):
        """Train the purpose classifier, regime mixture model and anomaly detectors on the UCS dataset.

        Dataset: https://www.kaggle.com/datasets/mexwell/ucs-satellite-database/data

        Returns:
            Human-readable status message.

        Raises:
            SSANotReadyError: If the dataset is missing.
        """
        if not get_settings().ucs_database_path.exists():
            raise SSANotReadyError("UCS veri seti bulunamadı.")

        df_raw = pd.read_csv(
            get_settings().ucs_database_path, sep=';', on_bad_lines='skip',
            low_memory=False, encoding='latin-1'
        )
        df_raw.columns = [c.strip() for c in df_raw.columns]

        df, features = self._preprocess(df_raw)

        df = self._consolidate_rare_purposes(df, min_samples=10)

        # Calibration needs at least two samples per class.
        df = df[df.groupby('Purpose')['Purpose'].transform('count') > 1]

        X = df[features]
        y = self.label_encoder.fit_transform(df['Purpose'].astype(str))

        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=y
        )

        class_weights = self._compute_class_weights(y_train, self.label_encoder)

        best_model = RandomForestClassifier(
            n_estimators=300,
            class_weight=class_weights,
            max_features='sqrt',
            min_samples_leaf=3,
            random_state=42
        )
        best_model.fit(X_train, y_train)

        def _roc_auc(y_prob_):
            try:
                return roc_auc_score(
                    y_test, y_prob_, multi_class='ovr', average='weighted',
                    labels=np.arange(len(self.label_encoder.classes_))
                )
            except ValueError as e:
                logger.warning("ROC AUC could not be computed: %s", e)
                return 0.0

        train_class_counts = np.bincount(y_train)
        min_train_count = int(train_class_counts[train_class_counts > 0].min())
        calibration_applied = False
        self.model = best_model

        if min_train_count >= 2:
            cv_folds = min(3, min_train_count)
            try:
                calibrated = CalibratedClassifierCV(best_model, method='sigmoid', cv=cv_folds)
                calibrated.fit(X_train, y_train)
                self.model = calibrated
                calibration_applied = True
            except ValueError as e:
                logger.warning("Calibration failed, using the uncalibrated model: %s", e)

        y_pred = self.model.predict(X_test)
        y_prob = self.model.predict_proba(X_test)

        metrics = {
            "accuracy": accuracy_score(y_test, y_pred),
            "f1_score": f1_score(y_test, y_pred, average='weighted'),
            "roc_auc": _roc_auc(y_prob),
            "confusion_matrix": confusion_matrix(y_test, y_pred).tolist(),
            "classes": self.label_encoder.classes_.tolist(),
            "feature_importance": dict(zip(features, best_model.feature_importances_.tolist())),
            "classification_report": classification_report(y_test, y_pred, output_dict=True),
            "sample_size": len(df),
            "calibration_applied": calibration_applied,
            "timestamp": datetime.now().isoformat()
        }

        with open(get_settings().ssa_metrics_path, "w") as f:
            json.dump(metrics, f)

        X_scaled = self.scaler.fit_transform(X)
        cluster_model = GaussianMixture(
            n_components=5,
            covariance_type='diag',
            n_init=5,
            random_state=42
        ).fit(X_scaled)

        iso_forest = IsolationForest(contamination=0.03, random_state=42).fit(X_scaled)
        lof = LocalOutlierFactor(
            n_neighbors=20, contamination=0.03, novelty=True
        ).fit(X_scaled)

        self.regime_map = self._build_regime_map(cluster_model)
        self.cluster_model = cluster_model
        self.iso_forest = iso_forest
        self.lof = lof

        joblib.dump(
            (self.model, self.label_encoder, self.scaler,
             cluster_model, iso_forest, lof, self.regime_map),
            get_settings().ssa_model_path
        )

        logger.info("SSA models trained on %d samples, accuracy %.3f", len(df), metrics["accuracy"])
        acc = metrics['accuracy'] * 100
        classes_str = ", ".join(self.label_encoder.classes_.tolist())
        return (f"Model Başarıyla Eğitildi. Doğruluk: %{acc:.1f} | "
                f"Sınıflar: {classes_str}")

    def ensure_models_loaded(self):
        """Load models from disk unless already in memory; returns whether they are available."""
        if (self.model is not None and self.cluster_model is not None
                and self.iso_forest is not None and self.lof is not None):
            return True
        if not get_settings().ssa_model_path.exists():
            logger.warning("SSA model file not found; train the model first")
            return False
        try:
            loaded_data = joblib.load(get_settings().ssa_model_path)
            if len(loaded_data) == 7:
                (self.model, self.label_encoder, self.scaler, self.cluster_model,
                 self.iso_forest, self.lof, self.regime_map) = loaded_data
            else:
                (self.model, self.label_encoder, self.scaler,
                 self.cluster_model, self.iso_forest, self.lof) = loaded_data
                self.regime_map = self._build_regime_map(self.cluster_model)
            logger.info("SSA models loaded from disk")
            return True
        except Exception:  # A damaged or incompatible pickle can raise almost any type.
            logger.exception("SSA model file could not be loaded")
            return False

    def analyze_all_satellites(self):
        """Classify every catalogued TLE and upsert the results; returns the number processed.

        Raises:
            SSANotReadyError: If the trained model or the UCS dataset is missing.
        """
        if not self.ensure_models_loaded():
            raise SSANotReadyError("SSA modeli hazır değil. Önce modeli eğitin.")
        if not get_settings().ucs_database_path.exists():
            raise SSANotReadyError("UCS veri seti bulunamadı.")

        ucs_df = pd.read_csv(
            get_settings().ucs_database_path, sep=';', on_bad_lines='skip',
            low_memory=False, encoding='latin-1'
        )
        ucs_df.columns = [c.strip() for c in ucs_df.columns]
        ucs_df['NORAD Number'] = pd.to_numeric(ucs_df['NORAD Number'], errors='coerce')
        country_lookup = (ucs_df.dropna(subset=['NORAD Number'])
                          .set_index('NORAD Number')['Country of Operator/Owner']
                          .to_dict())

        conn = get_conn()
        try:
            rows = conn.execute("SELECT id, line1, line2 FROM raw_tles").fetchall()
            count = 0
            for sid, line1, line2 in rows:
                try:
                    features, bstar, norad_id = self._orbit_features(line1, line2)
                except (ValueError, ZeroDivisionError) as e:
                    logger.warning("Skipped catalogue entry %s: %s", sid, e)
                    continue
                self._classify_and_store(conn, sid, features, bstar, country_lookup.get(norad_id, "Bilinmiyor"))
                count += 1
            conn.commit()
        finally:
            conn.close()

        logger.info("SSA analysis finished: %d of %d objects classified", count, len(rows))
        return count

    @staticmethod
    def _orbit_features(line1: str, line2: str) -> Tuple[List[float], float, int]:
        """Read the model features, B* and NORAD ID from a TLE.

        Features follow the ``train_model`` order: inclination, eccentricity,
        period, perigee, apogee.

        Raises:
            ValueError: If the TLE is malformed.
        """
        if not line2 or len(line2) < 69 or not line2.startswith("2 "):
            raise InvalidTleError("TLE satırları geçersiz.")

        incl = float(line2[8:16])
        ecc = float("0." + line2[26:33].strip())
        mm = float(line2[52:63])  # Revolutions per day.

        period_min = 1440.0 / mm
        semi_major = (398600.44 / ((mm * 2 * np.pi / 86400) ** 2)) ** (1 / 3)
        perigee = semi_major * (1 - ecc) - 6378.137
        apogee = semi_major * (1 + ecc) - 6378.137
        bstar = tle_to_satrec(line1, line2).bstar
        return [incl, ecc, period_min, perigee, apogee], bstar, int(line2[2:7])

    def _classify_and_store(
            self, conn: sqlite3.Connection, sat_id: int, features: List[float], bstar: float, country: str,
    ) -> None:
        input_raw = np.array([features])
        scaled = self.scaler.transform(input_raw)

        category = self.label_encoder.inverse_transform(self.model.predict(input_raw))[0]
        confidence = float(np.max(self.model.predict_proba(input_raw)))
        cluster_id = int(self.cluster_model.predict(scaled)[0])
        is_anomaly = int(self.iso_forest.predict(scaled)[0] == -1 or self.lof.predict(scaled)[0] == -1)

        altitude = (features[3] + features[4]) / 2
        if altitude < 350 and bstar > 0.0005:
            decay_risk = "YÜKSEK"
        elif altitude < 400:
            decay_risk = "ORTA"
        else:
            decay_risk = "DÜŞÜK"

        values = (category, confidence, cluster_id, is_anomaly, country, decay_risk,
                  datetime.now(timezone.utc).isoformat(), sat_id)
        updated = conn.execute("""
            UPDATE satellite_intelligence
            SET predicted_category=?, confidence=?, cluster_id=?, is_anomaly=?,
                predicted_country=?, decay_risk=?, predicted_at=?
            WHERE sat_id=?
        """, values).rowcount
        if not updated:
            conn.execute("""
                INSERT INTO satellite_intelligence
                (predicted_category, confidence, cluster_id, is_anomaly,
                 predicted_country, decay_risk, predicted_at, sat_id)
                VALUES (?,?,?,?,?,?,?,?)
            """, values)

    def get_metrics(self):
        """Return the metrics of the last training run, or ``None``."""
        if get_settings().ssa_metrics_path.exists():
            with open(get_settings().ssa_metrics_path, "r") as f:
                return json.load(f)
        return None

    def list_results(self, limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
        """Return one page of stored predictions, newest first, labelled with their orbit regime."""
        conn = get_conn()
        try:
            total = conn.execute(
                "SELECT COUNT(*) FROM satellite_intelligence si JOIN raw_tles s ON si.sat_id = s.id"
            ).fetchone()[0]
            rows = conn.execute("""
                SELECT s.sat_name, si.predicted_category, si.confidence,
                       si.cluster_id, si.is_anomaly, si.predicted_country, si.decay_risk
                FROM satellite_intelligence si
                JOIN raw_tles s ON si.sat_id = s.id
                ORDER BY si.predicted_at DESC
                LIMIT ? OFFSET ?
            """, (limit, offset)).fetchall()
        finally:
            conn.close()

        self.ensure_models_loaded()
        items = []
        for row in rows:
            item = dict(row)
            regime = self.regime_map.get(item["cluster_id"])
            item["regime_label"] = regime["name"] if regime else "Bilinmeyen Yörünge"
            items.append(item)
        return items, total

    def get_prediction(self, sat_id: int) -> Optional[Dict[str, Any]]:
        """Return the latest stored prediction for a satellite, if any."""
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT predicted_category AS category, confidence, cluster_id "
                "FROM satellite_intelligence WHERE sat_id = ? ORDER BY predicted_at DESC LIMIT 1",
                (sat_id,),
            ).fetchone()
        finally:
            conn.close()
        return dict(row) if row else None

    def get_pending_classification_count(self):
        """Return how many catalogued objects have no stored prediction."""
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM raw_tles WHERE id NOT IN (SELECT sat_id FROM satellite_intelligence)")
        pending = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM raw_tles")
        total = cur.fetchone()[0]
        conn.close()
        return {"pending": pending, "total": total}

    def get_regime_heatmap_data(self):
        """Return inclination/altitude points with their cluster id for the regime heatmap."""
        conn = get_conn()
        cur = conn.cursor()
        cur.execute("""
            SELECT r.line2, si.cluster_id
            FROM raw_tles r
            INNER JOIN satellite_intelligence si ON si.sat_id = r.id
        """)
        data = []
        for line2, cluster_id in cur.fetchall():
            try:
                incl = float(line2[8:16])
                mm = float(line2[52:63])
                alt = ((398600.44 / ((mm * 2 * np.pi / 86400) ** 2)) ** (1 / 3)) - 6378.137
                if 200 < alt < 42000:
                    data.append({
                        "x": round(incl, 1),
                        "y": round(alt, -1),
                        "cluster_id": cluster_id
                    })
            except (ValueError, ZeroDivisionError):
                continue
        conn.close()
        return data


ssa_service = SSAService()
