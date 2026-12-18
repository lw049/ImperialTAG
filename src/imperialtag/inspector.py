"""Glass-box O-D derivation inspector.

For any origin-destination pair the inspector exports an auditable algebraic
trace of every number the appraisal puts on the slide:

1. generalised-cost components for each mode (base and scheme);
2. mode utilities and nest inclusive values (nested logit);
3. Furness ``A_i`` / ``B_j`` balancing factors and the reconstructed ``T_ij``;
4. welfare by Rule of a Half, MNL logsum CV and exact nested log-sum CV;
5. the WEI agglomeration delta for the origin zone;
6. the 60-year Green Book discount sum and the present value of the OD benefit.

The per-OD present values sum exactly to the appraisal's user-benefit total,
which is what :func:`reconcile_od_traces` checks.
"""

from __future__ import annotations

import math

import numpy as np

from .cba import (discount_factors, discount_schedule, discount_segments,
                  ramp_profile)
from .distribution import furness, trip_ends
from .generalised_cost import MODES, PURPOSES, generalised_cost, vot_gbp_per_hour
from .nested_logit import (compensating_variation, inclusive_values, mnl_logsum,
                           resolve_nests)


def _num(value, digits: int = 6):
    if isinstance(value, (np.floating, float)):
        value = float(value)
        return round(value, digits) if math.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    return value


def _profile_sum(run: dict) -> float:
    """sum_t df_t * (1+g)^t * ramp_t, the CBA's benefit stream profile."""
    scenario = run["scenario"]
    assumptions = scenario["assumptions"]
    disc = assumptions["discount"]
    appraisal = assumptions["appraisal"]
    horizon = int(run["appraisal"]["horizon_years"])
    schedule = discount_schedule(disc)
    df = discount_factors(horizon_years=horizon, schedule=schedule)
    growth = float(appraisal["demand_growth_pct_per_year"]) / 100.0
    ramp = ramp_profile(horizon, appraisal.get("ramp_up", [1.0]))
    # Benefits start when the scheme opens, matching cba.appraise.
    operating = (np.arange(horizon) >= max(1, int(appraisal.get("construction_years", 1))))
    return float(np.sum(df * (1.0 + growth) ** np.arange(horizon) * ramp * operating))


def _leg_components(leg, vot_hr: float, values: dict) -> dict:
    v = vot_hr / 60.0
    total = generalised_cost(leg, vot_hr, values)
    effort = float(getattr(leg, "ivt_weight", 1.0) or 1.0)
    return {
        "fare_gbp": _num(leg.fare),
        "in_vehicle_gbp": _num(v * effort * leg.ivt_min),
        "walk_gbp": _num(v * float(values["walk_weight"]) * leg.walk_min),
        "wait_gbp": _num(v * float(values["wait_weight"]) * leg.wait_min),
        "interchange_gbp": _num(v * float(values["interchange_penalty_min"]) * leg.interchanges),
        "total_gbp": _num(total),
        "ivt_min": _num(leg.ivt_min, 4),
        "ivt_weight": effort,
        "distance_km": _num(leg.distance_km, 4),
        "walk_min": _num(leg.walk_min, 4),
        "wait_min": _num(leg.wait_min, 4),
        "interchanges": int(leg.interchanges),
        "services": list(leg.services),
    }


def trace_od(run: dict, origin: str, destination: str, purpose: str = "commute",
             wei_result: dict | None = None) -> dict:
    """Complete step-by-step derivation for one O-D pair."""
    if purpose not in PURPOSES:
        raise ValueError(f"purpose must be one of {PURPOSES}")
    scenario = run["scenario"]
    demand = run["demand"]
    appraisal = run["appraisal"]
    base_model = run["base_model"]
    scheme_model = run["scheme_model"]
    zone_ids = list(demand.zone_ids)
    if origin not in zone_ids:
        raise ValueError(f"unknown origin zone: {origin}")
    if destination not in zone_ids:
        raise ValueError(f"unknown destination zone: {destination}")
    if origin == destination:
        raise ValueError("origin and destination must differ")
    i, j = zone_ids.index(origin), zone_ids.index(destination)
    arr = demand.purposes[purpose]["arrays"]
    T0, T1 = arr["T0"], arr["T1"]
    C0, C1 = arr["C0"], arr["C1"]
    cs = arr["cs_ij"]
    if not (math.isfinite(C0[i, j]) and math.isfinite(C1[i, j])):
        raise ValueError("this O-D pair has no finite generalised cost in one scenario")

    values = scenario["assumptions"]["values"]
    lam = float(values["logit_lambda"])
    mu = float(values.get("nest_mu", 0.5))
    vot = vot_gbp_per_hour(values, purpose)
    days = float(scenario["assumptions"]["days_per_year"])
    profile = _profile_sum(run)
    zones = {z["id"]: z for z in base_model.zones}
    steps: list[dict] = []

    steps.append({
        "n": 1, "id": "od", "title": "O-D pair and appraisal context",
        "formula": "OD = (origin i, destination j); all values in 2026 GBP",
        "inputs": {"origin": f"{origin} - {zones[origin]['name']}",
                   "destination": f"{destination} - {zones[destination]['name']}",
                   "purpose": purpose, "mu": mu, "lambda_per_gbp": lam,
                   "value_of_time_gbp_per_hour": vot, "days_per_year": days},
        "result": f"T0 = {T0[i, j]:.3f} trips/day; T1 = {T1[i, j]:.3f} trips/day",
        "units": "trips/day",
    })

    component_rows = []
    utilities_base: dict[str, float] = {}
    utilities_scheme: dict[str, float] = {}
    for mode in MODES:
        row = {"mode": mode}
        for label, model in (("base", base_model), ("scheme", scheme_model)):
            leg = model.legs.get(purpose, {}).get(mode, {}).get((origin, destination))
            if leg is None or not leg.available:
                row[label] = None
                continue
            comp = _leg_components(leg, vot, values)
            row[label] = comp
            (utilities_base if label == "base" else utilities_scheme)[mode] = -lam * comp["total_gbp"]
        component_rows.append(row)
    steps.append({
        "n": 2, "id": "generalised_cost", "title": "Generalised-cost components",
        "formula": "GC = fare + v*(IVT + w_walk*walk + w_wait*wait + w_int*N_int), v = VoT/60",
        "inputs": {"rows": component_rows,
                   "walk_weight": values["walk_weight"], "wait_weight": values["wait_weight"],
                   "interchange_penalty_min": values["interchange_penalty_min"]},
        "result": "Base: " + ", ".join(f"{r['mode']} £{r['base']['total_gbp']:.2f}"
                                      for r in component_rows if r["base"])
                  + " | Scheme: " + ", ".join(f"{r['mode']} £{r['scheme']['total_gbp']:.2f}"
                                             for r in component_rows if r["scheme"]),
        "units": "GBP per trip",
    })

    nests = resolve_nests(values)
    iv0 = inclusive_values(utilities_base, nests, mu)
    iv1 = inclusive_values(utilities_scheme, nests, mu)
    steps.append({
        "n": 3, "id": "nests", "title": "Mode utilities and nest inclusive values",
        "formula": "V_m = -lambda*GC_m; IV_nest = ln sum_{m in nest} exp(V_m/mu)",
        "inputs": {"utilities_base": {m: _num(v) for m, v in utilities_base.items()},
                   "utilities_scheme": {m: _num(v) for m, v in utilities_scheme.items()},
                   "nests": {k: list(v) for k, v in nests.items()}},
        "result": (f"IV base {({k: round(v, 4) for k, v in iv0.items()})} -> "
                   f"scheme {({k: round(v, 4) for k, v in iv1.items()})}"),
        "units": "utils",
    })

    O, D = trip_ends(base_model.zones, purpose, values)
    gravity = float(values["gravity_lambda"])
    seed = np.zeros_like(C0)
    finite = np.isfinite(C0)
    seed[finite] = np.exp(-gravity * C0[finite])
    balance = furness(seed, O, D)
    a_i = float(balance.row_factors[i] / O[i]) if O[i] > 0 else None
    b_j = float(balance.col_factors[j] / D[j]) if D[j] > 0 else None
    a_text = f"{a_i:.6f}" if a_i is not None else "n/a"
    b_text = f"{b_j:.6f}" if b_j is not None else "n/a"
    steps.append({
        "n": 4, "id": "furness", "title": "Furness balancing factors",
        "formula": "T_ij = A_i O_i B_j D_j exp(-lambda_g C_ij); IPF alternates row/column scaling",
        "inputs": {"O_i": _num(O[i], 6), "D_j": _num(D[j], 6), "gravity_lambda": gravity,
                   "row_factor": _num(balance.row_factors[i]), "col_factor": _num(balance.col_factors[j]),
                   "iterations": balance.iterations, "max_error": _num(balance.max_error, 12)},
        "result": f"A_i = {a_text}; B_j = {b_text}; T_ij(IPF) = {balance.matrix[i, j]:.6f} "
                  f"(model T0 = {T0[i, j]:.6f})",
        "units": "factors dimensionless",
    })

    roh = float(0.5 * (T0[i, j] + T1[i, j]) * (C0[i, j] - C1[i, j]))
    mnl_cv = float((mnl_logsum(utilities_scheme) - mnl_logsum(utilities_base)) / lam)
    nl_cv = float(compensating_variation(utilities_base, utilities_scheme,
                                        nests, mu, lam))
    avg_trips = float(0.5 * (T0[i, j] + T1[i, j]))
    steps.append({
        "n": 5, "id": "welfare", "title": "Welfare: Rule of a Half vs exact CV",
        "formula": ("RoH = 0.5*(T0+T1)*(C0-C1); "
                    "MNL CV = (ln sum exp(V1) - ln sum exp(V0))/lambda; "
                    "NL CV = (L1-L0)/lambda, L = (1/mu) ln sum_nest exp(mu IV_nest)"),
        "inputs": {"T0": _num(T0[i, j]), "T1": _num(T1[i, j]),
                   "C0_gbp": _num(C0[i, j]), "C1_gbp": _num(C1[i, j])},
        "result": (f"RoH = £{roh:,.4f}/day (CBA figure £{cs[i, j]:,.4f}); "
                   f"MNL CV = £{mnl_cv:,.6f}/trip; NL CV(mu={mu:.2f}) = £{nl_cv:,.6f}/trip; "
                   f"avg-trip totals £{avg_trips * mnl_cv:,.4f} / £{avg_trips * nl_cv:,.4f}"),
        "units": "GBP",
    })

    wei_result = wei_result or (appraisal.get("advanced", {}) or {}).get("wei")
    zone_wei = None
    if wei_result:
        zone_wei = next((z for z in wei_result.get("zones", []) if z.get("id") == origin), None)
    steps.append({
        "n": 6, "id": "wei", "title": "WEI agglomeration delta (origin zone)",
        "formula": "ED_i = sum_j E_j c_ij^-gamma; delta_GVA_i = epsilon*(ED1-ED0)/ED0 * GVA_i",
        "inputs": {"zone": origin, "wei_params": (wei_result or {}).get("params")},
        "result": ("no WEI result available" if zone_wei is None else
                   f"ED {zone_wei['ed_base']:.4f} -> {zone_wei['ed_scheme']:.4f} "
                   f"({zone_wei['ed_change_pct']:+.4f}%); "
                   f"delta_GVA = £{zone_wei['delta_gva_m_per_year']:.6f}m/year"),
        "units": "GBP m/year",
    })

    annual = roh * days
    pv_m = annual * profile / 1e6
    segments = discount_segments(
        discount_schedule(scenario["assumptions"]["discount"]),
        int(appraisal["horizon_years"]))
    steps.append({
        "n": 7, "id": "discount", "title": "60-year Green Book discount sum",
        "formula": ("PV = RoH * days_per_year * sum_t df_t (1+g)^t ramp_t; "
                    "df_t compounds the discount segments below"),
        "inputs": {"profile_sum": _num(profile, 8),
                   "rate_1": segments[0][1],
                   "rate_2": segments[1][1] if len(segments) > 1 else segments[0][1],
                   "switch_year": segments[0][0],
                   "discount_segments": segments,
                   "horizon_years": appraisal["horizon_years"]},
        "result": f"PV = £{pv_m:,.6f}m for this O-D pair",
        "units": "GBP m PV",
    })

    return {
        "origin": {"id": origin, "name": zones[origin]["name"]},
        "destination": {"id": destination, "name": zones[destination]["name"]},
        "purpose": purpose, "mu": mu, "steps": steps,
        "summary": {"roh_gbp_per_day": _num(roh), "mnl_cv_gbp_per_trip": _num(mnl_cv),
                    "nested_cv_gbp_per_trip": _num(nl_cv), "pv_m": _num(pv_m),
                    "profile_sum": _num(profile, 8),
                    "cba_purpose_user_benefit_m": appraisal["user_benefits_m"].get(purpose)},
    }


def reconcile_od_traces(run: dict) -> dict:
    """Sum every O-D trace PV and compare with the appraisal's user benefits."""
    demand = run["demand"]
    days = float(run["scenario"]["assumptions"]["days_per_year"])
    profile = _profile_sum(run)
    by_purpose: dict[str, float] = {}
    total = 0.0
    for purpose in PURPOSES:
        cs = demand.purposes[purpose]["arrays"]["cs_ij"]
        value_m = float(np.nansum(cs)) * days * profile / 1e6
        by_purpose[purpose] = round(value_m, 6)
        total += value_m
    cba_m = float(run["appraisal"]["user_benefits_m"]["total"])
    difference = total - cba_m
    # The CBA total is rounded to 4 dp per purpose, so allow a 1e-3 GBP m tolerance.
    return {"trace_total_m": round(total, 6), "cba_user_benefits_m": round(cba_m, 6),
            "difference_m": round(difference, 9),
            "reconciles": abs(difference) <= max(1e-3, 1e-8 * abs(cba_m)),
            "by_purpose": by_purpose, "profile_sum": round(profile, 8)}
