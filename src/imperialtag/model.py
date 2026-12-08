"""Model orchestration: network -> demand -> accessibility -> appraisal."""

from __future__ import annotations

import math

import numpy as np

from .config import scenario_services, scenario_zones
from .data_pipeline import is_cached, load_dataset
from .distribution import build_demand
from .generalised_cost import MODES, TransportModel
from .spatial import (WalkNetwork, equity_severance_audit, hansen_accessibility,
                      stop_access_scores)
from .cba import appraise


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

    # Zone-level access change for the choropleth/map.
    # access_min: employment-weighted mean door-to-door minutes (in-vehicle +
    # walk + wait) from the zone on the scheme network, used by the
    # sufficientarian lens.  A mean over opportunities, not the nearest one,
    # so the 15-minute threshold is meaningful.
    best_od: dict[tuple[str, str], float] = {}
    for mode in MODES:
        for (o, d), leg in scheme_model.legs.get("commute", {}).get(mode, {}).items():
            if not leg.available:
                continue
            minutes = leg.ivt_min + leg.walk_min + leg.wait_min
            if minutes < best_od.get((o, d), math.inf):
                best_od[(o, d)] = minutes
    employment = {z["id"]: float(z["employment"]) for z in scheme_zones}
    weighted_time: dict[str, float] = {}
    weighted_emp: dict[str, float] = {}
    for (o, d), minutes in best_od.items():
        e = employment.get(d, 0.0)
        weighted_time[o] = weighted_time.get(o, 0.0) + e * minutes
        weighted_emp[o] = weighted_emp.get(o, 0.0) + e
    access_min = {o: weighted_time[o] / weighted_emp[o]
                  for o in weighted_time if weighted_emp[o] > 0}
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
            "access_min": round(access_min[zid], 2) if zid in access_min else None,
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
