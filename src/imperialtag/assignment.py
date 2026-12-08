"""Time-of-day assignment: departure-time choice with schedule delay and peak spreading.

A three-period logit (peak, shoulder, off-peak) on the Small schedule-delay
specification, in pounds::

    U_p = -[ fare_p + v*(ivt_p + w_wait*wait_p)
             + beta_SDE*SDE_p + beta_SDL*SDL_p + beta_rel*sd_p ]

``SDE``/``SDL`` are the early and late schedule delays against a preferred
arrival time and ``sd`` is the journey-time standard deviation.  Real-time
disruption information (0..1 reliability) discounts the effective wait and
reliability penalties.  The shares are a partition of a fixed total demand, so
spreading the peak conserves the trip total: it only moves trips between
periods.
"""

from __future__ import annotations

import math

import numpy as np

PERIODS = ("peak", "shoulder", "off-peak")

# Default do-something profile for a London-style radial corridor.  Values are
# minutes (ivt, wait, schedule delay, reliability sd) and pounds (fare).
DEFAULT_PERIOD_PROFILE: dict[str, dict] = {
    "peak": {"ivt_min": 32.0, "wait_min": 4.0, "sde_min": 3.0, "sdl_min": 7.0,
             "reliability_sd_min": 5.0, "fare_gbp": 3.60},
    "shoulder": {"ivt_min": 27.0, "wait_min": 6.0, "sde_min": 5.0, "sdl_min": 3.5,
                 "reliability_sd_min": 3.0, "fare_gbp": 3.30},
    "off-peak": {"ivt_min": 24.0, "wait_min": 8.0, "sde_min": 7.0, "sdl_min": 2.0,
                 "reliability_sd_min": 1.5, "fare_gbp": 3.00},
}


def _period_cost(profile: dict, values: dict, real_time_info: float) -> float:
    """Generalised cost in pounds for one period under the schedule-delay model."""
    v = float(values.get("vot_commute_hr", 7.0)) / 60.0
    w_wait = float(values.get("wait_weight", 2.0))
    beta_sde = float(values.get("schedule_early_factor", 0.6)) * v
    beta_sdl = float(values.get("schedule_late_factor", 2.0)) * v
    beta_rel = float(values.get("reliability_factor", 1.2)) * v
    rti = max(0.0, min(1.0, float(real_time_info)))
    wait_discount = 1.0 - rti * (1.0 - float(values.get("rti_wait_discount", 0.85)))
    rel_discount = 1.0 - rti * float(values.get("rti_reliability_share", 0.2))
    return (float(profile.get("fare_gbp", 0.0))
            + v * (float(profile.get("ivt_min", 0.0))
                   + w_wait * float(profile.get("wait_min", 0.0)) * wait_discount)
            + beta_sde * float(profile.get("sde_min", 0.0))
            + beta_sdl * float(profile.get("sdl_min", 0.0))
            + beta_rel * float(profile.get("reliability_sd_min", 0.0)) * rel_discount)


def _shares_and_costs(profile: dict, values: dict, real_time_info: float) -> tuple[dict, dict]:
    costs = {p: _period_cost(profile.get(p, {}), values, real_time_info) for p in PERIODS}
    floor = min(costs.values())
    terms = {p: math.exp(-(c - floor)) for p, c in costs.items()}
    total = sum(terms.values())
    shares = {p: terms[p] / total for p in PERIODS}
    return shares, costs


def departure_time_choice(values: dict, periods: dict | None = None,
                          real_time_info: float = 0.0,
                          baseline_periods: dict | None = None) -> dict:
    """Peak / shoulder / off-peak shares with schedule-delay penalties.

    ``real_time_info`` is the reliability of real-time disruption information
    (0 = none, 1 = perfect).  ``baseline_periods`` is the do-minimum profile
    used to report peak-spreading relief; it defaults to ``periods`` with no
    real-time information.
    """
    profile = periods or DEFAULT_PERIOD_PROFILE
    shares, costs = _shares_and_costs(profile, values, real_time_info)
    baseline_profile = baseline_periods or profile
    base_shares, _ = _shares_and_costs(baseline_profile, values, 0.0)

    h = 0.05
    lo, hi = max(0.0, real_time_info - h), min(1.0, real_time_info + h)
    s_lo = _shares_and_costs(profile, values, lo)[0]["peak"]
    s_hi = _shares_and_costs(profile, values, hi)[0]["peak"]
    if s_lo > 0 and s_hi > 0 and hi > lo:
        elasticity = (math.log(s_hi) - math.log(s_lo)) / (hi - lo)
    else:
        elasticity = 0.0

    peak = shares["peak"]
    relief = ((base_shares["peak"] - peak) / base_shares["peak"] * 100.0
              if base_shares["peak"] > 0 else 0.0)
    expected_delay = sum(shares[p] * (float(profile.get(p, {}).get("sde_min", 0.0))
                                     + float(profile.get(p, {}).get("sdl_min", 0.0)))
                         for p in PERIODS)
    return {
        "periods": list(PERIODS),
        "shares": {p: round(s, 6) for p, s in shares.items()},
        "costs_gbp": {p: round(c, 4) for p, c in costs.items()},
        "expected_cost_gbp": round(sum(shares[p] * costs[p] for p in PERIODS), 4),
        "expected_schedule_delay_min": round(expected_delay, 4),
        "peak_share": round(peak, 6),
        "no_info_peak_share": round(base_shares["peak"], 6),
        "peak_spreading_relief_pct": round(relief, 4),
        "info_elasticity_peak_share": round(elasticity, 4),
        "real_time_info": round(float(real_time_info), 4),
    }


def assign_departure_periods(od_matrix, shares: dict):
    """Split an OD matrix across periods by share, conserving the total.

    Returns ``{period: matrix}`` with ``sum_p matrix_p == od_matrix``.
    """
    matrix = np.asarray(od_matrix, dtype=float)
    return {p: matrix * float(shares.get(p, 0.0)) for p in PERIODS}
