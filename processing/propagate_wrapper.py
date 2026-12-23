from datetime import datetime

import numpy as np
from sgp4.api import Satrec

from processing.errors import PropagationError
from processing.propagator import utc_dt_to_jd


def propagate_satrec_single(satrec: Satrec, dt: datetime) -> tuple[np.ndarray, np.ndarray]:
    """TEME position (km) and velocity (km/s) at a single UTC instant.

    Raises:
        PropagationError: If SGP4 reports an error.
    """
    jd, fr = utc_dt_to_jd(dt)
    err, r, v = satrec.sgp4(jd, fr)
    if err != 0:
        raise PropagationError(f"Uydu konumu {dt.isoformat()} için hesaplanamadı (SGP4 hata kodu {err}).")
    return np.array(r, dtype=float), np.array(v, dtype=float)
