"""Cost-benefit appraisal: Green Book discounting, Rule of a Half, TEE,
Public Accounts, AMCB, SDI, VfM, Monte Carlo and Tornado.

All values are in real 2026 prices.  Benefits and costs are annual streams in
GBP millions unless stated otherwise; discounting uses the HM Treasury Green
Book schedule (the 2026 revision by default: 3.0% to year 30, 2.5% to year 75,
2.25% after; legacy two-rate profiles remain selectable).
"""

from __future__ import annotations

import math

import numpy as np

from .generalised_cost import MODES, PURPOSES, mode_index
from .carbon import carbon_price, carbon_summary, emissions_tonnes
from .distribution import DemandResult
from .distributional import gini, observed_casualty_block, user_group_casualty_risk
from .flyvbjerg_audit import profile_forecast
from .healthy_streets import appraisal_summary, cycle_safety_factor
from .params import DISCOUNT_VINTAGES, get as parameter
from .sdi import SDI_GROUPS, SDI_IMPACTS, SDI_SCALE, clip7, sdi_a42, sdi_group_report
from .vfm import vfm_summary

HORIZON_DEFAULT = 60


# ---------------------------------------------------------------------------
# Discounting and standard appraisal maths
# ---------------------------------------------------------------------------
def discount_factors(rate_1: float = 0.035, rate_2: float = 0.030, switch_year: int = 30,
                     horizon_years: int = 60, include_year_zero: bool = False,
                     schedule=None) -> np.ndarray:
    """HM Treasury Green Book discount factors for years 0..horizon.

    ``schedule`` overrides the two-rate form: an ordered sequence of
    ``(until_year, rate)`` segments, e.g. the 2026 revision.  The two-rate
    arguments keep their v2.0 defaults so existing callers are unchanged.
    """
    # Coerce here so a scenario loaded from JSON with numeric strings still works.
    rate_1, rate_2 = float(rate_1), float(rate_2)
    switch_year, horizon_years = float(switch_year), int(horizon_years)
    segments = (tuple((float(y), float(r)) for y, r in schedule) if schedule
                else ((switch_year, rate_1), (math.inf, rate_2)))
    years = range(0, horizon_years + 1) if include_year_zero else range(1, horizon_years + 1)
    out = []
    for t in years:
        factor, previous, last_rate = 1.0, 0.0, 0.0
        for until, rate in segments:
            if rate <= -1.0:
                raise ValueError("discount rate must be > -1")
            span = min(float(t), until) - previous
            if span > 0:
                factor /= (1.0 + rate) ** span
            previous, last_rate = until, rate
            if previous >= t:
                break
        if previous < t:  # a schedule shorter than the horizon keeps its last rate
            factor /= (1.0 + last_rate) ** (t - previous)
        out.append(factor)
    return np.array(out, dtype=float)


def discount_schedule(discount: dict) -> tuple[tuple[float, float], ...]:
    """Ordered (until_year, rate) segments for a scenario discount block.

    An explicit ``schedule`` wins; otherwise explicit legacy rates
    (``rate_1``/``rate_2``/``switch_year``) win; otherwise the named ``vintage``
    resolves (2026 by default).
    """
    schedule = discount.get("schedule")
    if schedule:
        return tuple((float(until), float(rate)) for until, rate in schedule)
    if any(k in discount for k in ("rate_1", "rate_2", "switch_year")):
        return ((float(discount.get("switch_year", 30)),
                 float(discount.get("rate_1", 0.035))),
                (math.inf, float(discount.get("rate_2", 0.030))))
    vintage = str(discount.get("vintage", "2026"))
    return tuple(DISCOUNT_VINTAGES.get(vintage, DISCOUNT_VINTAGES["2026"]))


def discount_segments(schedule, horizon_years: int) -> list[list[float]]:
    """Segments truncated at the horizon, with adjacent equal rates merged."""
    rows: list[list[float]] = []
    for until, rate in schedule:
        end = min(float(until), float(horizon_years))
        if end <= 0 or (rows and end <= rows[-1][0]):
            continue
        if rows and rows[-1][1] == float(rate):
            rows[-1][0] = end
        else:
            rows.append([end, float(rate)])
    return rows


def rule_of_half(T0: np.ndarray, T1: np.ndarray, GC0: np.ndarray,
                 GC1: np.ndarray) -> np.ndarray:
    """delta_CS_ij = 0.5 * (T0_ij + T1_ij) * (GC0_ij - GC1_ij)."""
    T0 = np.asarray(T0, dtype=float)
    T1 = np.asarray(T1, dtype=float)
    GC0 = np.asarray(GC0, dtype=float)
    GC1 = np.asarray(GC1, dtype=float)
    with np.errstate(invalid="ignore"):
        delta = GC0 - GC1
    out = 0.5 * (T0 + T1) * delta
    return np.where(np.isfinite(out), out, 0.0)


def _row_logsum(cost: np.ndarray, lam: float) -> np.ndarray:
    """ln sum_a exp(-lam * c_a) per row, numerically stable (log-sum-exp)."""
    cost = np.asarray(cost, dtype=float)
    masked = np.where(np.isfinite(cost), cost, np.inf)
    m = np.min(masked, axis=-1, keepdims=True)
    m = np.where(np.isfinite(m), m, 0.0)
    terms = np.where(np.isfinite(masked), np.exp(-lam * np.clip(masked - m, -700, 700)), 0.0)
    s = terms.sum(axis=-1, keepdims=True)
    with np.errstate(divide="ignore"):
        out = np.where(s > 0, -lam * m + np.log(s), -np.inf)
    return out[..., 0]


def log_sum_cv(cost0, cost1, lam: float, beta: float | None = None,
               income=None, income_effect: float = 0.0) -> np.ndarray:
    """CIVE70120 welfare: exact log-sum Compensating Variation,
    CV = (1/beta) [ln sum exp(-lam c1) - ln sum exp(-lam c0)] per row.

    Rows are OD pairs (or any choice situation) and the last axis holds the
    alternatives.  ``income_effect`` scales the marginal utility of income down
    by (1 + income_effect * income / mean(income)), so a richer row has a lower
    marginal utility and a larger compensating variation - the standard
    diminishing-marginal-utility direction.
    """
    lam = float(lam)
    beta_eff = lam if beta is None else float(beta)
    cost0 = np.asarray(cost0, dtype=float)
    cost1 = np.asarray(cost1, dtype=float)
    ls0, ls1 = _row_logsum(cost0, lam), _row_logsum(cost1, lam)
    if income is not None and income_effect:
        inc = np.asarray(income, dtype=float)
        reference = float(np.mean(np.abs(inc))) or 1.0
        beta_eff = beta_eff / (1.0 + income_effect * inc / reference)
    with np.errstate(invalid="ignore", divide="ignore"):
        cv = np.where(np.isfinite(ls0) & np.isfinite(ls1), (ls1 - ls0) / beta_eff, 0.0)
    return np.asarray(cv, dtype=float)


def rule_of_half_comparison(T0, T1, cost0, cost1, lam: float, beta: float | None = None,
                            income=None, income_effect: float = 0.0,
                            divergence_threshold: float = 0.10) -> dict:
    """CIVE70120 welfare: exact log-sum CV against the Rule of a Half
    0.5*(T0+T1)*(GC0-GC1), flagging divergence under high pricing / income effects.

    The exact CV is the per-traveller log-sum CV weighted by scheme demand; the
    Rule of a Half is the linear-demand trapezoid on the same composite costs.
    """
    T0 = np.asarray(T0, dtype=float)
    T1 = np.asarray(T1, dtype=float)
    lam = float(lam)
    cv_rows = log_sum_cv(cost0, cost1, lam, beta, income, income_effect)
    # Composite log-sum cost so both rules see the same alternatives.
    c0 = -_row_logsum(cost0, lam) / lam
    c1 = -_row_logsum(cost1, lam) / lam
    roh = float(np.sum(rule_of_half(T0, T1, c0, c1)))
    # shortcut: scheme-demand weighting (rectangular rule) for the exact CV, not
    # the full integral of the demand curve; upgrade if T(C) is available.
    cv = float(np.sum(T1 * cv_rows))
    divergence_pct = (cv - roh) / abs(roh) * 100.0 if abs(roh) > 1e-12 else 0.0
    flag = bool(abs(divergence_pct) >= divergence_threshold * 100.0)
    if flag and income_effect:
        reason = ("Rule of a Half assumes linear demand and a constant marginal utility of "
                  f"income; the exact log-sum CV diverges by {divergence_pct:+.1f}% under the "
                  "large cost change and the income effect.")
    elif flag:
        reason = ("Rule of a Half assumes linear demand between the two equilibria; the exact "
                  f"log-sum CV diverges by {divergence_pct:+.1f}% under the large cost change "
                  "(high pricing effect).")
    else:
        reason = "Rule of a Half approximates the exact log-sum CV within the divergence threshold."
    return {"cv": round(cv, 4), "rule_of_half": round(roh, 4),
            "divergence_pct": round(divergence_pct, 3), "flag": flag, "reason": reason}


def declining_elasticity(cost, base_elasticity: float = -0.30, decay: float = 0.5,
                         floor: float = -0.05, reference: float = 1.0) -> np.ndarray:
    """CIVE70120 pricing: Fouquet-style declining cost elasticity,
    eps(c) = floor + (base - floor) * exp(-decay * (c / reference - 1)).

    Elasticities are negative and shrink towards ``floor`` as cost grows, so
    demand is price-sensitive at low costs and saturates at high costs.
    """
    c = np.asarray(cost, dtype=float)
    ref = max(float(reference), 1e-12)
    return floor + (base_elasticity - floor) * np.exp(-decay * (c / ref - 1.0))


def vfm_rating(bcr: float) -> str:
    """DfT Value for Money categories."""
    if bcr is None or not math.isfinite(bcr):
        return "Very High" if bcr == math.inf else "Poor"
    if bcr < 1.0:
        return "Poor"
    if bcr < 1.5:
        return "Low"
    if bcr < 2.0:
        return "Medium"
    if bcr < 2.5:
        return "High"
    return "Very High"


def ramp_profile(n_years: int, ramp: list[float]) -> np.ndarray:
    out = np.ones(n_years)
    for i, v in enumerate(ramp):
        if i < n_years:
            out[i] = float(v)
    return out


# ---------------------------------------------------------------------------
# SDI 7-point matrix - TAG A4.2 workflow lives in sdi.py
# ---------------------------------------------------------------------------
def _casualty_risk_block(scenario: dict) -> dict | None:
    """Observed casualty risk for the A4.2 block.

    ``scenario["safety"]`` casualty records (with their exposure) win; the
    observed STATS19 casualties collected by the model come next, with
    exposure only when the safety block supplies it.  ``None`` keeps the
    collision-involvement sketch path in ``user_group_casualty_risk``.
    """
    block = scenario.get("safety")
    if isinstance(block, dict):
        try:
            from .safety import safety_report

            risk = safety_report(block).get("casualty_risk")
            if isinstance(risk, dict) and risk.get("groups"):
                return risk
        except Exception:  # noqa: BLE001 - fall through to the STATS19 records
            pass
    records = scenario.get("_observed_casualties") or []
    if not records:
        return None
    exposure = (block or {}).get("exposure_by_group") if isinstance(block, dict) else None
    try:
        risk = observed_casualty_block(records, exposure)
    except (TypeError, ValueError):
        # Optional block: a mismatched exposure map must not abort the appraisal.
        risk = observed_casualty_block(records)
    return risk if risk.get("groups") else None


def build_sdi(bcr: float, fare_change_pct: float, access_change_pct: float,
              car_vkm_change_pct: float, trips_change_pct: float,
              equity_flags: list[dict], healthy_streets: dict | None = None,
              cycle: dict | None = None, zones: list[dict] | None = None,
              collisions: dict | None = None,
              safety: dict | None = None) -> dict:
    """Seven-point SDI matrix (7 groups x 7 impacts), scores -3..+3.

    Runs the TAG A4.2 workflow in :mod:`imperialtag.sdi` (screening, scoping,
    significance assessment, distributional analysis, mitigation) and returns
    its matrix under the legacy keys plus the full workflow as ``a42``.
    ``cycle`` is the WebTAG A5.1 cycle appraisal block: its health and safety
    benefits move Physical activity and Accidents, and a positive cycle-km
    change with falling car-km improves Accessibility and Severance.
    ``user_group_casualty_risk`` prefers observed casualty records
    (``safety``, the ``safety.casualty_risk`` shape) over the aggregate
    ``collisions`` context and is passed into the A4.2 workflow.
    """
    major = sum(1 for f in equity_flags if f["severity"] == "major")
    moderate = sum(1 for f in equity_flags if f["severity"] == "moderate")
    base = {
        "User benefits": clip7((bcr - 1.0) * 2.0),
        "Affordability": clip7(-fare_change_pct / 10.0),
        "Accessibility": clip7(access_change_pct / 5.0),
        "Severance": clip7(0.0 if (major + moderate) == 0 else -(1.0 + 2.0 * major + moderate)),
        "Accidents": clip7(2.0 if car_vkm_change_pct < -1 else (-1.0 if car_vkm_change_pct > 1 else 0.0)),
        "Physical activity": clip7(2.0 if trips_change_pct > 1 else (1.0 if trips_change_pct > 0 else 0.0)),
        "Noise": clip7(2.0 if car_vkm_change_pct < -1 else (-1.0 if car_vkm_change_pct > 1 else 0.0)),
    }
    if healthy_streets is not None:
        hs = appraisal_summary(healthy_streets)
        # Healthy Streets shifts the base by one step per 5-10 pp Indicator delta, capped +/-2.
        for impact, key, divisor in (("Accessibility", "delta_pct", 5.0),
                                     ("Severance", "easy_to_cross_delta", 5.0),
                                     ("Accidents", "safety_delta", 10.0),
                                     ("Physical activity", "active_travel_delta", 10.0)):
            base[impact] += max(-2, min(2, round((hs.get(key) or 0.0) / divisor)))
    if cycle is not None:
        health_m = float(cycle.get("health_benefit_m") or 0.0)
        safety_m = float(cycle.get("safety_benefit_m") or 0.0)
        km_change = float((cycle.get("km") or {}).get("change_daily") or 0.0)
        base["Physical activity"] += max(-2, min(2, round(health_m / 5.0)))
        base["Accidents"] += max(-2, min(2, round(safety_m / 5.0)))
        if km_change > 0:
            base["Accessibility"] += 1
            if car_vkm_change_pct < 0:
                base["Severance"] += 1
    risk = user_group_casualty_risk(collisions=collisions, cycle=cycle, safety=safety)
    a42 = sdi_a42(base, fare_change_pct=fare_change_pct,
                  access_change_pct=access_change_pct,
                  car_vkm_change_pct=car_vkm_change_pct,
                  trips_change_pct=trips_change_pct,
                  equity_flags=equity_flags, healthy_streets=healthy_streets,
                  cycle=cycle, casualty_risk=risk)
    return {"groups": SDI_GROUPS, "impacts": SDI_IMPACTS, "matrix": a42["matrix"],
            "scale": {str(k): v for k, v in SDI_SCALE.items()},
            "equity_flags": equity_flags, "a42": a42,
            **({"group_report": sdi_group_report(zones, base)} if zones else {}),
            "user_group_casualty_risk": risk}


# ---------------------------------------------------------------------------
# Monte Carlo and Tornado (appraisal-level one-at-a-time sensitivity)
# ---------------------------------------------------------------------------
def _pv(stream: np.ndarray, df: np.ndarray, growth: float = 0.0) -> float:
    t = np.arange(len(stream))
    return float(np.sum(stream * df * (1.0 + growth) ** t))


def _bcr_from_pv(pv_user: float, pv_rev: float, pv_ext: float, pv_capex: float,
                 pv_opex: float) -> float:
    benefits = pv_user + pv_rev + pv_ext
    costs = pv_capex + pv_opex
    if costs <= 0:
        return math.inf if benefits > 0 else 0.0
    return benefits / costs


def risk_register(entries: list[dict]) -> dict:
    """Quantified cost-risk register (TAG A1.2): expected value, std and P80/P90.

    Each entry is ``{"name", "probability" (0-1), "impact_m" (GBP m, positive is
    a cost increase)}``.  Percentiles use a normal approximation of the sum of
    independent Bernoulli outcomes, so they are indicative, not a full FRA.
    """
    rows: list[dict] = []
    mean = variance = 0.0
    for entry in entries:
        probability = float(entry.get("probability", 0.0))
        impact = float(entry.get("impact_m", 0.0))
        expected = probability * impact
        rows.append({"name": str(entry.get("name") or "Risk"),
                     "probability": probability, "impact_m": impact,
                     "expected_m": round(expected, 4)})
        mean += expected
        variance += probability * (1.0 - probability) * impact * impact
    std = math.sqrt(variance)
    return {"items": rows, "expected_m": round(mean, 4), "std_m": round(std, 4),
            "p80_m": round(mean + 0.8416 * std, 4),
            "p90_m": round(mean + 1.2816 * std, 4)}


# Scheme type -> Flyvbjerg reference class (only road and rail are profiled).
OPTIMISM_BIAS_REFERENCE_CLASS = {
    "roads": "road", "rail": "rail", "fixed_link": "road",
    "buildings": "road", "it": "road", "land": "road", "rolling_stock": "rail",
}
BC_STAGES = ("sobc", "obc", "fbc")


def optimism_bias_check(applied_pct: float, scheme_type: str = "roads",
                        stage: str = "obc",
                        transport_mode: str | None = None) -> dict:
    """Compare an applied optimism-bias uplift with TAG A1.2 Table 7.

    Informational only: it reports the applied and recommended uplifts, whether
    the applied value is inside the scheme type's SOBC-FBC range, the Flyvbjerg
    reference-class profile and its validation controls.  ``stage`` is
    SOBC/OBC/FBC (case-insensitive); ``transport_mode`` overrides the reference
    class ("road" or "rail").
    """
    uplifts = parameter("appraisal.optimism_bias_uplift_pct")
    scheme = str(scheme_type).strip().lower().replace(" ", "_").replace("-", "_")
    if scheme not in uplifts:
        raise ValueError(f"unknown scheme type {scheme_type!r}; "
                         f"expected one of {sorted(uplifts)}")
    stage_key = str(stage).strip().lower()
    if stage_key not in BC_STAGES:
        raise ValueError(f"unknown business-case stage {stage!r}; "
                         f"expected one of {list(BC_STAGES)}")
    mode = transport_mode or OPTIMISM_BIAS_REFERENCE_CLASS[scheme]
    profile = profile_forecast(mode)
    applied = float(applied_pct)
    recommended = float(uplifts[scheme][stage_key])
    low = float(min(uplifts[scheme].values()))
    high = float(max(uplifts[scheme].values()))
    return {
        "scheme_type": scheme,
        "stage": stage_key,
        "applied_pct": applied,
        "recommended_pct": recommended,
        "difference_pct": round(applied - recommended, 2),
        "tag_range_pct": {"low": low, "high": high},
        "within_tag_range": bool(low <= applied <= high),
        "reference_class": profile.summary(),
        "recommended_controls": list(profile.recommended_controls),
    }

def _bcr_probabilities(bcr: np.ndarray) -> tuple[float, float]:
    """P(BCR>1) and P(BCR>2) over every draw; infinite BCRs count as exceeding."""
    values = np.asarray(bcr, dtype=float)
    return (round(float(np.mean(values > 1.0)), 4),
            round(float(np.mean(values > 2.0)), 4))


def monte_carlo(streams: dict, df: np.ndarray, draws: int = 1000,
                seed: int = 20261208) -> dict:
    """1,000-draw Monte Carlo over the main appraisal uncertainties."""
    rng = np.random.default_rng(seed)
    vot = rng.lognormal(mean=0.0, sigma=0.15, size=draws)
    capex = rng.lognormal(mean=0.0, sigma=0.20, size=draws)
    extt = rng.normal(loc=1.0, scale=0.25, size=draws).clip(0.2, 2.0)
    demand = rng.normal(loc=1.0, scale=0.10, size=draws).clip(0.5, 1.6)
    revenue = rng.normal(loc=1.0, scale=0.10, size=draws).clip(0.5, 1.6)
    growth = rng.normal(loc=0.0, scale=0.005, size=draws)
    ob = np.clip(streams["optimism_bias"] * rng.uniform(0.5, 1.5, size=draws), 0.05, 1.5)
    base_ob = streams["optimism_bias"]
    opex = rng.lognormal(mean=0.0, sigma=0.10, size=draws)

    user_g = np.array([_pv(streams["user"], df, g) for g in growth])
    rev_g = np.array([_pv(streams["revenue"], df, g) for g in growth])
    ext_g = np.array([_pv(streams["externality"], df, g) for g in growth])
    active = streams.get("active")
    active_g = (np.array([_pv(active, df, g) for g in growth])
                if active is not None else np.zeros(draws))
    capex_pv = _pv(streams["capex"], df)
    opex_pv = _pv(streams["opex"], df)

    # Active travel (health + safety) is demand-driven, not value-of-time driven.
    benefits = (user_g * vot * demand + rev_g * revenue * demand
                + ext_g * extt * demand + active_g * demand)
    costs = capex_pv * capex * ((1 + ob) / (1 + base_ob)) + opex_pv * opex
    bcr = np.divide(benefits, costs, out=np.full_like(benefits, np.inf), where=costs > 0)
    bcr[(costs <= 0) & (benefits <= 0)] = 0.0  # no cost and no benefit is not an infinite BCR
    finite = bcr[np.isfinite(bcr)]
    probs = np.linspace(0.0, 1.0, 21)
    if finite.size:
        hist_counts, hist_bins = np.histogram(finite, bins=30)
        cdf_bcr = np.quantile(finite, probs)
        mean_bcr = round(float(np.mean(finite)), 4)
        p5 = round(float(np.percentile(finite, 5)), 4)
        p50 = round(float(np.percentile(finite, 50)), 4)
        p95 = round(float(np.percentile(finite, 95)), 4)
        prob1, prob2 = _bcr_probabilities(bcr)
    else:
        # Every draw is infinite (zero costs, positive benefits): report the limit.
        hist_counts, hist_bins = np.zeros(30, dtype=int), np.linspace(0.0, 1.0, 31)
        cdf_bcr = np.zeros_like(probs)
        mean_bcr = p5 = p50 = p95 = math.inf
        prob1 = prob2 = 1.0
    return {
        "draws": int(draws),
        "mean_bcr": mean_bcr,
        "p5": p5,
        "p50": p50,
        "p95": p95,
        "prob_bcr_gt_1": prob1,
        "prob_bcr_gt_2": prob2,
        # FRA: empirical CDF as a quantile grid, ready for a fan/cdf chart.
        "cdf": {"probabilities": [round(float(p), 4) for p in probs],
                "bcr": [round(float(v), 4) for v in cdf_bcr]},
        "histogram": {"bins": [round(float(b), 4) for b in hist_bins],
                      "counts": [int(c) for c in hist_counts]},
        "parameters": {
            "value_of_time": "LogNormal(1, 0.15)", "capex": "LogNormal(1, 0.20)",
            "externalities": "Normal(1, 0.25)", "demand": "Normal(1, 0.10)",
            "fare_revenue": "Normal(1, 0.10)", "demand_growth": "Normal(0, 0.5pp)",
            "optimism_bias": "Uniform(0.5x, 1.5x the scenario value)", "opex": "LogNormal(1, 0.10)",
            "active_travel": "Health + safety PV, demand-scaled",
        },
        "seed": seed,
    }


def tornado(streams: dict, df: np.ndarray, base_bcr: float) -> list[dict]:
    """One-at-a-time sensitivity of the BCR to the main appraisal parameters."""
    user = _pv(streams["user"], df)
    rev = _pv(streams["revenue"], df)
    ext = _pv(streams["externality"], df)
    active = streams.get("active")
    active_pv = _pv(np.asarray(active, dtype=float), df) if active is not None else 0.0
    capex = _pv(streams["capex"], df)
    opex = _pv(streams["opex"], df)
    ob = streams["optimism_bias"]

    def bcr(user_f=1.0, rev_f=1.0, ext_f=1.0, capex_f=1.0, opex_f=1.0, ob_abs=None,
            active_f=1.0):
        c = capex * capex_f * ((1 + (ob if ob_abs is None else ob_abs)) / (1 + ob)) + opex * opex_f
        return _bcr_from_pv(user * user_f + active_pv * active_f,
                            rev * rev_f, ext * ext_f, c, 0.0)

    specs = [
        ("Value of time", "+/-20%", bcr(user_f=0.8), bcr(user_f=1.2), 0.8, 1.2),
        ("Externality values", "+/-30%", bcr(ext_f=0.7), bcr(ext_f=1.3), 0.7, 1.3),
        ("Capital cost", "-20% / +30%", bcr(capex_f=0.8), bcr(capex_f=1.3), 0.8, 1.3),
        ("Optimism bias", "20% / 60%", bcr(ob_abs=0.2), bcr(ob_abs=0.6), 0.2, 0.6),
        ("Fare revenue", "+/-10%", bcr(rev_f=0.9), bcr(rev_f=1.1), 0.9, 1.1),
        ("Demand level", "+/-10%", bcr(user_f=0.9, rev_f=0.9, ext_f=0.9, active_f=0.9),
         bcr(user_f=1.1, rev_f=1.1, ext_f=1.1, active_f=1.1), 0.9, 1.1),
        ("Operating cost", "+/-10%", bcr(opex_f=0.9), bcr(opex_f=1.1), 0.9, 1.1),
    ]
    rows = []
    for name, label, lo, hi, lo_v, hi_v in specs:
        rows.append({"parameter": name, "range": label, "low_value": lo_v, "high_value": hi_v,
                     "low_bcr": round(float(lo), 4), "high_bcr": round(float(hi), 4),
                     "swing": round(abs(float(hi) - float(lo)), 4),
                     "base_bcr": round(float(base_bcr), 4)})
    rows.sort(key=lambda r: r["swing"], reverse=True)
    return rows


# ---------------------------------------------------------------------------
# CIVE70120: welfare, EM-DSS multi-criteria appraisal, futures and stakeholders
# ---------------------------------------------------------------------------
def _ahp_ri(n: int) -> float:
    """Saaty random consistency index for n criteria."""
    return {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12, 6: 1.24, 7: 1.32,
            8: 1.41, 9: 1.45, 10: 1.49, 11: 1.51, 12: 1.48}.get(int(n), 1.49)


EMDSS_CRITERIA = ("Economic efficiency", "Distributional equity", "Accessibility",
                  "Risk", "Stakeholder support")
# Saaty pairwise judgements for the five EM-DSS criteria (Expert Mode matrix).
EMDSS_PAIRWISE = np.array([
    [1.0, 3.0, 2.0, 4.0, 2.0],
    [1 / 3, 1.0, 1 / 2, 2.0, 1.0],
    [1 / 2, 2.0, 1.0, 3.0, 2.0],
    [1 / 4, 1 / 2, 1 / 3, 1.0, 1 / 2],
    [1 / 2, 1.0, 1 / 2, 2.0, 1.0],
])


def smarter_weights(criteria: list[str], ranking: list[str] | list[int] | None = None) -> dict[str, float]:
    """CIVE70120 MCDA: SMARTER rank-order centroid weights w_r = (1/n) sum_{k=r..n} 1/k.

    ``ranking`` is either criteria names best-first or 1-based ranks aligned
    with ``criteria``; without it the given criteria order is the rank order.
    """
    criteria = list(criteria)
    n = len(criteria)
    if n == 0:
        return {}
    if ranking is None:
        order = list(criteria)
    elif ranking and all(isinstance(r, str) for r in ranking):
        order = [c for c in ranking if c in criteria] + [c for c in criteria if c not in ranking]
    else:
        ranks = {c: int(r) for c, r in zip(criteria, ranking, strict=True)}
        order = sorted(criteria, key=lambda c: ranks.get(c, n))
    centroid = [sum(1.0 / k for k in range(r, n + 1)) / n for r in range(1, n + 1)]
    weights = {c: 0.0 for c in criteria}
    for c, w in zip(order, centroid, strict=True):
        weights[c] = float(w)
    return weights


def ahp_weights(pairwise: np.ndarray, criteria: list[str] | None = None,
                method: str = "eigenvector") -> dict:
    """CIVE70120 MCDA: AHP weights with Saaty's consistency ratio.

    ``eigenvector`` is Expert Mode (principal eigenvector of the full pairwise
    matrix, CR < 0.1 acceptable); ``geometric`` is Basic Mode (multiplicative
    AHP row geometric means).
    """
    A = np.asarray(pairwise, dtype=float)
    n = A.shape[0]
    criteria = list(criteria) if criteria else [f"C{i + 1}" for i in range(n)]
    if method == "geometric":
        g = np.exp(np.mean(np.log(np.clip(A, 1e-12, None)), axis=1))
        w = g / g.sum()
    else:
        method = "eigenvector"
        vals, vecs = np.linalg.eig(A)
        w = np.abs(vecs[:, int(np.argmax(vals.real))].real)
        w = w / w.sum()
    lambda_max = float(np.mean((A @ w) / np.clip(w, 1e-12, None)))
    ci = (lambda_max - n) / (n - 1) if n > 2 else 0.0
    ri = _ahp_ri(n)
    cr = float(ci / ri) if ri > 0 else 0.0
    return {"weights": {c: round(float(x), 8) for c, x in zip(criteria, w, strict=True)},
            "consistency_ratio": round(cr, 6), "consistent": bool(cr < 0.1),
            "lambda_max": round(lambda_max, 6), "method": method, "n": int(n)}


def mcda(criteria: list[str], scores: dict[str, dict[str, float]],
         weights: dict[str, float], method: str = "additive") -> dict:
    """CIVE70120 MCDA: normalise alternative scores per criterion and aggregate
    with the criteria weights; returns scores and a deterministic ranking."""
    criteria = list(criteria)
    alts = list(scores)
    if not alts or not criteria:
        return {"weights": {}, "normalised_scores": {}, "scores": {},
                "ranking": [], "method": method}
    norm: dict[str, dict[str, float]] = {a: {} for a in alts}
    for c in criteria:
        vals = np.array([float(scores[a].get(c, 0.0)) for a in alts], dtype=float)
        lo, hi = float(vals.min()), float(vals.max())
        for a, v in zip(alts, vals, strict=True):
            norm[a][c] = 0.5 if hi - lo < 1e-12 else float((v - lo) / (hi - lo))
    w = {c: float(weights.get(c, 0.0)) for c in criteria}
    total_w = sum(w.values()) or 1.0
    w = {c: v / total_w for c, v in w.items()}
    if method == "multiplicative":
        agg = {a: float(np.exp(sum(w[c] * np.log(max(norm[a][c], 1e-6)) for c in criteria)))
               for a in alts}
    else:
        method = "additive"
        agg = {a: float(sum(w[c] * norm[a][c] for c in criteria)) for a in alts}
    ranking = sorted(alts, key=lambda a: (-agg[a], a))
    return {"weights": {c: round(v, 6) for c, v in w.items()},
            "normalised_scores": {a: {c: round(v, 6) for c, v in row.items()}
                                  for a, row in norm.items()},
            "scores": {a: round(v, 6) for a, v in agg.items()},
            "ranking": ranking, "method": method}


def emdss_appraisal(npv: dict, monte_carlo: dict, mcda_inputs: dict | None = None) -> dict:
    """CIVE70120 EM-DSS: combine CBA (NPV/BCR), FRA Monte Carlo CDF
    (P(BCR>1), P(BCR>2)) and MCDA - Basic (SMARTER + multiplicative AHP) and
    Expert (full AHP weight matrix) - into one decision-support record."""
    inputs = dict(mcda_inputs or {})
    npv, monte_carlo = dict(npv or {}), dict(monte_carlo or {})
    mode = str(inputs.get("mode", "basic")).lower()
    criteria = list(inputs.get("criteria") or EMDSS_CRITERIA)
    scores = inputs.get("scores") or {}
    pairwise = inputs.get("pairwise")
    A = np.asarray(pairwise, dtype=float) if pairwise is not None else EMDSS_PAIRWISE
    if A.shape != (len(criteria), len(criteria)):
        A = np.ones((len(criteria), len(criteria)))
    basic: dict = {}
    expert: dict = {}
    if scores:
        smarter = smarter_weights(criteria, inputs.get("ranking"))
        basic = mcda(criteria, scores, smarter, method="additive")
        basic["weight_method"] = "SMARTER (rank-order centroid)"
        geo = ahp_weights(A, criteria, method="geometric")
        basic["pairwise_ahp"] = geo
        basic["pairwise_mcda"] = mcda(criteria, scores, geo["weights"], method="multiplicative")
        eig = ahp_weights(A, criteria, method="eigenvector")
        expert = mcda(criteria, scores, eig["weights"], method="additive")
        expert["weight_method"] = "AHP eigenvector"
        expert["consistency"] = eig
    selected = expert if mode == "expert" and expert else basic
    bcr = float(npv.get("bcr") or 0.0)
    p1 = float(monte_carlo.get("prob_bcr_gt_1", 0.0))
    p2 = float(monte_carlo.get("prob_bcr_gt_2", 0.0))
    if bcr >= 1.0 and p1 >= 0.5:
        recommendation = "Proceed"
    elif bcr >= 1.0:
        recommendation = "Proceed with risk mitigation"
    else:
        recommendation = "Rework or reject"
    return {
        "cba": {"bcr": bcr, "npv_m": npv.get("net_m"), "benefits_m": npv.get("benefits_m"),
                "costs_m": npv.get("costs_m")},
        "fra": {"prob_bcr_gt_1": p1, "prob_bcr_gt_2": p2,
                "p5": monte_carlo.get("p5"), "p50": monte_carlo.get("p50"),
                "p95": monte_carlo.get("p95"), "cdf": monte_carlo.get("cdf")},
        "mcda": {"mode": mode, "criteria": criteria, "basic": basic, "expert": expert,
                 "ranking": selected.get("ranking", []) if selected else []},
        "recommendation": recommendation,
    }


FUTURE_MOBILITY_FUTURES = ("Hybrid Work", "Shared/MaaS", "CAVs", "Micro-mobility")
FUTURE_MOBILITY_DIMENSIONS = ("Travel demand", "Value of time", "Network capacity",
                             "Land use", "Equity", "Appraisal lever")


def _future_label(key) -> str:
    norm = str(key).lower().replace(" ", "_").replace("/", "_")
    return {"hybrid_work": "Hybrid Work", "shared_maas": "Shared/MaaS",
            "shared_maas_deadheading": "Shared/MaaS", "cavs": "CAVs",
            "micro_mobility": "Micro-mobility"}.get(norm, "Hybrid Work")


def future_mobility_matrix(assumptions: dict | None = None) -> dict:
    """CIVE70120 futures: multi-future mobility matrix (Hybrid Work,
    Shared/MaaS deadheading, CAVs, Micro-mobility) under the 'Predict & Provide'
    perspective, with appraisal levers for each future."""
    assumptions = dict(assumptions or {})
    if isinstance(assumptions.get("curriculum"), dict):
        assumptions = {**assumptions, **assumptions["curriculum"]}
    perspective = str(assumptions.get("stakeholder_perspective", "predict_provide"))
    perspective_label = {"predict_provide": "Predict & Provide",
                         "decide_provide": "Decide & Provide"}.get(
                             perspective, perspective.replace("_", " ").title())
    matrix = {
        "Hybrid Work": {
            "Travel demand": "Commute peaks down, dispersed off-peak trips up",
            "Value of time": "Neutral - saved time reallocated to discretionary travel",
            "Network capacity": "Peak capacity released; midday crowding",
            "Land use": "Residential decentralisation to cheaper, greener locations",
            "Equity": "Mixed - telework concentrated in white-collar jobs",
            "Appraisal lever": "category_analysis telework_share",
        },
        "Shared/MaaS": {
            "Travel demand": "Car trips replaced by shared modes; deadheading drives vehicle-km",
            "Value of time": "Lower - no parking search, door-to-door service",
            "Network capacity": "Fewer parked cars but extra empty vehicle-km",
            "Land use": "Parking land released for housing",
            "Equity": "Beneficial for car-free and young households",
            "Appraisal lever": "car_vkm deadhead factor",
        },
        "CAVs": {
            "Travel demand": "Up - longer trips become tolerable",
            "Value of time": "Down - in-vehicle time becomes productive or relaxing",
            "Network capacity": "Up - platooning and shorter headways",
            "Land use": "Adverse - sprawl as distance matters less",
            "Equity": "Mixed - depends on ownership or fleet coverage",
            "Appraisal lever": "value-of-time factor",
        },
        "Micro-mobility": {
            "Travel demand": "Short car and bus trips shift to active modes",
            "Value of time": "Neutral - slow but predictable",
            "Network capacity": "Road capacity released; kerb space reallocated",
            "Land use": "Neutral - enables denser mixed-use neighbourhoods",
            "Equity": "Beneficial where pricing is low and parking is safe",
            "Appraisal lever": "active-travel share",
        },
    }
    factors = {
        "Hybrid Work": {"demand_factor": 0.85, "vtts_factor": 1.0,
                        "capacity_factor": 1.10, "sprawl_index": 0.3},
        "Shared/MaaS": {"demand_factor": 0.95, "vtts_factor": 0.95,
                        "capacity_factor": 0.95, "sprawl_index": 0.1},
        "CAVs": {"demand_factor": 1.15, "vtts_factor": 0.70,
                 "capacity_factor": 1.25, "sprawl_index": 0.7},
        "Micro-mobility": {"demand_factor": 1.0, "vtts_factor": 1.0,
                           "capacity_factor": 1.05, "sprawl_index": -0.1},
    }
    selected = _future_label(assumptions.get("future_mobility", "hybrid_work"))
    return {
        "perspective": perspective_label, "perspective_key": perspective,
        "perspective_note": ("Predict the future, then provide capacity and services for it "
                             "- the strategic-planning stance of the CIVE70120 futures."),
        "futures": list(FUTURE_MOBILITY_FUTURES),
        "dimensions": list(FUTURE_MOBILITY_DIMENSIONS),
        "matrix": matrix, "factors": factors, "selected": selected,
        "summary": {f: matrix[f]["Travel demand"] for f in FUTURE_MOBILITY_FUTURES},
    }


DEFAULT_OBJECTIVES = (
    "Improve public transport accessibility",
    "Support housing and employment growth",
    "Shift trips from car to public transport",
    "Improve access for deprived and car-free households",
    "Deliver value for money",
)
_STAKEHOLDER_DEFAULTS = {"interest": 3, "influence": 3, "position": 0,
                         "mitigation": "Monitor and report through the assurance gates.",
                         "five_case": "Management", "ast_area": "Social - Accessibility",
                         "objective_support": {}}
DEFAULT_STAKEHOLDERS = [
    {"name": "Transport authority (sponsor)", "interest": 5, "influence": 5, "position": 1,
     "mitigation": "Sponsor; align with the authority's transport strategy.",
     "five_case": "Strategic", "ast_area": "Public accounts - Exchequer"},
    {"name": "Department for Transport", "interest": 5, "influence": 5, "position": 1,
     "mitigation": "Green Book assurance gates; TEE and AMCB scrutiny.",
     "five_case": "Economic", "ast_area": "Economy - Wider impacts"},
    {"name": "Mayor / Combined Authority", "interest": 4, "influence": 5, "position": 1,
     "mitigation": "Align with the regional spatial plan and housing targets.",
     "five_case": "Strategic", "ast_area": "Economy - Regeneration"},
    {"name": "Local councils", "interest": 4, "influence": 4, "position": 0,
     "mitigation": "Co-design highway works; section 278 agreements.",
     "five_case": "Commercial", "ast_area": "Social - Severance"},
    {"name": "Residents near works", "interest": 5, "influence": 2, "position": -1,
     "mitigation": "Construction liaison, noise mitigation and compensation.",
     "five_case": "Management", "ast_area": "Environment - Noise"},
    {"name": "Car-free and low-income households", "interest": 5, "influence": 2, "position": 1,
     "mitigation": "Keep fares affordable; protect feeder bus access.",
     "five_case": "Economic", "ast_area": "Social - Affordability"},
    {"name": "Disabled and accessibility groups", "interest": 4, "influence": 3, "position": 0,
     "mitigation": "Step-free access audit; co-design with the access panel.",
     "five_case": "Economic", "ast_area": "Social - Accessibility"},
    {"name": "Businesses and developers", "interest": 3, "influence": 3, "position": 1,
     "mitigation": "Opportunity-area growth case; developer contributions.",
     "five_case": "Financial", "ast_area": "Economy - Regeneration"},
    {"name": "Unions and workforce", "interest": 3, "influence": 3, "position": 0,
     "mitigation": "Workforce transition plan; pay and conditions.",
     "five_case": "Management", "ast_area": "Social - Journey quality and security"},
    {"name": "Emergency services", "interest": 2, "influence": 2, "position": 0,
     "mitigation": "Maintain blue-light access during construction.",
     "five_case": "Commercial", "ast_area": "Environment - Accidents"},
]
_POSITION_LABEL = {1: "Support", 0: "Neutral", -1: "Oppose"}


def stakeholder_alignment(stakeholders: list[dict] | None = None,
                          objectives: list[str] | None = None) -> dict:
    """CIVE70120 governance: Madrid-Plan-A style Stakeholder Alignment &
    Mitigation matrix mapped into the DfT Five Cases and the AST.

    Each stakeholder row carries interest, influence, position (-1/0/+1), an
    influence-weighted alignment score, a mitigation and the Five Case / AST
    impact area it reports through.
    """
    objectives = list(objectives or DEFAULT_OBJECTIVES)
    if stakeholders is None:
        records = [dict(r) for r in DEFAULT_STAKEHOLDERS]
    else:
        by_name = {r["name"]: r for r in DEFAULT_STAKEHOLDERS}
        records = [{**_STAKEHOLDER_DEFAULTS, **by_name.get(s.get("name"), {}), **s}
                   for s in stakeholders]
    columns = ["Stakeholder", "Interest", "Influence", "Position", "Alignment",
               "Mitigation", "Five case", "AST area"]
    rows, matrix, objective_matrix = [], [], []
    for r in records:
        row = {**_STAKEHOLDER_DEFAULTS, **r}
        raw = row["position"]
        if isinstance(raw, str):
            position = {"support": 1, "aligned": 1, "neutral": 0,
                        "oppose": -1, "misaligned": -1}.get(raw.strip().lower(), 0)
        else:
            position = int(raw)
        alignment = int(row["influence"]) * position
        support = row.get("objective_support") or {}
        objective_matrix.append([int(support.get(o, position)) for o in objectives])
        entry = {"stakeholder": row["name"], "interest": int(row["interest"]),
                 "influence": int(row["influence"]), "position": position,
                 "position_label": _POSITION_LABEL.get(position, "Neutral"),
                 "alignment": alignment, "mitigation": row["mitigation"],
                 "five_case": row["five_case"], "ast_area": row["ast_area"]}
        rows.append(entry)
        matrix.append([entry["stakeholder"], entry["interest"], entry["influence"],
                       entry["position_label"], alignment, entry["mitigation"],
                       entry["five_case"], entry["ast_area"]])
    summary = {
        "support": sum(1 for r in rows if r["position"] > 0),
        "neutral": sum(1 for r in rows if r["position"] == 0),
        "oppose": sum(1 for r in rows if r["position"] < 0),
        "alignment_score": sum(r["alignment"] for r in rows),
        "priority": [r["stakeholder"] for r in rows
                     if r["position"] < 0 and r["influence"] >= 3] or
                    [r["stakeholder"] for r in rows if r["position"] < 0],
    }
    five_cases: dict[str, list[str]] = {}
    for r in rows:
        five_cases.setdefault(r["five_case"], []).append(r["stakeholder"])
    return {
        "perspective": "Stakeholder Alignment & Mitigation (Madrid Plan A)",
        "objectives": objectives, "columns": columns, "matrix": matrix, "rows": rows,
        "objective_matrix": objective_matrix,
        "five_cases": five_cases,
        "ast": [{"area": r["ast_area"],
                 "assessment": f"Stakeholder alignment: {r['stakeholder']} ({r['position_label']}).",
                 "direction": "Beneficial" if r["alignment"] > 0 else (
                     "Adverse" if r["alignment"] < 0 else "Neutral")}
                for r in rows],
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Main appraisal
# ---------------------------------------------------------------------------
def _leg_matrix(model, attr: str, fill: float, purpose: str = "commute") -> np.ndarray:
    zids = [z["id"] for z in model.zones]
    idx = {z: i for i, z in enumerate(zids)}
    out = np.full((len(zids), len(zids), len(MODES)), fill)
    for m, mode in enumerate(MODES):
        for (o, d), leg in model.legs.get(purpose, {}).get(mode, {}).items():
            if o in idx and d in idx and leg.available:
                out[idx[o], idx[d], m] = getattr(leg, attr)
    return out


def _match_mode_axis(arr: np.ndarray, width: int) -> np.ndarray:
    """Pad or trim a (..., mode) array to the demand mode axis.

    The opt-in nested-active demand adds walk as an extra alternative after the
    core modes, so fare/distance matrices built from ``MODES`` need zero padding
    before they are multiplied by demand arrays.
    """
    arr = np.asarray(arr, dtype=float)
    if arr.shape[-1] == width:
        return arr
    if arr.shape[-1] > width:
        return arr[..., :width]
    pad = np.zeros(arr.shape[:-1] + (width - arr.shape[-1],))
    return np.concatenate([arr, pad], axis=-1)


def appraise(scenario: dict, demand: DemandResult, base_model, scheme_model,
             equity_flags: list[dict] | None = None) -> dict:
    equity_flags = equity_flags or []
    assumptions = scenario["assumptions"]
    values = assumptions["values"]
    appraisal = assumptions["appraisal"]
    disc = assumptions["discount"]
    days = float(assumptions["days_per_year"])
    horizon = int(disc["horizon_years"])
    curriculum = assumptions.get("curriculum", {}) or {}
    lam = float(values["logit_lambda"])
    beta_ls = float(values.get("logsum_beta", lam))
    income_effect = float(curriculum.get("income_effect", 0.0))
    # shortcut: income proxy is the IMD decile (10 = least deprived); upgrade
    # when household income is part of the scenario evidence.
    imd = np.array([float(z.get("imd_decile", 5)) for z in base_model.zones])
    income_proxy = 0.5 * (imd[:, None] + imd[None, :])
    cv_by_purpose: dict[str, dict] = {}
    c0_samples: list[np.ndarray] = []
    c1_samples: list[np.ndarray] = []
    growth = float(appraisal["demand_growth_pct_per_year"]) / 100.0
    ramp = ramp_profile(horizon, appraisal.get("ramp_up", [1.0]))
    df = discount_factors(horizon_years=horizon, schedule=discount_schedule(disc))

    n = len(demand.zone_ids)
    user_by_purpose_daily = {p: 0.0 for p in PURPOSES}
    revenue_daily = {p: 0.0 for p in PURPOSES}
    revenue_base_daily = revenue_scheme_daily = 0.0
    fare_base_w = fare_scheme_w = 0.0
    car_vkm_base = car_vkm_scheme = 0.0
    zone_cs = np.zeros(n)
    fare0 = {p: _leg_matrix(base_model, "fare", 0.0, p) for p in PURPOSES}
    fare1 = {p: _leg_matrix(scheme_model, "fare", 0.0, p) for p in PURPOSES}
    car_dist = _leg_matrix(base_model, "distance_km", 0.0, "commute")
    occupancy = float(values["car_occupancy"])
    car_col = mode_index("car")
    rail_col, bus_col = mode_index("rail"), mode_index("bus")
    cycle_col = mode_index("cycle")
    car_vkm_scheme_ms = 0.0
    car_vkm_scheme_induced = 0.0

    # WebTAG A5.1 active-mode appraisal ------------------------------------------------
    cycle_idx = {zid: i for i, zid in enumerate(demand.zone_ids)}
    cycle_dist = _leg_matrix(base_model, "distance_km", 0.0, "commute")
    cycle_segregated = np.zeros((n, n))
    for (o, d), leg in scheme_model.legs.get("commute", {}).get("cycle", {}).items():
        if o in cycle_idx and d in cycle_idx and leg.available and (
                leg.services or float(getattr(leg, "ivt_weight", 1.0)) < 1.0):
            cycle_segregated[cycle_idx[o], cycle_idx[d]] = 1.0
    cycle_km_base = cycle_km_scheme = cycle_km_segregated = 0.0
    cycle_user_daily = 0.0
    cycle_vkm_avoided = 0.0
    cycle_health_daily = {p: 0.0 for p in PURPOSES}
    cycle_safety_daily = {p: 0.0 for p in PURPOSES}
    # A5.1 walking appraisal: access/egress walking to stops, opt-in per scenario.
    walk_speed = float(values["walk_speed_kmh"] if values.get("walk_speed_kmh") is not None
                       else parameter("values.defaults.walk_speed_kmh"))
    walking_enabled = bool(curriculum.get("walking_appraisal", False))
    walk_km_base_by_purpose = {p: 0.0 for p in PURPOSES}
    walk_km_scheme_by_purpose = {p: 0.0 for p in PURPOSES}
    walk_health_rate = float(values["health_gbp_per_walk_km"]
                             if values.get("health_gbp_per_walk_km") is not None
                             else parameter("values.defaults.health_gbp_per_walk_km"))
    walk_casualty_rate = float(values["walk_casualty_gbp_per_km"]
                               if values.get("walk_casualty_gbp_per_km") is not None
                               else parameter("values.defaults.walk_casualty_gbp_per_km"))
    health_rate = float(values["health_gbp_per_cycle_km"]
                        if values.get("health_gbp_per_cycle_km") is not None
                        else parameter("values.defaults.health_gbp_per_cycle_km"))
    casualty_rate = float(values["cycle_casualty_gbp_per_km"]
                          if values.get("cycle_casualty_gbp_per_km") is not None
                          else parameter("values.defaults.cycle_casualty_gbp_per_km"))
    safety_factor = cycle_safety_factor(scenario.get("_healthy_streets"))
    collisions = (scenario.get("context") or {}).get("collisions") or {}
    collision_factor = 1.0 + float(collisions.get("cycle", 0) or 0) / max(
        float(collisions.get("total", 0) or 0), 1.0)

    for purpose in PURPOSES:
        arr = demand.purposes[purpose]["arrays"]
        T0, T1 = arr["T0"], arr["T1"]
        T0m = T0[:, :, None] * arr["p0"]
        T1m = T1[:, :, None] * arr["p1"]
        cs = arr["cs_ij"]
        user_by_purpose_daily[purpose] = float(cs.sum())
        # Revenue: transit fares only (car costs are private running costs).
        rev0 = T0m * _match_mode_axis(fare0[purpose], T0m.shape[2])
        rev1 = T1m * _match_mode_axis(fare1[purpose], T1m.shape[2])
        rev0_p = float(rev0[:, :, rail_col].sum() + rev0[:, :, bus_col].sum())
        rev1_p = float(rev1[:, :, rail_col].sum() + rev1[:, :, bus_col].sum())
        revenue_base_daily += rev0_p
        revenue_scheme_daily += rev1_p
        revenue_daily[purpose] = rev1_p - rev0_p
        fare_base_w += float(T0m.sum())
        fare_scheme_w += float(T1m.sum())
        # Car vehicle-km (person-km / occupancy).  The externality is measured
        # for the mode-shift effect at base OD totals; car-km from induced
        # demand is reported separately and appraised with land-use effects.
        car_vkm_base += float((T0m[:, :, car_col] * car_dist[:, :, car_col]).sum()) / occupancy
        car_vkm_scheme += float((T1m[:, :, car_col] * car_dist[:, :, car_col]).sum()) / occupancy
        shifted_car = (T0[:, :, None] * arr["p1"])[:, :, car_col]
        car_vkm_scheme_ms += float((shifted_car * car_dist[:, :, car_col]).sum()) / occupancy
        car_vkm_scheme_induced += float(((T1m[:, :, car_col] - shifted_car)
                                        * car_dist[:, :, car_col]).sum()) / occupancy
        # A5.1: cycle demand, health, safety and the car-km avoided by cycling.
        km0_p = float((T0m[:, :, cycle_col] * cycle_dist[:, :, cycle_col]).sum())
        km1_p = float((T1m[:, :, cycle_col] * cycle_dist[:, :, cycle_col]).sum())
        km_seg_p = float((T1m[:, :, cycle_col] * cycle_dist[:, :, cycle_col]
                          * cycle_segregated).sum())
        cycle_km_base += km0_p
        cycle_km_scheme += km1_p
        cycle_km_segregated += km_seg_p
        with np.errstate(invalid="ignore"):
            cycle_delta = (arr["c0"][:, :, cycle_col] - arr["c1"][:, :, cycle_col])
        cycle_user_daily += float(np.nansum(
            0.5 * (T0m[:, :, cycle_col] + T1m[:, :, cycle_col]) * cycle_delta))
        cycle_health_daily[purpose] = (km1_p - km0_p) * health_rate
        seg_share_p = km_seg_p / km1_p if km1_p > 0 else 0.0
        risk_scheme = casualty_rate * (1.0 - 0.75 * seg_share_p) * safety_factor
        cycle_safety_daily[purpose] = ((casualty_rate * km0_p - risk_scheme * km1_p)
                                       * collision_factor)
        if walking_enabled:
            transit = [rail_col, bus_col]
            walk0 = _leg_matrix(base_model, "walk_min", 0.0, purpose)
            walk1 = _leg_matrix(scheme_model, "walk_min", 0.0, purpose)
            walk_km_base_by_purpose[purpose] += float(
                (T0m[:, :, transit] * walk0[:, :, transit]).sum()) / 60.0 * walk_speed
            walk_km_scheme_by_purpose[purpose] += float(
                (T1m[:, :, transit] * walk1[:, :, transit]).sum()) / 60.0 * walk_speed
        car_km_cut = float((np.maximum(T0m[:, :, car_col] - T1m[:, :, car_col], 0.0)
                            * car_dist[:, :, car_col]).sum()) / occupancy
        cycle_gain = float(np.maximum(arr["p1"][:, :, cycle_col]
                                      - arr["p0"][:, :, cycle_col], 0.0).sum())
        all_gain = float(np.maximum(arr["p1"] - arr["p0"], 0.0).sum())
        cycle_vkm_avoided += car_km_cut * (cycle_gain / all_gain if all_gain > 0 else 0.0)
        # Allocate OD surplus to zones 50/50 for the map.
        zone_cs += 0.5 * (cs.sum(axis=1) + cs.sum(axis=0))
        # CIVE70120 welfare: exact log-sum CV against the Rule of a Half.
        # Both take the per-mode cost stack; C0/C1 are already logsummed.
        cv_by_purpose[purpose] = rule_of_half_comparison(
            T0, T1, arr["c0"], arr["c1"], lam, beta_ls,
            income=income_proxy, income_effect=income_effect)
        c0_samples.append(arr["C0"][np.isfinite(arr["C0"])])
        c1_samples.append(arr["C1"][np.isfinite(arr["C1"])])

    user_total_daily = sum(user_by_purpose_daily.values())
    revenue_delta_daily = revenue_scheme_daily - revenue_base_daily
    # Mode-shift attribution: scheme car-km is evaluated with scheme mode
    # shares at base OD totals, so the externality is the policy effect rather
    # than the land-use-driven change in the OD distribution.
    car_vkm_scheme_adj = car_vkm_scheme_ms
    car_vkm_change = car_vkm_scheme_ms - car_vkm_base
    car_vkm_change_pct = (car_vkm_change / car_vkm_base * 100.0) if car_vkm_base > 0 else 0.0
    fare_change_pct = ((revenue_scheme_daily / max(fare_scheme_w, 1e-9))
                       / max(revenue_base_daily / max(fare_base_w, 1e-9), 1e-9) - 1.0) * 100.0

    # Annual streams (GBP, not millions) -------------------------------------------------
    construction = max(1, int(appraisal["construction_years"]))
    # Benefits and operating costs start when the scheme opens, not in year 1.
    operating = (np.arange(horizon) >= construction).astype(float)
    demand_factor = (1.0 + growth) ** np.arange(horizon) * ramp
    operating_factor = demand_factor * operating
    # TAG A1.3: values of time grow 1.5%/yr in real terms from the appraisal
    # year. The switch keeps the published benchmarks on their old basis.
    vot_growth = float(values["vot_growth_per_year"]
                       if values.get("vot_growth_per_year") is not None
                       else parameter("values.vot_growth_per_year"))
    vot_factor = ((1.0 + vot_growth) ** np.arange(horizon)
                  if appraisal.get("vot_uprating") else np.ones(horizon))
    user_stream = user_total_daily * days * operating_factor * vot_factor
    rev_stream = revenue_delta_daily * days * operating_factor
    ext_units = appraisal["externality_gbp_per_vkm"]
    ext_daily = {k: -car_vkm_change * float(v) for k, v in ext_units.items()}
    ext_streams = {k: v * days * operating_factor for k, v in ext_daily.items()}
    # TAG A3 carbon: value each year's car-km change with the A3.4.1 path.
    base_year = int(appraisal.get("price_base", 2026))
    carbon_years = list(range(base_year + 1, base_year + horizon + 1))
    carbon_vkm_saved = -car_vkm_change * days * operating_factor  # positive = car-km saved
    carbon_enabled = bool(appraisal.get("carbon_enabled", True))
    if carbon_enabled:
        ext_streams["ghg"] = np.array(
            [carbon_vkm_saved[y] * emissions_tonnes(1.0) * carbon_price(year)
             for y, year in enumerate(carbon_years)])
    ext_stream = sum(ext_streams.values()) if ext_streams else np.zeros(horizon)
    # A5.1 zero-tailpipe savings: the car-km attributed to the cycle shift,
    # valued at the same externality rates already counted in ext_stream.
    cycle_ext_daily = {k: cycle_vkm_avoided * float(ext_units.get(k, 0.0))
                       for k in ("ghg", "air_quality", "noise", "congestion")}
    walk_health_daily = {p: ((walk_km_scheme_by_purpose[p] - walk_km_base_by_purpose[p])
                             * walk_health_rate if walking_enabled else 0.0)
                         for p in PURPOSES}
    walk_safety_daily = {p: ((walk_km_base_by_purpose[p] - walk_km_scheme_by_purpose[p])
                             * walk_casualty_rate if walking_enabled else 0.0)
                         for p in PURPOSES}
    health_daily = sum(cycle_health_daily.values()) + sum(walk_health_daily.values())
    safety_daily = sum(cycle_safety_daily.values()) + sum(walk_safety_daily.values())
    health_stream = np.full(horizon, health_daily * days) * operating_factor
    safety_stream = np.full(horizon, safety_daily * days) * operating_factor

    capex_total_m = float(appraisal["capex_m"]) * (1.0 + float(appraisal["optimism_bias_pct"]) / 100.0)
    risk = risk_register(list(appraisal.get("risk_register") or []))
    capex_total_m += risk["expected_m"]
    # TAG A1.2 Table 7 check: informational, it never changes the uplift above.
    cost_checks = optimism_bias_check(
        float(appraisal["optimism_bias_pct"]),
        scheme_type=str(appraisal.get("scheme_type") or "roads"),
        stage=str(appraisal.get("bc_stage") or "obc"))
    capex_stream = np.zeros(horizon)
    for y in range(1, min(construction, horizon) + 1):
        capex_stream[y - 1] += capex_total_m * 1e6 / construction
    opex_stream = np.full(horizon, float(appraisal["opex_m_per_year"]) * 1e6)
    opex_stream *= (1.0 + growth) ** np.arange(horizon) * 0.5 + 0.5
    opex_stream *= operating

    pv_user = _pv(user_stream, df)
    pv_rev = _pv(rev_stream, df)
    pv_ext = _pv(ext_stream, df)
    pv_health = _pv(health_stream, df)
    pv_safety = _pv(safety_stream, df)
    pv_capex = _pv(capex_stream, df)
    pv_opex = _pv(opex_stream, df)
    pv_benefits = pv_user + pv_rev + pv_ext + pv_health + pv_safety
    pv_costs = pv_capex + pv_opex
    bcr = _bcr_from_pv(pv_user + pv_health + pv_safety, pv_rev, pv_ext, pv_capex, pv_opex)
    annual = []
    for y in range(horizon):
        annual.append({
            "year": y + 1, "discount_factor": round(float(df[y]), 6),
            "user_benefit_m": round(user_stream[y] / 1e6, 4),
            "fare_revenue_m": round(rev_stream[y] / 1e6, 4),
            "externalities_m": round(ext_stream[y] / 1e6, 4),
            "capex_m": round(capex_stream[y] / 1e6, 4),
            "opex_m": round(opex_stream[y] / 1e6, 4),
            "active_travel_m": round((health_stream[y] + safety_stream[y]) / 1e6, 4),
        })

    # TEE -------------------------------------------------------------------------------
    purpose_pv = {p: _pv(np.full(horizon, user_by_purpose_daily[p] * days)
                         * operating_factor * vot_factor, df)
                  for p in PURPOSES}
    purpose_rev_pv = {p: _pv(np.full(horizon, revenue_daily[p] * days) * operating_factor, df)
                      for p in PURPOSES}
    cycle_active_pv = {p: _pv(np.full(horizon, (cycle_health_daily[p]
                                                + cycle_safety_daily[p]) * days)
                              * operating_factor, df) for p in PURPOSES}
    walk_active_pv = {p: _pv(np.full(horizon, (walk_health_daily[p]
                                               + walk_safety_daily[p]) * days)
                             * operating_factor, df) for p in PURPOSES}
    tee_rows = []
    for p in PURPOSES:
        tee_rows.append({"line_item": f"User benefits - {p}", "business": round(purpose_pv[p] / 1e6, 4) if p == "business" else 0.0,
                         "commuter": round(purpose_pv[p] / 1e6, 4) if p == "commute" else 0.0,
                         "leisure": round(purpose_pv[p] / 1e6, 4) if p == "leisure" else 0.0,
                         "total": round(purpose_pv[p] / 1e6, 4)})
        tee_rows.append({"line_item": f"Active travel (cycle) - {p}",
                         "business": round(cycle_active_pv[p] / 1e6, 4) if p == "business" else 0.0,
                         "commuter": round(cycle_active_pv[p] / 1e6, 4) if p == "commute" else 0.0,
                         "leisure": round(cycle_active_pv[p] / 1e6, 4) if p == "leisure" else 0.0,
                         "total": round(cycle_active_pv[p] / 1e6, 4)})
        if walking_enabled:
            tee_rows.append({"line_item": f"Active travel (walking) - {p}",
                             "business": round(walk_active_pv[p] / 1e6, 4) if p == "business" else 0.0,
                             "commuter": round(walk_active_pv[p] / 1e6, 4) if p == "commute" else 0.0,
                             "leisure": round(walk_active_pv[p] / 1e6, 4) if p == "leisure" else 0.0,
                             "total": round(walk_active_pv[p] / 1e6, 4)})
    tee_rows.append({"line_item": "Fare revenue (transfer)", "business": round(purpose_rev_pv["business"] / 1e6, 4),
                     "commuter": round(purpose_rev_pv["commute"] / 1e6, 4),
                     "leisure": round(purpose_rev_pv["leisure"] / 1e6, 4),
                     "total": round(sum(purpose_rev_pv.values()) / 1e6, 4)})
    tee_rows.append({"line_item": "Operating costs", "business": 0.0, "commuter": 0.0, "leisure": 0.0,
                     "total": round(-pv_opex / 1e6, 4)})
    tee_rows.append({"line_item": "Capital costs", "business": 0.0, "commuter": 0.0, "leisure": 0.0,
                     "total": round(-pv_capex / 1e6, 4)})
    tee_total = {
        "business": round(sum(r["business"] for r in tee_rows), 4),
        "commuter": round(sum(r["commuter"] for r in tee_rows), 4),
        "leisure": round(sum(r["leisure"] for r in tee_rows), 4),
        "total": round(sum(r["total"] for r in tee_rows), 4),
    }

    # Public Accounts -------------------------------------------------------------------
    pa_rows = [
        {"account": "Central Government", "capex": round(-pv_capex / 1e6, 4),
         "opex": round(-pv_opex / 1e6, 4), "fare_revenue": round(pv_rev / 1e6, 4),
         "grant": 0.0, "total": round((-pv_capex - pv_opex + pv_rev) / 1e6, 4)},
        {"account": "Local Government", "capex": 0.0, "opex": 0.0, "fare_revenue": 0.0,
         "grant": 0.0, "total": 0.0},
        {"account": "Private Sector / Operator", "capex": 0.0, "opex": 0.0,
         "fare_revenue": 0.0, "grant": 0.0, "total": 0.0},
    ]
    pa_total = {k: round(sum(r[k] for r in pa_rows), 4)
                for k in ("capex", "opex", "fare_revenue", "grant", "total")}

    # AMCB ------------------------------------------------------------------------------
    ext_pv = {k: _pv(v, df) for k, v in ext_streams.items()}
    amcb_rows = [
        {"category": "Business user benefits", "type": "Benefit", "value_m": round(purpose_pv["business"] / 1e6, 4)},
        {"category": "Commuter & leisure user benefits", "type": "Benefit",
         "value_m": round((purpose_pv["commute"] + purpose_pv["leisure"]) / 1e6, 4)},
        {"category": "Greenhouse gases", "type": "Benefit", "value_m": round(ext_pv.get("ghg", 0.0) / 1e6, 4)},
        {"category": "Air quality", "type": "Benefit", "value_m": round(ext_pv.get("air_quality", 0.0) / 1e6, 4)},
        {"category": "Noise", "type": "Benefit", "value_m": round(ext_pv.get("noise", 0.0) / 1e6, 4)},
        {"category": "Congestion", "type": "Benefit", "value_m": round(ext_pv.get("congestion", 0.0) / 1e6, 4)},
        {"category": "Accidents", "type": "Benefit", "value_m": round(ext_pv.get("accidents", 0.0) / 1e6, 4)},
        {"category": "Physical activity (cycling)", "type": "Benefit", "value_m": round(pv_health / 1e6, 4)},
        {"category": "Safety (active travel)", "type": "Benefit", "value_m": round(pv_safety / 1e6, 4)},
        {"category": "Exchequer fare revenue", "type": "Benefit", "value_m": round(pv_rev / 1e6, 4)},
        {"category": "Capital costs (incl. optimism bias)", "type": "Cost", "value_m": round(-pv_capex / 1e6, 4)},
        {"category": "Operating costs", "type": "Cost", "value_m": round(-pv_opex / 1e6, 4)},
    ]
    amcb_benefits = sum(r["value_m"] for r in amcb_rows if r["type"] == "Benefit")
    amcb_costs = -sum(r["value_m"] for r in amcb_rows if r["type"] == "Cost")
    amcb = {"caption": "Analysis of Monetised Costs and Benefits (AMCB), GBP m PV, 2026 prices",
            "rows": amcb_rows, "benefits_m": round(amcb_benefits, 4),
            "costs_m": round(amcb_costs, 4), "npv_m": round(amcb_benefits - amcb_costs, 4),
            "bcr": round(amcb_benefits / amcb_costs, 4) if amcb_costs > 0 else None}

    # Zone benefits for the map (PV GBP m) -------------------------------------------------
    zone_pv = zone_cs * days * float(np.sum(df * operating_factor)) / 1e6

    # WebTAG Unit A5.1 active-mode appraisal block ------------------------------------------
    cycle_ext_pv = {k: _pv(np.full(horizon, v * days) * operating_factor, df)
                    for k, v in cycle_ext_daily.items()}
    cycle_user_pv = _pv(np.full(horizon, cycle_user_daily * days) * operating_factor, df)
    cycle_health_pv = {p: _pv(np.full(horizon, cycle_health_daily[p] * days)
                              * operating_factor, df) for p in PURPOSES}
    cycle_safety_pv = {p: _pv(np.full(horizon, cycle_safety_daily[p] * days)
                              * operating_factor, df) for p in PURPOSES}
    cycle_block = {
        "enabled": bool(base_model.legs.get("commute", {}).get("cycle")
                        or scheme_model.legs.get("commute", {}).get("cycle")),
        "web_tag_unit": "A5.1 Active modes",
        "share_base": demand.mode_share_base.get("cycle", 0.0),
        "share_scheme": demand.mode_share_scheme.get("cycle", 0.0),
        "km": {"base_daily": round(cycle_km_base, 3),
               "scheme_daily": round(cycle_km_scheme, 3),
               "change_daily": round(cycle_km_scheme - cycle_km_base, 3),
               "segregated_scheme_daily": round(cycle_km_segregated, 3),
               "segregated_share": (round(cycle_km_segregated / cycle_km_scheme, 4)
                                    if cycle_km_scheme > 0 else 0.0)},
        "user_benefit_m": round(cycle_user_pv / 1e6, 4),
        "health_benefit_m": round(pv_health / 1e6, 4),
        "health_gbp_per_cycle_km": health_rate,
        "safety_benefit_m": round(pv_safety / 1e6, 4),
        "casualty_gbp_per_km": casualty_rate,
        "safety_factor": round(safety_factor, 4),
        "collision_context": {"cycle": collisions.get("cycle"),
                              "total": collisions.get("total"),
                              "factor": round(collision_factor, 4)},
        "health_by_purpose_m": {p: round(cycle_health_pv[p] / 1e6, 4) for p in PURPOSES},
        "safety_by_purpose_m": {p: round(cycle_safety_pv[p] / 1e6, 4) for p in PURPOSES},
        "zero_tailpipe_externality_m": {
            **{k: round(v / 1e6, 4) for k, v in cycle_ext_pv.items()},
            "total": round(sum(cycle_ext_pv.values()) / 1e6, 4),
            "note": "Attributed share of the car externality already counted in the AMCB.",
        },
    }

    walk_health_pv = _pv(np.full(horizon, sum(walk_health_daily.values()) * days)
                         * operating_factor, df)
    walk_safety_pv = _pv(np.full(horizon, sum(walk_safety_daily.values()) * days)
                         * operating_factor, df)
    walk_km_base = sum(walk_km_base_by_purpose.values())
    walk_km_scheme = sum(walk_km_scheme_by_purpose.values())
    walking_block = {
        "enabled": walking_enabled,
        "web_tag_unit": "A5.1 Active modes",
        "km": {"base_daily": round(walk_km_base, 3),
               "scheme_daily": round(walk_km_scheme, 3),
               "change_daily": round(walk_km_scheme - walk_km_base, 3)},
        "health_benefit_m": round(walk_health_pv / 1e6, 4),
        "safety_benefit_m": round(walk_safety_pv / 1e6, 4),
        "health_gbp_per_walk_km": walk_health_rate,
        "casualty_gbp_per_km": walk_casualty_rate,
        "walk_speed_kmh": walk_speed,
    }

    # SDI, MC, Tornado ---------------------------------------------------------------------
    access_change_pct = scenario.get("_access_change_pct", 0.0)
    healthy = scenario.get("_healthy_streets")
    trips_change_pct = ((demand.totals["trips_scheme_daily"] - demand.totals["trips_base_daily"])
                        / max(demand.totals["trips_base_daily"], 1e-9) * 100.0)
    sdi = build_sdi(bcr, fare_change_pct, access_change_pct, car_vkm_change_pct,
                    trips_change_pct, equity_flags, healthy_streets=healthy,
                    cycle=cycle_block, zones=base_model.zones,
                    collisions=(scenario.get("context") or {}).get("collisions"),
                    safety=_casualty_risk_block(scenario))
    streams = {"user": user_stream, "revenue": rev_stream, "externality": ext_stream,
               "active": health_stream + safety_stream,
               "capex": capex_stream, "opex": opex_stream,
               "optimism_bias": float(appraisal["optimism_bias_pct"]) / 100.0}
    mc = monte_carlo(streams, df)
    tor = tornado(streams, df, bcr)

    # CIVE70120: welfare comparison, EM-DSS, future mobility and stakeholders -----
    cv_daily = sum(v["cv"] for v in cv_by_purpose.values())
    roh_daily = sum(v["rule_of_half"] for v in cv_by_purpose.values())
    cv_pv = _pv(np.full(horizon, cv_daily * days) * operating_factor, df)
    roh_pv = _pv(np.full(horizon, roh_daily * days) * operating_factor, df)
    divergence = ((cv_daily - roh_daily) / abs(roh_daily) * 100.0) if abs(roh_daily) > 1e-9 else 0.0
    cv_block = {
        "by_purpose": cv_by_purpose,
        "cv_gbp_day": round(cv_daily, 2), "rule_of_half_gbp_day": round(roh_daily, 2),
        "cv_m_pv": round(cv_pv / 1e6, 4), "rule_of_half_m_pv": round(roh_pv / 1e6, 4),
        "divergence_pct": round(divergence, 3),
        "flag": bool(abs(divergence) >= 10.0 or any(v["flag"] for v in cv_by_purpose.values())),
        "lambda": lam, "beta": beta_ls, "income_effect": income_effect,
        "income_proxy": "IMD decile reversed, mean-normalised",
        "declining_elasticity": {"enabled": bool(curriculum.get("declining_elasticity"))},
    }
    if curriculum.get("declining_elasticity") and sum(a.size for a in c0_samples) > 0 \
            and sum(a.size for a in c1_samples) > 0:
        c0_mean = float(np.mean(np.concatenate(c0_samples)))
        c1_mean = float(np.mean(np.concatenate(c1_samples)))
        eps0 = float(declining_elasticity(c0_mean))
        eps1 = float(declining_elasticity(c1_mean))
        cv_block["declining_elasticity"].update({
            "eps_base": round(eps0, 4), "eps_scheme": round(eps1, 4),
            "ratio": round(eps1 / eps0, 4) if eps0 else None,
            "note": "Fouquet declining elasticity: demand response weakens as costs rise."})

    npv_block = {"benefits_m": round(pv_benefits / 1e6, 4), "costs_m": round(pv_costs / 1e6, 4),
                 "net_m": round((pv_benefits - pv_costs) / 1e6, 4), "bcr": round(bcr, 4)}
    carbon_block = (carbon_summary(carbon_vkm_saved, carbon_years, df,
                                   npv_m=float(npv_block["net_m"]))
                    if carbon_enabled else {"enabled": False,
                                            "reason": "appraisal.carbon_enabled is false"})
    future_mobility = future_mobility_matrix(curriculum)
    stakeholders = stakeholder_alignment()
    stakeholder_summary = stakeholders["summary"]
    sdi_scores = [s for row in sdi["matrix"] for s in row]
    mcda_scores = {
        "Scheme": {
            "Economic efficiency": float(max(0.0, min(5.0, bcr))),
            "Distributional equity": float(max(0.0, min(5.0, 3.0 + (np.mean(sdi_scores) if sdi_scores else 0.0)))),
            "Accessibility": float(max(0.0, min(5.0, 3.0 + access_change_pct))),
            "Risk": float(max(0.0, min(5.0, mc["prob_bcr_gt_1"] * 5.0))),
            "Stakeholder support": float(max(0.0, min(
                5.0, 2.5 + stakeholder_summary["alignment_score"] / 2.0))),
        },
        "Do minimum": {"Economic efficiency": 1.0, "Distributional equity": 3.0,
                       "Accessibility": 3.0, "Risk": 2.5, "Stakeholder support": 2.5},
    }
    emdss = emdss_appraisal({**npv_block, "bcr": bcr}, mc, {
        "mode": curriculum.get("mcda_mode", "basic"),
        "criteria": list(EMDSS_CRITERIA), "scores": mcda_scores,
        "pairwise": EMDSS_PAIRWISE, "ranking": list(EMDSS_CRITERIA),
    })
    five_cases = {
        "strategic": [
            {"assessment": "Future mobility",
             "evidence": f"{future_mobility['perspective']}; selected future: "
                         f"{future_mobility['selected']}."},
            {"assessment": "Stakeholder alignment",
             "evidence": f"{stakeholder_summary['support']} support, "
                         f"{stakeholder_summary['neutral']} neutral, "
                         f"{stakeholder_summary['oppose']} oppose; weighted alignment "
                         f"{stakeholder_summary['alignment_score']:+d}."},
        ],
        "economic": [
            {"assessment": "Exact log-sum CV vs Rule of Half",
             "evidence": f"CV {cv_pv / 1e6:,.1f} GBP m PV vs Rule of Half "
                         f"{roh_pv / 1e6:,.1f} GBP m PV ({divergence:+.1f}%)."},
            {"assessment": "FRA Monte Carlo",
             "evidence": f"P(BCR>1) = {mc['prob_bcr_gt_1']:.1%}, "
                         f"P(BCR>2) = {mc['prob_bcr_gt_2']:.1%}, P50 BCR {mc['p50']:.2f}."},
        ],
        "commercial": [
            {"assessment": "Delivery stakeholders",
             "evidence": ", ".join(stakeholders["five_cases"].get("Commercial", [])) or "None."},
        ],
        "financial": [
            {"assessment": "Funding stakeholders",
             "evidence": ", ".join(stakeholders["five_cases"].get("Financial", [])) or "None."},
        ],
        "management": [
            {"assessment": "EM-DSS MCDA",
             "evidence": f"{emdss['mcda']['mode']} mode ranking: "
                         f"{' > '.join(emdss['mcda']['ranking'])}; recommendation "
                         f"{emdss['recommendation']}."},
            {"assessment": "Stakeholder mitigation",
             "evidence": "; ".join(f"{r['stakeholder']}: {r['mitigation']}"
                                   for r in stakeholders["rows"] if r["position"] < 0)
                         or "None."},
        ],
    }

    framework = str(appraisal.get("vfm_framework", "2024"))
    vfm_block = vfm_summary(bcr, framework=framework)

    return {
        "npv": npv_block,
        "user_benefits_m": {p: round(purpose_pv[p] / 1e6, 4) for p in PURPOSES}
                           | {"total": round(sum(purpose_pv.values()) / 1e6, 4)},
        "revenue_m": round(pv_rev / 1e6, 4),
        "externality_m": {k: round(v / 1e6, 4) for k, v in ext_pv.items()}
                         | {"total": round(sum(ext_pv.values()) / 1e6, 4)},
        "carbon": carbon_block,
        "costs_m": {"capex_gross_m": float(appraisal["capex_m"]),
                    "optimism_bias_m": round(float(appraisal["capex_m"]) * float(appraisal["optimism_bias_pct"]) / 100.0, 4),
                    "risk_register_m": risk["expected_m"],
                    "capex_total_m": round(capex_total_m, 4),
                    "opex_m": round(pv_opex / 1e6, 4),
                    "total_m": round(pv_costs / 1e6, 4)},
        "risk_register": risk,
        "cost_checks": cost_checks,
        "vfm": vfm_block["category"],
        "vfm_detail": vfm_block,
        "tee": {"caption": "Transport Economic Efficiency (TEE), GBP m PV, 2026 prices",
                "columns": ["Line item", "Business", "Commuter", "Leisure", "Total"],
                "rows": tee_rows, "total": tee_total},
        "public_accounts": {"caption": "Public Accounts, GBP m PV, 2026 prices",
                            "columns": ["Account", "Capex", "Opex", "Fare revenue", "Grant", "Total"],
                            "rows": pa_rows, "total": pa_total},
        "amcb": amcb,
        "sdi": sdi,
        "healthy_streets": healthy,
        "monte_carlo": mc,
        "tornado": tor,
        "annual": annual,
        "annual_summary": {"discounted_benefits_m": round(pv_benefits / 1e6, 4),
                           "discounted_costs_m": round(pv_costs / 1e6, 4)},
        "car_vkm": {"base_daily": round(car_vkm_base, 2), "scheme_daily": round(car_vkm_scheme_adj, 2),
                    "change_daily": round(car_vkm_change, 2), "change_pct": round(car_vkm_change_pct, 3),
                    "induced_daily": round(car_vkm_scheme_induced, 2),
                    "full_scheme_daily": round(car_vkm_scheme, 2)},
        "cycle": cycle_block,
        "walking": walking_block,
        "zone_benefit_m": {zid: round(float(zone_pv[i]), 6) for i, zid in enumerate(demand.zone_ids)},
        "fare_change_pct": round(fare_change_pct, 3),
        "trips_change_pct": round(trips_change_pct, 3),
        "price_base": int(appraisal.get("price_base", 2026)),
        "days_per_year": int(days),
        "horizon_years": horizon,
        "discount": {"vintage": disc.get("vintage"),
                     "segments": discount_segments(discount_schedule(disc), horizon),
                     "horizon_years": horizon},
        "cv": cv_block,
        "emdss": emdss,
        "future_mobility": future_mobility,
        "stakeholders": stakeholders,
        "five_cases": five_cases,
    }


# ---------------------------------------------------------------------------
# Ethical appraisal lenses and the TAG Unit M4 uncertainty log
# ---------------------------------------------------------------------------
def _weighted_mean(values: np.ndarray, weights: np.ndarray) -> float:
    total = float(weights.sum())
    return float((values * weights).sum() / total) if total > 0 else 0.0


def ethical_appraisal_lenses(zones: list[dict], net_benefit_m: float | None = None,
                             threshold_min: float = 15.0,
                             logsum_threshold: float | None = None) -> dict:
    """Utilitarian, egalitarian and sufficientarian appraisal of the scheme.

    Each zone supplies ``benefit_m`` (PV user benefit), ``population``,
    ``imd_decile``, ``car_ownership``, ``access_min`` (composite access time)
    and optionally ``hansen_scheme`` (log-sum accessibility).

    * Utilitarian: total and per-capita net surplus.
    * Egalitarian: Gini of per-capita benefit and the share of benefits that
      reach the most deprived population quintile (IMD deciles 1-2).
    * Sufficientarian: share of zones and population meeting the 15-minute
      access threshold and the log-sum threshold, plus a motility score
      (0..1 capability index from access, car ownership and income proxy).
    """
    if not zones:
        return {"utilitarian": {}, "egalitarian": {}, "sufficientarian": {}}
    pops = np.array([max(float(z.get("population", 0.0)), 0.0) for z in zones])
    benefits = np.array([float(z.get("benefit_m", 0.0) or 0.0) for z in zones])
    imd = np.array([int(z.get("imd_decile", 5)) for z in zones])
    access = np.array([float(z["access_min"]) if z.get("access_min") is not None else math.inf
                       for z in zones])
    car = np.clip(np.array([float(z.get("car_ownership", 0.0)) for z in zones]), 0.0, 1.0)
    hansen = np.array([float(z.get("hansen_scheme", 0.0) or 0.0) for z in zones])
    # benefit_m is GBP millions, population is persons: per-capita in GBP.
    per_capita = np.divide(benefits * 1e6, pops, out=np.zeros_like(benefits), where=pops > 0)
    total_benefit = float(benefits.sum())

    # -- Utilitarian -------------------------------------------------------
    utilitarian = {
        "total_benefit_m": round(total_benefit, 4),
        "net_surplus_m": round(float(net_benefit_m), 4) if net_benefit_m is not None else round(total_benefit, 4),
        "mean_benefit_per_capita_gbp": round(_weighted_mean(per_capita, pops), 2),
        "zones_in_benefit": int((benefits > 0).sum()),
        "zones_in_deficit": int((benefits < 0).sum()),
    }

    # -- Egalitarian -------------------------------------------------------
    # Bottom quintile = the most deprived 20% by IMD (deciles 1-2).
    bottom = imd <= 2
    bottom_benefit = float(benefits[bottom].sum())
    bottom_pop = float(pops[bottom].sum())
    egalitarian = {
        "gini_per_capita_benefit": round(gini(per_capita, pops), 4),
        "bottom_quintile_benefit_share": (round(bottom_benefit / total_benefit, 4)
                                          if total_benefit > 0 else None),
        "bottom_quintile_population_share": (round(bottom_pop / float(pops.sum()), 4)
                                             if pops.sum() > 0 else 0.0),
        "bottom_quintile_mean_benefit_per_capita_gbp": round(
            _weighted_mean(per_capita[bottom], pops[bottom]) if bottom.any() else 0.0, 2),
        "bottom_quintile_mean_imd_decile": round(
            _weighted_mean(imd[bottom].astype(float), pops[bottom]) if bottom.any() else 0.0, 2),
    }

    # -- Sufficientarian ---------------------------------------------------
    finite_access = np.isfinite(access)
    meets_15 = finite_access & (access <= threshold_min)
    if logsum_threshold is None and hansen.size and float(hansen.max()) > 0:
        logsum_threshold = 0.5 * float(hansen.max())
    meets_logsum = (hansen >= logsum_threshold) if logsum_threshold is not None else np.zeros_like(hansen, dtype=bool)
    access_score = np.where(finite_access,
                            np.minimum(1.0, threshold_min / np.maximum(access, 1e-9)), 0.0)
    income_score = np.clip((imd - 1) / 9.0, 0.0, 1.0)
    motility = 0.4 * access_score + 0.3 * car + 0.3 * income_score
    deprived = imd <= 2
    sufficientarian = {
        "threshold_min": float(threshold_min),
        "pct_zones_meeting_15min": round(float(meets_15.mean()), 4),
        "pct_population_meeting_15min": round(
            float(pops[meets_15].sum() / pops.sum()) if pops.sum() > 0 else 0.0, 4),
        "median_access_min": round(float(np.median(access[finite_access])), 2) if finite_access.any() else None,
        "logsum_threshold": round(float(logsum_threshold), 4) if logsum_threshold is not None else None,
        "pct_zones_meeting_logsum": round(float(meets_logsum.mean()), 4),
        "motility_score": round(_weighted_mean(motility, pops), 4),
        "bottom_quintile_motility": round(
            _weighted_mean(motility[deprived], pops[deprived]) if deprived.any() else 0.0, 4),
        "motility_definition": "0.4*access(within threshold) + 0.3*car ownership + 0.3*income proxy (IMD decile)",
    }
    return {"utilitarian": utilitarian, "egalitarian": egalitarian,
            "sufficientarian": sufficientarian}


def _cas_bcr(appraisal: dict | None) -> dict:
    if not appraisal:
        return {}
    mc = appraisal.get("monte_carlo", {}) or {}
    return {"low": mc.get("p5"), "central": mc.get("p50"), "high": mc.get("p95")}


def uncertainty_log(scenario: dict, appraisal: dict | None = None) -> dict:
    """TAG Unit M4 uncertainty log, classified into the three TAG groups.

    * Model Parameter Error - statistical and parameter uncertainty;
    * National Demand Growth - Common Analytical Scenarios (CAS);
    * Local Dependent-Development Risk - local land-use and delivery risk.
    """
    assumptions = scenario.get("assumptions", {})
    values = assumptions.get("values", {})
    ap = assumptions.get("appraisal", {})
    growth = float(ap.get("demand_growth_pct_per_year", 0.0))
    land = ap.get("land_use_growth", {}) or {}
    cas = _cas_bcr(appraisal)
    tornado = {row.get("parameter"): row for row in (appraisal or {}).get("tornado", [])}
    entries: list[dict] = []
    counters = {"MPE": 0, "NDG": 0, "LDD": 0}

    def add(code: str, category: str, risk: str, source: str, distribution: str,
            range_text: str, mitigation: str, owner: str, status: str = "Open",
            bcr_anchor: dict | None = None) -> None:
        counters[code] += 1
        entries.append({
            "id": f"U-{code}-{counters[code]:02d}",
            "category": category, "risk": risk, "source": source,
            "distribution": distribution, "range": range_text,
            "bcr_anchor": bcr_anchor or {}, "mitigation": mitigation,
            "owner": owner, "status": status,
        })

    # -- Model Parameter Error ---------------------------------------------
    vot = tornado.get("Value of time")
    add("MPE", "Model Parameter Error",
        "Value of time and values of non-working time",
        "WebTAG Unit A1.3 / M2.1 values; Monte Carlo LogNormal(1, 0.15)",
        "LogNormal(mean 1.0, sigma 0.15)",
        f"+/-20% (tornado BCR {vot['low_bcr']:.2f} to {vot['high_bcr']:.2f})" if vot else "+/-20%",
        "Sensitivity test at +/-20%; use DfT-sourced VOT where available.",
        "Economic appraisal lead", bcr_anchor=cas)
    ob = float(ap["optimism_bias_pct"] if ap.get("optimism_bias_pct") is not None
               else parameter("appraisal.defaults.optimism_bias_pct"))
    add("MPE", "Model Parameter Error",
        "Capital cost optimism bias",
        "Green Book supplementary guidance / TAG Unit A1.2",
        "Uniform(20%, 60%)", f"Base {ob:.0f}%, tested 20% to 60%",
        "Apply the TAG optimism-bias uplift and a Monte Carlo cost range.",
        "Cost estimation lead")
    ext = tornado.get("Externality values")
    add("MPE", "Model Parameter Error",
        "Environmental and accident externality values",
        "TAG Units A3-A5 environmental valuation",
        "Normal(mean 1.0, sigma 0.25)",
        f"+/-30% (tornado BCR {ext['low_bcr']:.2f} to {ext['high_bcr']:.2f})" if ext else "+/-30%",
        "Value at the TAG central case and test the low/high range.",
        "Environment lead")
    add("MPE", "Model Parameter Error",
        "Mode-choice scale (logit lambda) and Path Size correction",
        "Local calibration; PSL prior for overlapping corridors",
        "Prior path_size_beta = %.2f" % float(values.get("path_size_beta", 0.5)),
        "lambda 0.06 to 0.10; PS beta 0.25 to 1.0",
        "Estimate lambda on RP/SP data; report MNL and PSL side by side.",
        "Modelling lead")
    add("MPE", "Model Parameter Error",
        "Demand level and fare revenue",
        "Gravity model and fare elasticity evidence",
        "Normal(mean 1.0, sigma 0.10)", "+/-10%",
        "Present the Monte Carlo P5-P95 BCR range.",
        "Modelling lead", bcr_anchor=cas)

    # -- National Demand Growth (CAS) ---------------------------------------
    add("NDG", "National Demand Growth",
        "Common Analytical Scenario - low growth",
        "DfT Common Analytical Scenarios (TAG Unit M4)",
        "CAS low", f"{growth - 1.0:.1f}% per year", 
        "Report the appraisal under the CAS low case; no scheme-specific mitigation.",
        "Appraisal lead", bcr_anchor={"bcr": cas.get("low")})
    add("NDG", "National Demand Growth",
        "Common Analytical Scenario - central growth",
        "DfT Common Analytical Scenarios (TAG Unit M4)",
        "CAS central", f"{growth:.1f}% per year",
        "Use as the core case.", "Appraisal lead",
        bcr_anchor={"bcr": cas.get("central")})
    add("NDG", "National Demand Growth",
        "Common Analytical Scenario - high growth",
        "DfT Common Analytical Scenarios (TAG Unit M4)",
        "CAS high", f"{growth + 1.0:.1f}% per year",
        "Report the appraisal under the CAS high case.",
        "Appraisal lead", bcr_anchor={"bcr": cas.get("high")})

    # -- Local Dependent-Development Risk -----------------------------------
    pop_g = float(land.get("population_pct", 0.0))
    emp_g = float(land.get("employment_pct", 0.0))
    add("LDD", "Local Dependent-Development Risk",
        "Local land-use growth (population and employment)",
        "Scenario assumptions; local plan / Opportunity Area trajectories",
        "Scenario range", f"population {pop_g:+.1f}%, employment {emp_g:+.1f}%",
        "Tie assumptions to adopted local-plan trajectories and test a no-growth case.",
        "Land-use lead", status="Open" if (pop_g or emp_g) else "Not material")
    zone_growth = [z["id"] for z in scenario.get("zones", [])
                   if float(z.get("o_growth_pct", 0.0) or 0.0) or float(z.get("d_growth_pct", 0.0) or 0.0)]
    add("LDD", "Local Dependent-Development Risk",
        "Zone-specific origin/destination growth",
        "Zone attributes o_growth_pct / d_growth_pct",
        "Deterministic", f"{len(zone_growth)} zone(s) with non-zero growth",
        "Confirm each zone's growth against consented development.",
        "Land-use lead", status="Open" if zone_growth else "Not material")
    add("LDD", "Local Dependent-Development Risk",
        "Scheme delivery and construction cost risk",
        "Five-case commercial/financial evidence",
        "Uniform(20%, 60%) optimism-bias range", f"capex {float(ap.get('capex_m', 0.0)):.1f} GBP m",
        "Cost estimate assurance and a construction programme contingency.",
        "Commercial lead")

    counts: dict[str, int] = {}
    for entry in entries:
        counts[entry["category"]] = counts.get(entry["category"], 0) + 1
    return {
        "unit": "DfT TAG Unit M4 - Uncertainty and Risk",
        "entries": entries,
        "summary": {
            "total": len(entries),
            "by_category": counts,
            "open": sum(1 for e in entries if e["status"] == "Open"),
            "cas_bcr": {k: v for k, v in cas.items() if v is not None},
        },
    }
