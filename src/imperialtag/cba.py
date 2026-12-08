"""Cost-benefit appraisal: Green Book discounting, Rule of a Half, TEE,
Public Accounts, AMCB, SDI, VfM, Monte Carlo and Tornado.

All values are in real 2026 prices.  Benefits and costs are annual streams in
GBP millions unless stated otherwise; discounting uses the HM Treasury Green
Book profile (3.5% for years 0-30, 3.0% for years 31-60).
"""

from __future__ import annotations

import math

import numpy as np

from .generalised_cost import MODES, PURPOSES
from .distribution import DemandResult

HORIZON_DEFAULT = 60


# ---------------------------------------------------------------------------
# Discounting and standard appraisal maths
# ---------------------------------------------------------------------------
def discount_factors(rate_1: float = 0.035, rate_2: float = 0.030, switch_year: int = 30,
                     horizon_years: int = 60, include_year_zero: bool = False) -> np.ndarray:
    """HM Treasury Green Book discount factors for years 0..horizon."""
    years = range(0, horizon_years + 1) if include_year_zero else range(1, horizon_years + 1)
    out = []
    for t in years:
        a = min(t, switch_year)
        b = max(0, t - switch_year)
        out.append(1.0 / ((1.0 + rate_1) ** a * (1.0 + rate_2) ** b))
    return np.array(out, dtype=float)


def rule_of_half(T0: np.ndarray, T1: np.ndarray, GC0: np.ndarray,
                 GC1: np.ndarray) -> np.ndarray:
    """delta_CS_ij = 0.5 * (T0_ij + T1_ij) * (GC0_ij - GC1_ij)."""
    T0 = np.asarray(T0, dtype=float)
    T1 = np.asarray(T1, dtype=float)
    GC0 = np.asarray(GC0, dtype=float)
    GC1 = np.asarray(GC1, dtype=float)
    delta = GC0 - GC1
    out = 0.5 * (T0 + T1) * delta
    return np.where(np.isfinite(out), out, 0.0)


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
# SDI 7-point matrix
# ---------------------------------------------------------------------------
SDI_SCALE = {-3: "Large adverse", -2: "Moderate adverse", -1: "Slight adverse",
             0: "Neutral", 1: "Slight beneficial", 2: "Moderate beneficial",
             3: "Large beneficial"}
SDI_GROUPS = ["Low income", "Car-free households", "Disabled people", "Young people",
              "Older people", "Minoritised ethnic groups", "Women"]
SDI_IMPACTS = ["User benefits", "Affordability", "Accessibility", "Severance",
               "Accidents", "Physical activity", "Noise"]

_SDI_WEIGHTS = {
    "Low income": [1.2, 1.5, 1.2, 1.3, 1.0, 1.0, 1.1],
    "Car-free households": [1.1, 1.3, 1.4, 1.3, 1.0, 1.2, 1.0],
    "Disabled people": [1.0, 1.2, 1.5, 1.2, 1.1, 0.8, 1.1],
    "Young people": [0.9, 1.3, 1.0, 1.0, 1.2, 1.1, 0.9],
    "Older people": [1.0, 1.1, 1.2, 1.1, 1.4, 0.9, 1.2],
    "Minoritised ethnic groups": [1.1, 1.2, 1.1, 1.1, 1.0, 1.0, 1.1],
    "Women": [1.0, 1.1, 1.2, 1.1, 1.1, 1.0, 1.1],
}


def _clip7(x: float) -> int:
    if not math.isfinite(x):
        return 3 if x > 0 else (-3 if x < 0 else 0)
    return int(max(-3, min(3, round(x))))


def build_sdi(bcr: float, fare_change_pct: float, access_change_pct: float,
              car_vkm_change_pct: float, trips_change_pct: float,
              equity_flags: list[dict]) -> dict:
    """Seven-point SDI matrix (7 groups x 7 impacts), scores -3..+3."""
    major = sum(1 for f in equity_flags if f["severity"] == "major")
    moderate = sum(1 for f in equity_flags if f["severity"] == "moderate")
    base = {
        "User benefits": _clip7((bcr - 1.0) * 2.0),
        "Affordability": _clip7(-fare_change_pct / 10.0),
        "Accessibility": _clip7(access_change_pct / 5.0),
        "Severance": _clip7(0.0 if (major + moderate) == 0 else -(1.0 + 2.0 * major + moderate)),
        "Accidents": _clip7(2.0 if car_vkm_change_pct < -1 else (-1.0 if car_vkm_change_pct > 1 else 0)),
        "Physical activity": _clip7(2.0 if trips_change_pct > 1 else (1.0 if trips_change_pct > 0 else 0)),
        "Noise": _clip7(2.0 if car_vkm_change_pct < -1 else (-1.0 if car_vkm_change_pct > 1 else 0)),
    }
    matrix = []
    for group in SDI_GROUPS:
        weights = _SDI_WEIGHTS[group]
        row = []
        for impact, w in zip(SDI_IMPACTS, weights):
            row.append(_clip7(base[impact] * w))
        matrix.append(row)
    return {"groups": SDI_GROUPS, "impacts": SDI_IMPACTS, "matrix": matrix,
            "scale": {str(k): v for k, v in SDI_SCALE.items()},
            "equity_flags": equity_flags}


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
    ob = rng.uniform(0.2, 0.6, size=draws)
    base_ob = streams["optimism_bias"]
    opex = rng.lognormal(mean=0.0, sigma=0.10, size=draws)

    pv_user = np.array([_pv(streams["user"], df) for _ in range(1)])[0]
    user_g = np.array([_pv(streams["user"], df, g) for g in growth])
    rev_g = np.array([_pv(streams["revenue"], df, g) for g in growth])
    ext_g = np.array([_pv(streams["externality"], df, g) for g in growth])
    capex_pv = _pv(streams["capex"], df)
    opex_pv = _pv(streams["opex"], df)

    benefits = user_g * vot * demand + rev_g * revenue * demand + ext_g * extt * demand
    costs = capex_pv * capex * ((1 + ob) / (1 + base_ob)) + opex_pv * opex
    bcr = np.divide(benefits, costs, out=np.full_like(benefits, np.inf), where=costs > 0)
    finite = bcr[np.isfinite(bcr)]
    hist_counts, hist_bins = np.histogram(finite, bins=30)
    return {
        "draws": int(draws),
        "mean_bcr": round(float(np.mean(finite)), 4),
        "p5": round(float(np.percentile(finite, 5)), 4),
        "p50": round(float(np.percentile(finite, 50)), 4),
        "p95": round(float(np.percentile(finite, 95)), 4),
        "prob_bcr_gt_1": round(float(np.mean(finite > 1.0)), 4),
        "histogram": {"bins": [round(float(b), 4) for b in hist_bins],
                      "counts": [int(c) for c in hist_counts]},
        "parameters": {
            "value_of_time": "LogNormal(1, 0.15)", "capex": "LogNormal(1, 0.20)",
            "externalities": "Normal(1, 0.25)", "demand": "Normal(1, 0.10)",
            "fare_revenue": "Normal(1, 0.10)", "demand_growth": "Normal(0, 0.5pp)",
            "optimism_bias": "Uniform(20%, 60%)", "opex": "LogNormal(1, 0.10)",
        },
        "seed": seed,
    }


def tornado(streams: dict, df: np.ndarray, base_bcr: float) -> list[dict]:
    """One-at-a-time sensitivity of the BCR to eight appraisal parameters."""
    user = _pv(streams["user"], df)
    rev = _pv(streams["revenue"], df)
    ext = _pv(streams["externality"], df)
    capex = _pv(streams["capex"], df)
    opex = _pv(streams["opex"], df)
    ob = streams["optimism_bias"]

    def bcr(user_f=1.0, rev_f=1.0, ext_f=1.0, capex_f=1.0, opex_f=1.0, ob_abs=None):
        c = capex * capex_f * ((1 + (ob if ob_abs is None else ob_abs)) / (1 + ob)) + opex * opex_f
        return _bcr_from_pv(user * user_f, rev * rev_f, ext * ext_f, c, 0.0)

    specs = [
        ("Value of time", "+/-20%", bcr(user_f=0.8), bcr(user_f=1.2), 0.8, 1.2),
        ("Externality values", "+/-30%", bcr(ext_f=0.7), bcr(ext_f=1.3), 0.7, 1.3),
        ("Capital cost", "-20% / +30%", bcr(capex_f=0.8), bcr(capex_f=1.3), 0.8, 1.3),
        ("Optimism bias", "20% / 60%", bcr(ob_abs=0.2), bcr(ob_abs=0.6), 0.2, 0.6),
        ("Fare revenue", "+/-10%", bcr(rev_f=0.9), bcr(rev_f=1.1), 0.9, 1.1),
        ("Demand level", "+/-10%", bcr(user_f=0.9, rev_f=0.9, ext_f=0.9),
         bcr(user_f=1.1, rev_f=1.1, ext_f=1.1), 0.9, 1.1),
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


def appraise(scenario: dict, demand: DemandResult, base_model, scheme_model,
             equity_flags: list[dict] | None = None) -> dict:
    equity_flags = equity_flags or []
    assumptions = scenario["assumptions"]
    values = assumptions["values"]
    appraisal = assumptions["appraisal"]
    disc = assumptions["discount"]
    days = float(assumptions["days_per_year"])
    horizon = int(disc["horizon_years"])
    growth = float(appraisal["demand_growth_pct_per_year"]) / 100.0
    ramp = ramp_profile(horizon, appraisal.get("ramp_up", [1.0]))
    df = discount_factors(disc["rate_1"], disc["rate_2"], disc["switch_year"], horizon)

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
    car_col = MODES.index("car")
    rail_col, bus_col = MODES.index("rail"), MODES.index("bus")
    car_vkm_scheme_ms = 0.0
    car_vkm_scheme_induced = 0.0

    for purpose in PURPOSES:
        arr = demand.purposes[purpose]["arrays"]
        T0, T1 = arr["T0"], arr["T1"]
        T0m = T0[:, :, None] * arr["p0"]
        T1m = T1[:, :, None] * arr["p1"]
        cs = arr["cs_ij"]
        user_by_purpose_daily[purpose] = float(cs.sum())
        # Revenue: transit fares only (car costs are private running costs).
        rev0 = T0m * fare0[purpose]
        rev1 = T1m * fare1[purpose]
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
        # Allocate OD surplus to zones 50/50 for the map.
        zone_cs += 0.5 * (cs.sum(axis=1) + cs.sum(axis=0))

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
    demand_factor = (1.0 + growth) ** np.arange(horizon) * ramp
    user_stream = user_total_daily * days * demand_factor
    rev_stream = revenue_delta_daily * days * demand_factor
    ext_units = appraisal["externality_gbp_per_vkm"]
    ext_daily = {k: -car_vkm_change * float(v) for k, v in ext_units.items()}
    ext_streams = {k: v * days * demand_factor for k, v in ext_daily.items()}
    ext_stream = sum(ext_streams.values()) if ext_streams else np.zeros(horizon)

    capex_total_m = float(appraisal["capex_m"]) * (1.0 + float(appraisal["optimism_bias_pct"]) / 100.0)
    construction = max(1, int(appraisal["construction_years"]))
    capex_stream = np.zeros(horizon)
    for y in range(1, min(construction, horizon) + 1):
        capex_stream[y - 1] += capex_total_m * 1e6 / construction
    opex_stream = np.full(horizon, float(appraisal["opex_m_per_year"]) * 1e6)
    opex_stream *= (1.0 + growth) ** np.arange(horizon) * 0.5 + 0.5

    pv_user = _pv(user_stream, df)
    pv_rev = _pv(rev_stream, df)
    pv_ext = _pv(ext_stream, df)
    pv_capex = _pv(capex_stream, df)
    pv_opex = _pv(opex_stream, df)
    pv_benefits = pv_user + pv_rev + pv_ext
    pv_costs = pv_capex + pv_opex
    bcr = _bcr_from_pv(pv_user, pv_rev, pv_ext, pv_capex, pv_opex)
    annual = []
    for y in range(horizon):
        annual.append({
            "year": y + 1, "discount_factor": round(float(df[y]), 6),
            "user_benefit_m": round(user_stream[y] / 1e6, 4),
            "fare_revenue_m": round(rev_stream[y] / 1e6, 4),
            "externalities_m": round(ext_stream[y] / 1e6, 4),
            "capex_m": round(capex_stream[y] / 1e6, 4),
            "opex_m": round(opex_stream[y] / 1e6, 4),
        })

    # TEE -------------------------------------------------------------------------------
    purpose_pv = {p: _pv(np.full(horizon, user_by_purpose_daily[p] * days) * demand_factor, df)
                  for p in PURPOSES}
    purpose_rev_pv = {p: _pv(np.full(horizon, revenue_daily[p] * days) * demand_factor, df)
                      for p in PURPOSES}
    tee_rows = []
    for p in PURPOSES:
        tee_rows.append({"line_item": f"User benefits - {p}", "business": round(purpose_pv[p] / 1e6, 4) if p == "business" else 0.0,
                         "commuter": round(purpose_pv[p] / 1e6, 4) if p == "commute" else 0.0,
                         "leisure": round(purpose_pv[p] / 1e6, 4) if p == "leisure" else 0.0,
                         "total": round(purpose_pv[p] / 1e6, 4)})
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
    zone_pv = zone_cs * days * float(df.sum()) / 1e6

    # SDI, MC, Tornado ---------------------------------------------------------------------
    access_change_pct = scenario.get("_access_change_pct", 0.0)
    trips_change_pct = ((demand.totals["trips_scheme_daily"] - demand.totals["trips_base_daily"])
                        / max(demand.totals["trips_base_daily"], 1e-9) * 100.0)
    sdi = build_sdi(bcr, fare_change_pct, access_change_pct, car_vkm_change_pct,
                    trips_change_pct, equity_flags)
    streams = {"user": user_stream, "revenue": rev_stream, "externality": ext_stream,
               "capex": capex_stream, "opex": opex_stream,
               "optimism_bias": float(appraisal["optimism_bias_pct"]) / 100.0}
    mc = monte_carlo(streams, df)
    tor = tornado(streams, df, bcr)

    return {
        "npv": {"benefits_m": round(pv_benefits / 1e6, 4), "costs_m": round(pv_costs / 1e6, 4),
                "net_m": round((pv_benefits - pv_costs) / 1e6, 4), "bcr": round(bcr, 4)},
        "user_benefits_m": {p: round(purpose_pv[p] / 1e6, 4) for p in PURPOSES}
                           | {"total": round(sum(purpose_pv.values()) / 1e6, 4)},
        "revenue_m": round(pv_rev / 1e6, 4),
        "externality_m": {k: round(v / 1e6, 4) for k, v in ext_pv.items()}
                         | {"total": round(sum(ext_pv.values()) / 1e6, 4)},
        "costs_m": {"capex_gross_m": float(appraisal["capex_m"]),
                    "optimism_bias_m": round(float(appraisal["capex_m"]) * float(appraisal["optimism_bias_pct"]) / 100.0, 4),
                    "capex_total_m": round(capex_total_m, 4),
                    "opex_m": round(pv_opex / 1e6, 4),
                    "total_m": round(pv_costs / 1e6, 4)},
        "vfm": vfm_rating(bcr),
        "tee": {"caption": "Transport Economic Efficiency (TEE), GBP m PV, 2026 prices",
                "columns": ["Line item", "Business", "Commuter", "Leisure", "Total"],
                "rows": tee_rows, "total": tee_total},
        "public_accounts": {"caption": "Public Accounts, GBP m PV, 2026 prices",
                            "columns": ["Account", "Capex", "Opex", "Fare revenue", "Grant", "Total"],
                            "rows": pa_rows, "total": pa_total},
        "amcb": amcb,
        "sdi": sdi,
        "monte_carlo": mc,
        "tornado": tor,
        "annual": annual,
        "annual_summary": {"discounted_benefits_m": round(pv_benefits / 1e6, 4),
                           "discounted_costs_m": round(pv_costs / 1e6, 4)},
        "car_vkm": {"base_daily": round(car_vkm_base, 2), "scheme_daily": round(car_vkm_scheme_adj, 2),
                    "change_daily": round(car_vkm_change, 2), "change_pct": round(car_vkm_change_pct, 3),
                    "induced_daily": round(car_vkm_scheme_induced, 2),
                    "full_scheme_daily": round(car_vkm_scheme, 2)},
        "zone_benefit_m": {zid: round(float(zone_pv[i]), 6) for i, zid in enumerate(demand.zone_ids)},
        "fare_change_pct": round(fare_change_pct, 3),
        "trips_change_pct": round(trips_change_pct, 3),
        "price_base": int(appraisal.get("price_base", 2026)),
        "days_per_year": int(days),
        "horizon_years": horizon,
        "discount": {"rate_1": disc["rate_1"], "rate_2": disc["rate_2"],
                     "switch_year": disc["switch_year"]},
    }


# ---------------------------------------------------------------------------
# Ethical appraisal lenses and the TAG Unit M4 uncertainty log
# ---------------------------------------------------------------------------
def gini(values, weights=None) -> float:
    """Weighted Gini coefficient of non-negative values (0 = equality).

    Negative values are clipped at zero because the Gini index is defined on
    non-negative quantities; the appraisal reports per-capita benefits.
    """
    v = np.clip(np.asarray(values, dtype=float), 0.0, None)
    w = np.ones_like(v) if weights is None else np.asarray(weights, dtype=float)
    keep = (w > 0) & np.isfinite(v)
    v, w = v[keep], w[keep]
    if v.size == 0 or w.sum() <= 0 or float((v * w).sum()) <= 0:
        return 0.0
    order = np.argsort(v)
    v, w = v[order], w[order]
    p = w / w.sum()
    q = v * w / (v * w).sum()
    cum_p = np.cumsum(p)
    cum_q = np.cumsum(q)
    area = float(np.sum(p * (cum_q + np.concatenate(([0.0], cum_q[:-1])))))
    return float(1.0 - area)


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
    access = np.array([float(z.get("access_min", math.inf)) for z in zones])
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
    ob = float(ap.get("optimism_bias_pct", 40.0))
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
