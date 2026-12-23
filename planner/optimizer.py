import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Tuple, Callable
import numpy as np
from scipy.optimize import minimize
from astropy.time import Time
import astropy.units as u
from poliastro.bodies import Earth
from poliastro.twobody import Orbit

logger = logging.getLogger(__name__)


@dataclass
class ManeuverProposal:
    """Impulsive avoidance burn and its predicted outcome at TCA."""
    dv_km_s: np.ndarray
    dv_mag_km_s: float
    dv_mag_m_s: float
    burn_time: datetime
    predicted_tca: datetime
    predicted_miss_km: float
    predicted_rel_vel_km_s: float
    success: bool
    message: str


def rv_to_orbit(r_km: np.ndarray, v_km_s: np.ndarray, epoch_dt: datetime) -> Orbit:
    """Two-body orbit from a state vector."""
    t = Time(epoch_dt.replace(tzinfo=None).strftime('%Y-%m-%dT%H:%M:%S.%f'), format="isot", scale="utc")
    return Orbit.from_vectors(Earth, r_km * u.km, v_km_s * u.km / u.s, epoch=t)


def propagate_orbit_to(orbit: Orbit, target_dt: datetime) -> np.ndarray:
    """Keplerian position (km) of ``orbit`` at ``target_dt``."""
    t_target = Time(target_dt.replace(tzinfo=None).strftime('%Y-%m-%dT%H:%M:%S.%f'), format="isot", scale="utc")
    tof = (t_target - orbit.epoch).to(u.s)
    new_orbit = orbit.propagate(tof)
    return np.array(new_orbit.r.to(u.km).value, dtype=float)


def compute_miss_distance_after_burn(
        satrec_target, satrec_our, burn_time: datetime,
        dv_km_s: np.ndarray, tca_time: datetime,
        propagate_func: Callable[[object, datetime], tuple]
) -> Tuple[float, float]:
    """Miss distance and relative speed at ``tca_time`` after an impulsive burn.

    Absolute positions come from SGP4; only the displacement caused by the
    burn is taken from two-body propagation, so drag and J2 in the SGP4
    baseline are preserved.
    """

    r_b, v_b = propagate_func(satrec_our, burn_time)
    r_b = np.array(r_b, dtype=float)
    v_b = np.array(v_b, dtype=float)

    orbit_base = rv_to_orbit(r_b, v_b, burn_time)
    orbit_dv = rv_to_orbit(r_b, v_b + np.array(dv_km_s, dtype=float), burn_time)
    r_kep_base = propagate_orbit_to(orbit_base, tca_time)
    r_kep_dv = propagate_orbit_to(orbit_dv, tca_time)
    delta_r = r_kep_dv - r_kep_base

    r_our_sgp4, v_our_sgp4 = propagate_func(satrec_our, tca_time)
    r_other_tca, v_other_tca = propagate_func(satrec_target, tca_time)
    r_our_sgp4 = np.array(r_our_sgp4, dtype=float)
    r_other_tca = np.array(r_other_tca, dtype=float)
    v_our_sgp4 = np.array(v_our_sgp4, dtype=float)
    v_other_tca = np.array(v_other_tca, dtype=float)

    r_our_tca = r_our_sgp4 + delta_r
    miss = float(np.linalg.norm(r_other_tca - r_our_tca))

    # The burn changes velocity by ~1 m/s against ~7 km/s orbital speed, so SGP4 velocities suffice.
    rel_vel = float(np.linalg.norm(v_other_tca - v_our_sgp4))

    return miss, rel_vel


def find_minimal_dv(
        satrec_target,
        satrec_our,
        burn_time: datetime,
        tca_time: datetime,
        propagate_func: Callable[[object, datetime], tuple],
        target_miss_km: float = 2.0,
        dv_bound_km_s: float = 0.001,
        penalty_lambda: float = 1e6,
        verbose: bool = False
) -> ManeuverProposal:
    """Smallest ΔV vector that achieves ``target_miss_km`` at TCA.

    Minimises ``‖Δv‖ + λ·max(0, target − miss)²`` with L-BFGS-B. The bounds
    apply per axis, so the vector norm may reach ``dv_bound_km_s·√3``.
    """

    def obj_func(dv_flat):
        dv = np.array(dv_flat)
        miss, _ = compute_miss_distance_after_burn(
            satrec_target, satrec_our, burn_time, dv, tca_time, propagate_func
        )
        norm = float(np.linalg.norm(dv))
        penalty = penalty_lambda * max(0.0, (target_miss_km - miss)) ** 2
        return norm + penalty

    x0 = np.zeros(3, dtype=float)
    bounds = [(-dv_bound_km_s, dv_bound_km_s)] * 3

    try:
        res = minimize(
            obj_func,
            x0,
            bounds=bounds,
            method="L-BFGS-B",
            options={"ftol": 1e-9, "maxiter": 1000}
        )
    except RuntimeError as e:
        logger.warning("Maneuver optimisation aborted for TCA %s: %s", tca_time.isoformat(), e)
        return ManeuverProposal(
            dv_km_s=x0, dv_mag_km_s=0.0, dv_mag_m_s=0.0,
            burn_time=burn_time, predicted_tca=tca_time, predicted_miss_km=0.0,
            predicted_rel_vel_km_s=0.0, success=False, message=f"Optimizer Error: {e}"
        )

    dv_opt = np.array(res.x, dtype=float)
    miss_opt, relv_opt = compute_miss_distance_after_burn(
        satrec_target, satrec_our, burn_time, dv_opt, tca_time, propagate_func
    )

    is_success = miss_opt >= (target_miss_km - 0.001)
    dv_mag_km_s = float(np.linalg.norm(dv_opt))

    # Success is judged on the achieved miss distance, not res.success: ‖Δv‖ is not
    # differentiable at zero, so L-BFGS-B may report ABNORMAL when no burn is needed.
    if is_success:
        if dv_mag_km_s < 1e-9:
            message = "Manevra gerekli değil: mevcut mesafe hedefi zaten karşılıyor."
        else:
            message = "Optimum ateşleme bulundu."
    else:
        message = f"Hedefe ulaşılamadı (optimizer durumu: {res.message})"

    return ManeuverProposal(
        dv_km_s=dv_opt,
        dv_mag_km_s=dv_mag_km_s,
        dv_mag_m_s=dv_mag_km_s * 1000.0,
        burn_time=burn_time,
        predicted_tca=tca_time,
        predicted_miss_km=miss_opt,
        predicted_rel_vel_km_s=relv_opt,
        success=is_success,
        message=message
    )
