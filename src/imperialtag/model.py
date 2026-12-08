"""Model orchestration: network -> demand -> accessibility -> appraisal."""

from __future__ import annotations

import math

import numpy as np

from .config import scenario_services, scenario_zones
from .data_pipeline import is_cached, load_dataset
from .distribution import _cost_stack, build_demand
from .generalised_cost import MODES, PURPOSES, TransportModel
from .spatial import (WalkNetwork, equity_severance_audit, hansen_accessibility,
                      stop_access_scores)
from .cba import appraise
from . import consensus, data_fusion, inspector, nested_logit, wei


def build_walk_network(scenario: dict, use_osm: bool = True) -> WalkNetwork:
    osm = None
    if use_osm and is_cached("osm_walk"):
        try:
            osm = load_dataset("osm_walk")
        except Exception:
            osm = None
    return WalkNetwork.from_scenario(scenario, osm)


def _hansen(zone_ids: list[str], employment: dict, cost: np.ndarray, beta: float) -> dict[str, float]:
    idx = {z: i for i, z in enumerate(zone_ids)}
    costs = {(zi, zj): float(cost[idx[zi], idx[zj]]) for zi in zone_ids for zj in zone_ids}
    return hansen_accessibility(zone_ids, zone_ids, costs, employment, beta)


def run_model(scenario: dict, use_osm: bool = True) -> dict:
    """Run the full ImperialTAG model for one scenario (base vs scheme)."""
    base_zones = scenario_zones(scenario, "base")
    scheme_zones = scenario_zones(scenario, "scheme")
    base_services = scenario_services(scenario, "base")
    scheme_services = scenario_services(scenario, "scheme")
    stations = {s["id"]: s for s in scenario["stations"]}
    values = scenario["assumptions"]["values"]

    walk = build_walk_network(scenario, use_osm=use_osm)
    base_model = TransportModel(base_zones, stations, base_services, walk, values).build()
    scheme_model = TransportModel(scheme_zones, stations, scheme_services, walk, values).build()

    demand = build_demand(scenario, base_model, scheme_model)

    # Accessibility (Hansen) on the composite cost of the commute purpose.
    zone_ids = demand.zone_ids
    emp_base = {z["id"]: float(z["employment"]) for z in base_zones}
    emp_scheme = {z["id"]: float(z["employment"]) for z in scheme_zones}
    C0 = demand.purposes["commute"]["arrays"]["C0"]
    C1 = demand.purposes["commute"]["arrays"]["C1"]
    beta = float(values["hansen_beta"])
    A0 = _hansen(zone_ids, emp_base, C0, beta)
    A1 = _hansen(zone_ids, emp_scheme, C1, beta)
    mean0 = float(np.mean([v for v in A0.values() if math.isfinite(v)])) if A0 else 0.0
    mean1 = float(np.mean([v for v in A1.values() if math.isfinite(v)])) if A1 else 0.0
    access_change_pct = ((mean1 - mean0) / mean0 * 100.0) if mean0 > 0 else 0.0

    # Frequency-weighted stop access and the equity/severance audit.
    zone_map = {z["id"]: z for z in base_zones}
    station_ids = list(stations)
    access_base = stop_access_scores(station_ids, base_services, walk, zone_map)
    access_scheme = stop_access_scores(station_ids, scheme_services, walk, zone_map)
    equity_flags = equity_severance_audit(base_zones, access_base, access_scheme)

    scenario = dict(scenario)
    scenario["_access_change_pct"] = access_change_pct
    appraisal = appraise(scenario, demand, base_model, scheme_model, equity_flags)
    appraisal["advanced"] = _advanced_appraisal(scenario, demand, base_model, scheme_model,
                                                base_zones, scheme_zones, appraisal)

    # Zone-level access change for the choropleth/map.
    zone_rows = []
    for z in base_zones:
        zid = z["id"]
        a0, a1 = access_base.get(zid, 0.0), access_scheme.get(zid, 0.0)
        zone_rows.append({
            "id": zid, "name": z["name"], "lon": float(z["lon"]), "lat": float(z["lat"]),
            "population": float(z["population"]), "imd_decile": int(z["imd_decile"]),
            "car_ownership": float(z["car_ownership"]),
            "borough": z.get("borough", ""),
            "access_base": round(a0, 4), "access_scheme": round(a1, 4),
            "delta_access_pct": round((a1 - a0) / a0 * 100.0, 3) if a0 > 0 else 0.0,
            "hansen_base": round(A0.get(zid, 0.0), 4),
            "hansen_scheme": round(A1.get(zid, 0.0), 4),
            "benefit_m": appraisal["zone_benefit_m"].get(zid, 0.0),
        })

    station_rows = []
    for sid, st in stations.items():
        modes = sorted({sv["mode"] for sv in scenario["services"] if sid in sv["stops"]})
        station_rows.append({
            "id": sid, "name": st["name"], "lon": float(st["lon"]), "lat": float(st["lat"]),
            "zone": st["zone"], "modes": modes,
            "bypassed": bool(st.get("bypassed", False)),
            "base": any(sid in sv["stops"] for sv in base_services),
            "scheme": any(sid in sv["stops"] for sv in scheme_services),
        })
    corridors = []
    for sv in scenario["services"]:
        corridors.append({"id": sv["id"], "service": sv["name"], "mode": sv["mode"],
                          "path": list(sv["stops"]),
                          "in_base": bool(sv.get("in_base", not sv.get("scheme_only", False))),
                          "in_scheme": bool(sv.get("in_scheme", True)),
                          "policy_target": bool(sv.get("policy_target", False))})

    return {
        "scenario": scenario,
        "demand": demand,
        "base_model": base_model,
        "scheme_model": scheme_model,
        "walk_network": walk,
        "accessibility": {
            "hansen_base_mean": round(mean0, 4), "hansen_scheme_mean": round(mean1, 4),
            "change_pct": round(access_change_pct, 4),
            "beta": beta, "walk_network_source": walk.source,
        },
        "equity": {"flags": equity_flags,
                   "zones_flagged": len({f["zone"] for f in equity_flags}),
                   "major": sum(1 for f in equity_flags if f["severity"] == "major")},
        "map": {"zones": zone_rows, "stations": station_rows, "corridors": corridors},
        "appraisal": appraisal,
    }


def mode_share_table(demand) -> dict:
    return {"base": demand.mode_share_base, "scheme": demand.mode_share_scheme}


# ---------------------------------------------------------------------------
# Advanced appraisal: nested logit, WEIs, data fusion, consensus, glass box
# ---------------------------------------------------------------------------
def _nested_logit_report(demand, base_model, scheme_model, values: dict) -> dict:
    mu = float(values.get("nest_mu", 0.5))
    lam = float(values["logit_lambda"])
    nests = nested_logit.DEFAULT_NESTS
    keys = ("mnl_base", "mnl_scheme", "nl_base", "nl_scheme")
    acc = {k: np.zeros(len(MODES)) for k in keys}
    cv_mnl = cv_nl = weight_total = 0.0
    for purpose in PURPOSES:
        c0 = _cost_stack(base_model, purpose)
        c1 = _cost_stack(scheme_model, purpose)
        T0 = demand.purposes[purpose]["arrays"]["T0"]
        for i in range(c0.shape[0]):
            for j in range(c0.shape[1]):
                row0, row1 = c0[i, j], c1[i, j]
                if i == j or not (np.isfinite(row0).any() and np.isfinite(row1).any()):
                    continue
                weight = float(T0[i, j])
                if weight <= 0:
                    continue
                v0 = {m: -lam * float(row0[k]) for k, m in enumerate(MODES)
                      if np.isfinite(row0[k])}
                v1 = {m: -lam * float(row1[k]) for k, m in enumerate(MODES)
                      if np.isfinite(row1[k])}
                comparison = nested_logit.compare_models(v0, v1, nests, mu, lam)
                weight_total += weight
                for key, shares in (("mnl_base", comparison["mnl"]["shares_base"]),
                                    ("mnl_scheme", comparison["mnl"]["shares_scheme"]),
                                    ("nl_base", comparison["nested"]["shares_base"]),
                                    ("nl_scheme", comparison["nested"]["shares_scheme"])):
                    for k, mode in enumerate(MODES):
                        acc[key][k] += weight * shares.get(mode, 0.0)
                cv_mnl += weight * comparison["mnl"]["cv"]
                cv_nl += weight * comparison["nested"]["cv"]

    def shares(key: str) -> dict[str, float]:
        if weight_total <= 0:
            return {mode: 0.0 for mode in MODES}
        return {mode: round(float(acc[key][k] / weight_total), 6)
                for k, mode in enumerate(MODES)}

    mnl_scheme, nl_scheme = shares("mnl_scheme"), shares("nl_scheme")
    return {
        "mu": mu,
        "nests": {k: list(v) for k, v in nests.items()},
        "mnl": {"shares_base": shares("mnl_base"), "shares_scheme": mnl_scheme,
                "cv_gbp_weighted": round(cv_mnl / weight_total, 6) if weight_total else 0.0},
        "nested": {"shares_base": shares("nl_base"), "shares_scheme": nl_scheme,
                   "cv_gbp_weighted": round(cv_nl / weight_total, 6) if weight_total else 0.0},
        "share_difference_scheme": {m: round(nl_scheme[m] - mnl_scheme[m], 6) for m in MODES},
        "cv_difference_pct": (round((cv_nl - cv_mnl) / abs(cv_mnl) * 100.0, 4)
                              if cv_mnl else 0.0),
        "red_bus_blue_bus": nested_logit.red_bus_blue_bus(mu),
    }


def _wei_report(scenario, demand, base_zones, scheme_zones, appraisal) -> dict:
    zone_ids = demand.zone_ids
    emp0 = {z["id"]: float(z["employment"]) for z in base_zones}
    emp1 = {z["id"]: float(z["employment"]) for z in scheme_zones}
    arrays = demand.purposes["commute"]["arrays"]
    df = np.array([row["discount_factor"] for row in appraisal["annual"]], dtype=float)
    return wei.wei_appraisal(
        employment_base=np.array([emp0[z] for z in zone_ids]),
        employment_scheme=np.array([emp1[z] for z in zone_ids]),
        cost_base=arrays["C0"], cost_scheme=arrays["C1"],
        business_benefits_m=float(appraisal["user_benefits_m"]["business"]),
        core_bcr=float(appraisal["npv"]["bcr"]),
        core_benefits_m=float(appraisal["npv"]["benefits_m"]),
        core_costs_m=float(appraisal["npv"]["costs_m"]),
        discount_factors=df, zone_ids=zone_ids,
        params=scenario["assumptions"].get("wei", {}))


def _fusion_report(demand, base_zones) -> dict:
    zone_ids = list(demand.zone_ids)
    thin = demand.purposes["commute"]["arrays"]["T1"]
    zones = {z["id"]: z for z in base_zones}
    rng = np.random.default_rng(20261208)
    n = len(zone_ids)
    row = thin.sum(axis=1)
    row_p = row / row.sum() if row.sum() > 0 else np.full(n, 1.0 / n)
    total = float(thin.sum())
    thick = []
    for _ in range(400):
        i = int(rng.choice(n, p=row_p))
        col = thin[i]
        col_p = col / col.sum() if col.sum() > 0 else np.full(n, 1.0 / n)
        j = int(rng.choice(n, p=col_p))
        z = zones[zone_ids[i]]
        car, imd = float(z["car_ownership"]), int(z["imd_decile"])
        base_remote = min(1.0, max(0.0, 0.15 + 0.45 * (1 - car) + 0.20 * (10 - imd) / 9.0))
        thick.append({"origin": zone_ids[i], "destination": zone_ids[j],
                      "weight": total / 400.0 if total > 0 else 1.0,
                      "income_index": round(min(1.0, max(0.0, (11 - imd) / 10.0
                                                          + 0.05 * (rng.random() - 0.5))), 4),
                      "car_ownership": round(min(1.0, max(0.0, car
                                                         + 0.05 * (rng.random() - 0.5))), 4),
                      "remote_work_propensity": round(min(1.0, max(0.0, base_remote
                                                                   + 0.10 * (rng.random() - 0.5))), 4)})
    fused = data_fusion.fuse_thick_thin(thin, thick, row_ids=zone_ids, col_ids=zone_ids, alpha=0.5)
    attribute_means = {
        attr: round(float(np.mean(means)), 6)
        for attr, means in fused.attribute_means.items()
    }

    privacy_records = []
    for z in base_zones:
        count = max(4, int(float(z["population"]) // 2000))
        for _ in range(count):
            privacy_records.append({
                "zone": z["id"], "borough": z.get("borough", z["name"]),
                "hour": int(rng.integers(0, 24)),
                "day": "weekday" if rng.random() < 0.72 else "weekend",
            })
    privacy = data_fusion.privacy_tradeoff(
        privacy_records, {"Zone": ["zone"], "Borough": ["borough"]},
        {"Hour": ["hour"], "Day": ["day"]})
    return {"thin_total": round(fused.thin_total, 4),
            "fused_total": round(fused.fused_total, 4),
            "totals_preserved": abs(fused.thin_total - fused.fused_total) <= 1e-6 * fused.thin_total,
            "iterations": fused.iterations, "max_error": fused.max_error,
            "thick_records": len(thick), "attributes": list(fused.attribute_means),
            "attribute_means": attribute_means, "privacy": privacy}


def _inspector_report(run_like: dict, wei_result: dict) -> dict:
    reconciliation = inspector.reconcile_od_traces(run_like)
    cs = run_like["demand"].purposes["commute"]["arrays"]["cs_ij"]
    masked = np.where(np.isfinite(cs), cs, -np.inf)
    zone_ids = run_like["demand"].zone_ids
    if np.isfinite(masked).any() and float(masked.max()) > 0:
        i, j = np.unravel_index(int(np.argmax(masked)), cs.shape)
    else:
        i, j = 0, 1
    trace = None
    try:
        trace = inspector.trace_od(run_like, zone_ids[i], zone_ids[j], "commute",
                                   wei_result=wei_result)
    except ValueError:
        pass
    return {"reconciliation": reconciliation,
            "default_pair": {"origin": zone_ids[i], "destination": zone_ids[j]},
            "trace": trace}


def _advanced_appraisal(scenario, demand, base_model, scheme_model,
                        base_zones, scheme_zones, appraisal) -> dict:
    values = scenario["assumptions"]["values"]
    wei_result = _wei_report(scenario, demand, base_zones, scheme_zones, appraisal)
    run_like = {"scenario": scenario, "demand": demand, "base_model": base_model,
                "scheme_model": scheme_model, "appraisal": appraisal}
    return {
        "nested_logit": _nested_logit_report(demand, base_model, scheme_model, values),
        "wei": wei_result,
        "fusion": _fusion_report(demand, base_zones),
        "consensus": consensus.analyse(),
        "inspector": _inspector_report(run_like, wei_result),
    }

