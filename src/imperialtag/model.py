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


def _curriculum(scenario: dict) -> dict:
    """CIVE70120 curriculum levers (all optional, defaults from config)."""
    return dict((scenario.get("assumptions") or {}).get("curriculum") or {})


def _log_sum_access(zone_ids: list[str], cost: np.ndarray, beta: float, fn) -> dict:
    """Log-sum accessibility A_i = (1/beta) ln sum_j exp(theta U_ij)."""
    idx = {z: i for i, z in enumerate(zone_ids)}
    utility = {(zi, zj): -float(cost[idx[zi], idx[zj]])
               for zi in zone_ids for zj in zone_ids
               if math.isfinite(float(cost[idx[zi], idx[zj]]))}
    try:
        return fn(zone_ids, zone_ids, utility, beta)
    except Exception:
        # Accepting an array utility as well keeps this call compatible across
        # spatial.py variants.
        arr = np.where(np.isfinite(cost), -np.asarray(cost, dtype=float), -1e6)
        return fn(zone_ids, zone_ids, arr, beta)


def _cumulative_access(zone_ids: list[str], cost: np.ndarray, employment: dict,
                       threshold_min: float, fn) -> dict:
    """Cumulative-opportunity accessibility within a travel-time threshold."""
    idx = {z: i for i, z in enumerate(zone_ids)}
    costs = {(zi, zj): float(cost[idx[zi], idx[zj]]) for zi in zone_ids for zj in zone_ids}
    out = fn(zone_ids, zone_ids, costs, employment, threshold_min=threshold_min)
    return out.get("access", out) if isinstance(out, dict) else out


def _lutm_transport_fn(zone_ids, cost, hansen, stations, services, trips):
    """Adapter feeding the existing model into the Manheim LUTM loop."""
    idx = {z: i for i, z in enumerate(zone_ids)}

    # shortcut: the transport function re-derives OD from the updated land use but
    # keeps base-year costs and Hansen access; upgrade when LUTM feeds back speeds.
    def transport_fn(zones: list[dict]) -> dict:
        ids = [z["id"] for z in zones]
        pos = {z: i for i, z in enumerate(ids)}
        pop = np.array([float(z.get("population", 0.0)) for z in zones])
        emp = np.array([float(z.get("employment", 0.0)) for z in zones])
        od = np.outer(pop, emp)
        od = od / max(od.sum(), 1e-9) * max(float(trips), 1.0)
        costs = np.full((len(ids), len(ids)), np.inf)
        access = np.zeros(len(ids))
        service = np.zeros(len(ids))
        for zi in ids:
            if zi not in idx:
                continue
            access[pos[zi]] = hansen.get(zi, 0.0)
            for zj in ids:
                if zj in idx:
                    costs[pos[zi], pos[zj]] = cost[idx[zi], idx[zj]]
        for sv in services:
            freq = 60.0 / max(float(sv.get("headway_min", 10)), 0.1)
            for stop in sv.get("stops", []):
                zid = stations.get(stop, {}).get("zone")
                if zid in pos:
                    service[pos[zid]] += freq
        return {"od": od, "costs": costs, "accessibility": access, "service": service}

    return transport_fn


def _finite_mean(values) -> float:
    vals = [float(v) for v in (values or {}).values() if math.isfinite(float(v))]
    return float(np.mean(vals)) if vals else 0.0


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

    # CIVE70120: accessibility method switch (Hansen stays the headline block).
    curriculum = _curriculum(scenario)
    method = str(curriculum.get("accessibility", "hansen")).lower()
    curriculum_block: dict = {"settings": curriculum, "accessibility_method": method}
    curriculum_block["deterrence"] = {"kind": curriculum.get("deterrence", "exponential"),
                                      "beta": float(values["gravity_lambda"])}
    if curriculum.get("category_analysis"):
        curriculum_block["category_analysis"] = {
            p: d.get("category") for p, d in demand.purposes.items()
            if (d.get("category") or {}).get("enabled")}
    if method in ("log_sum", "cumulative"):
        try:
            if method == "log_sum":
                from .spatial import log_sum_accessibility
                M0 = _log_sum_access(zone_ids, C0, beta, log_sum_accessibility)
                M1 = _log_sum_access(zone_ids, C1, beta, log_sum_accessibility)
            else:
                from .spatial import cumulative_opportunity
                threshold = float(curriculum.get("access_threshold_min", 30.0))
                M0 = _cumulative_access(zone_ids, C0, emp_base, threshold, cumulative_opportunity)
                M1 = _cumulative_access(zone_ids, C1, emp_scheme, threshold, cumulative_opportunity)
            m0, m1 = _finite_mean(M0), _finite_mean(M1)
            curriculum_block["accessibility"] = {
                "method": method, "base_mean": round(m0, 4), "scheme_mean": round(m1, 4),
                "change_pct": round((m1 - m0) / abs(m0) * 100.0, 4) if abs(m0) > 1e-12 else 0.0,
            }
        except Exception as exc:  # parallel module may still be landing
            curriculum_block["accessibility"] = {
                "method": method, "error": f"{type(exc).__name__}: {exc}"}

    # CIVE70120: Manheim land-use/transport interaction when enabled.
    if curriculum.get("lutm_enabled"):
        try:
            from .lutm import run_lutm
            transport_fn = _lutm_transport_fn(zone_ids, C0, A0, stations,
                                              scenario["services"],
                                              demand.totals["trips_base_daily"])
            curriculum_block["lutm"] = run_lutm(
                base_zones, transport_fn,
                years=int(curriculum.get("lutm_years", 5)),
                pop_elasticity=float(curriculum.get("lutm_pop_elasticity", 0.15)),
                emp_elasticity=float(curriculum.get("lutm_emp_elasticity", 0.10)))
        except Exception as exc:  # parallel module may still be landing
            curriculum_block["lutm"] = {"error": f"{type(exc).__name__}: {exc}"}

    # CIVE70120: WP1/WP2 assignment and the Price of Anarchy on the commute OD.
    assignment_mode = str(curriculum.get("assignment", "both")).lower()
    if assignment_mode == "off":
        assignment_block: dict = {"enabled": False, "requested": assignment_mode}
    else:
        try:
            from .assignment import build_od_network, frank_wolfe, price_of_anarchy
            network = build_od_network(base_zones, C1, k=2,
                                       speed_kmh=float(values.get("car_speed_kmh", 30.0)))
            ue = frank_wolfe(network["links"], network["paths"], network["od_flows"],
                             objective="ue", max_iter=100, tol=1e-5)
            so = frank_wolfe(network["links"], network["paths"], network["od_flows"],
                             objective="so", max_iter=100, tol=1e-5)

            def _summary(res: dict) -> dict:
                return {k: res.get(k) for k in
                        ("objective", "total_time", "total_cost", "iterations",
                         "gap", "converged", "objective_value")}

            assignment_block = {
                "enabled": True, "requested": assignment_mode,
                "links": len(network["links"]), "paths": len(network["paths"]),
                "od_pairs": len(network.get("od_pairs", [])),
                "ue": _summary(ue), "so": _summary(so),
                "price_of_anarchy": price_of_anarchy(ue, so),
            }
        except Exception as exc:  # parallel module may still be landing
            assignment_block = {"enabled": True, "requested": assignment_mode,
                                "error": f"{type(exc).__name__}: {exc}"}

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
            "beta": beta, "walk_network_source": walk.source, "method": method,
            "method_results": curriculum_block.get("accessibility"),
        },
        "equity": {"flags": equity_flags,
                   "zones_flagged": len({f["zone"] for f in equity_flags}),
                   "major": sum(1 for f in equity_flags if f["severity"] == "major")},
        "map": {"zones": zone_rows, "stations": station_rows, "corridors": corridors},
        "appraisal": appraisal,
        "curriculum": curriculum_block,
        "assignment": assignment_block,
    }


def mode_share_table(demand) -> dict:
    return {"base": demand.mode_share_base, "scheme": demand.mode_share_scheme}
