"""Model orchestration: network -> demand -> accessibility -> appraisal."""

from __future__ import annotations

import math

import numpy as np

from .config import (ScenarioError, scenario_car_penalties, scenario_junctions,
                     scenario_services, scenario_station_access, scenario_zones)
from .data_pipeline import (is_cached, load_bus_delays, load_dataset,
                            load_observed_counts, load_stats19)
from .distribution import (_cost_stack, _extended_cost_stack, build_demand,
                           crowding_multipliers, service_crowding)
from .generalised_cost import (MODES, PURPOSES, TransportModel,
                               healthy_streets_adjusted_values, mode_index)
from .healthy_streets import evaluate_healthy_streets, junction_uplift
from .safety import safety_report
from .junction import apply_capacity_restraint, capacity_restraint, junction_from_dict
from .place_based import place_based_analysis
from .spatial import (WalkNetwork, equity_severance_audit, hansen_accessibility,
                      stop_access_scores)
from .cba import appraise
from . import consensus, cycling, data_fusion, inspector, mixed_logit, nested_logit, wei

_PLUGINS_LOADED = False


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

    # The transport function re-derives OD from the updated land use and returns
    # base costs plus Hansen access; run_lutm applies congestion feedback to the
    # costs, but accessibility is still base-year.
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


def _apply_appraisal_plugins(scenario: dict, appraisal: dict) -> dict:
    """Run registered appraisal plugins and merge their output under 'plugins'."""
    from . import plugins as plugin_registry

    global _PLUGINS_LOADED
    if not _PLUGINS_LOADED:
        plugin_registry.load_entry_points()
        _PLUGINS_LOADED = True
    results = {}
    for plugin in plugin_registry.available("appraisal"):
        try:
            results[plugin.name] = plugin.func(scenario, appraisal)
        except Exception as exc:  # noqa: BLE001 - a plugin must not break an appraisal
            results[plugin.name] = {"error": f"{type(exc).__name__}: {exc}"}
    if results:
        appraisal["plugins"] = results
    return appraisal

def _junction_comparison(analyses: list[dict]) -> dict | None:
    """Aggregate do-minimum vs do-something junction metrics (base minus scheme).

    A positive delta is an improvement.  Only variants that analysed without
    error are aggregated, and both a base and a scheme variant must exist.
    """
    base = [a for a in analyses if a["in_base"] and "error" not in a]
    scheme = [a for a in analyses if a["in_scheme"] and "error" not in a]
    if not base or not scheme:
        return None

    def summary(rows: list[dict]) -> dict:
        sims = [row["simulation"] for row in rows]
        total_flow = sum(s["total_flow_vph"] for s in sims)
        delay = (sum(s["average_delay_s"] * s["total_flow_vph"] for s in sims) / total_flow
                 if total_flow > 0 else 0.0)
        return {
            "junctions": len(rows),
            "total_delay_veh_h": round(sum(s["total_delay_veh_h"] for s in sims), 4),
            "average_delay_s": round(delay, 4),
            "max_degree_of_saturation": round(
                max(s["max_degree_of_saturation"] for s in sims), 4),
            "bus_passenger_delay_hr": round(
                sum((row.get("bus") or {}).get("passenger_delay_hr", 0.0) for row in rows), 4),
            "max_crossing_wait_s": round(
                max((row.get("crossing") or {}).get("max_average_wait_s", 0.0)
                    for row in rows), 4),
        }

    b, s = summary(base), summary(scheme)
    return {"base": b, "scheme": s,
            "delta": {key: round(b[key] - s[key], 4) for key in b if key != "junctions"}}


def _specialist_reports(scenario: dict) -> dict:
    """Optional junction and validation engines from scenario blocks.

    Each block runs only when the scenario supplies its inputs, so the default
    appraisal is unchanged.  A malformed block records its error in the block
    instead of aborting the appraisal.  ``junction`` may list variants flagged
    ``in_base``/``in_scheme``; ``junction`` stays the scheme analysis and
    ``junctions`` carries every variant.
    """
    out: dict = {"junction": None, "junctions": [], "junction_comparison": None,
                 "validation": None}
    variants = scenario_junctions(scenario)
    if variants:
        from .junction import analyse_junction, junction_from_dict

        analyses = []
        for block in variants:
            row = {"id": str(block.get("id", "junction")),
                   "in_base": bool(block.get("in_base")),
                   "in_scheme": bool(block.get("in_scheme"))}
            try:
                row.update(analyse_junction(
                    junction_from_dict(block),
                    window_h=float(block.get("window_h", 1.0))))
            except Exception as exc:  # noqa: BLE001 - surfaced in the result
                row["error"] = f"{type(exc).__name__}: {exc}"
            analyses.append(row)
        out["junctions"] = analyses
        scheme = next((a for a in analyses if a["in_scheme"]), analyses[0])
        out["junction"] = {k: v for k, v in scheme.items()
                           if k not in ("in_base", "in_scheme")}
        out["junction_comparison"] = _junction_comparison(analyses)
    if scenario.get("validation"):
        try:
            from .validation import validation_report

            payload = scenario["validation"]
            out["validation"] = validation_report(
                counts=payload.get("counts"), bus_delay=payload.get("bus_delay"),
                capacities=payload.get("capacities"))
        except Exception as exc:  # noqa: BLE001
            out["validation"] = {"error": f"{type(exc).__name__}: {exc}"}
    return out


LINK_MATCH_RULE = ("link ids are compared case- and whitespace-insensitively as "
                   "'origin->destination' (=> and the arrow character normalise to ->); "
                   "a record may give link_id or origin plus destination")


def _link_key(value) -> str:
    """Normalised link id for matching observed counts to assigned links."""
    text = str(value or "").strip().lower().replace("→", "->").replace("=>", "->")
    return text.replace(" ", "")


def _match_observed_counts(counts: dict, link_flows: dict[str, float]) -> dict:
    """Validate observed counts against assigned link flows where ids match.

    Matching follows :data:`LINK_MATCH_RULE`; records whose id is missing or
    not in the assignment network are skipped and listed under ``unmatched``.
    When nothing matches the block reports ``status='skipped'`` instead of
    raising, so a scenario with unrelated count ids still appraises.
    """
    by_key = {_link_key(link_id): float(flow)
              for link_id, flow in (link_flows or {}).items()}
    modelled, observed, labels = [], [], []
    matched: list[str] = []
    unmatched: list[str] = []
    for link in counts.get("links") or []:
        link_id = str(link.get("link_id") or "")
        key = _link_key(link_id)
        if not key or key not in by_key:
            unmatched.append(link_id or str(link.get("label") or "?"))
            continue
        modelled.append(by_key[key])
        observed.append(float(link.get("observed") or 0.0))
        labels.append(str(link.get("label") or link_id))
        matched.append(link_id)
    block: dict = {"id_rule": LINK_MATCH_RULE, "matched": matched,
                   "unmatched": sorted(set(unmatched))}
    if not modelled:
        block.update({"status": "skipped",
                      "reason": "no observed link ids match the assigned network"})
        return block
    from .validation import validate_counts

    block.update(validate_counts(modelled, observed, labels))
    return block


def _observed_bus_validation(buses: dict, junction: dict | None) -> dict | None:
    """Benchmark bus delay; a junction supplies the peak measurement.

    Junction flows are a peak-hour model, so its average bus delay (queue plus
    dwell, seconds per bus) replaces the peak row in minutes.  Observed rows
    keep the other periods, and the TfL forecast defaults apply when no
    forecast column was supplied.
    """
    modelled = dict(buses.get("modelled_min") or {})
    forecast = dict(buses.get("forecast_min") or {})
    junction_peak = None
    if junction and "error" not in junction:
        seconds = (junction.get("bus") or {}).get("average_bus_delay_s")
        if seconds is not None:
            junction_peak = round(float(seconds) / 60.0, 4)
            modelled["peak"] = junction_peak
    if not modelled:
        return None
    from .validation import benchmark_bus_delay

    return {"modelled_min": modelled, "forecast_min": forecast,
            "junction_peak_min": junction_peak,
            "junction_supplied_peak": junction_peak is not None,
            "benchmark": benchmark_bus_delay(modelled, forecast)}


# Casualty group -> modelled mode, by substring of the group label.
_GROUP_MODE_HINTS = (("ped", "walk"), ("walk", "walk"), ("cycl", "cycle"),
                     ("bus", "bus"), ("rail", "rail"), ("train", "rail"),
                     ("tube", "rail"), ("metro", "rail"))


def _group_mode(group: str) -> str:
    text = str(group or "").lower()
    for hint, mode in _GROUP_MODE_HINTS:
        if hint in text:
            return mode
    return "car"


def _observed_casualty_risk(stats: dict, demand, scenario: dict) -> tuple[dict, dict | None]:
    """Casualty risk by STATS19 user group with a documented exposure proxy.

    Exposure is daily person-trips by mode in the scheme case: each casualty
    group maps to walk/cycle/bus/rail/car, groups with no modelled mode get the
    mean mode trips, and ``scenario['observed']['exposure_by_group']`` overrides
    any group.  Trips are a transparent proxy for risk comparisons, not
    vehicle-km.
    """
    override: dict[str, float] = {}
    observed = (scenario or {}).get("observed")
    if isinstance(observed, dict) and isinstance(observed.get("exposure_by_group"), dict):
        for group, value in observed["exposure_by_group"].items():
            try:
                override[str(group)] = float(value)
            except (TypeError, ValueError):
                continue  # config validation reports this for loaded scenarios
    shares = dict(getattr(demand, "mode_share_scheme", None) or {}) if demand is not None else {}
    totals = dict(getattr(demand, "totals", None) or {}) if demand is not None else {}
    trips = float(totals.get("trips_scheme_daily", 0.0) or 0.0)
    mode_trips = {str(mode): max(float(share), 0.0) * trips
                  for mode, share in shares.items()}
    mean_trips = (sum(mode_trips.values()) / len(mode_trips)) if mode_trips else max(trips, 1.0)

    exposure: dict[str, float] = {}
    for casualty in stats.get("casualties") or []:
        group = str(casualty.get("group", "Unknown"))
        if group not in exposure:
            exposure[group] = (mode_trips.get(_group_mode(group), mean_trips)
                               or mean_trips or 1.0)
    exposure.update(override)

    basis = {
        "basis": ("daily person-trips by mode in the scheme case: each casualty group "
                  "maps to walk/cycle/bus/rail/car; groups with no modelled mode get the "
                  "mean mode trips; scenario observed.exposure_by_group wins"),
        "trips_scheme_daily": trips,
        "mode_trips": {mode: round(value, 4) for mode, value in sorted(mode_trips.items())},
        "overridden": sorted(override),
    }
    casualties = stats.get("casualties") or []
    if not casualties:
        return basis, None
    from .safety import casualty_risk

    try:
        return basis, casualty_risk(casualties, exposure)
    except ValueError as exc:
        return basis, {"error": f"{type(exc).__name__}: {exc}"}


def _observed_data(scenario: dict | None = None, demand=None,
                   junction: dict | None = None,
                   link_flows: dict[str, float] | None = None) -> dict:
    """Observed counts, bus delays and a STATS19 summary for the appraisal.

    Each dataset follows the documented precedence
    ``scenario['observed'][name]`` > cached dataset > deterministic fallback.
    Loaded with ``write_fallback=False``, so a model run never mutates
    data/cache.  The same block auto-wires the evidence into the appraisal:
    matched link counts into GEH validation, bus delays into the TfL benchmark
    and STATS19 casualties into casualty risk by user group.
    """
    scenario = scenario or {}
    counts = load_observed_counts(write_fallback=False, scenario=scenario)
    buses = load_bus_delays(write_fallback=False, scenario=scenario)
    stats = load_stats19(write_fallback=False, scenario=scenario)
    by_group: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for casualty in stats.get("casualties") or []:
        group = str(casualty.get("group", "Unknown"))
        severity = str(casualty.get("severity", "unknown"))
        by_group[group] = by_group.get(group, 0) + 1
        by_severity[severity] = by_severity.get(severity, 0) + 1
    validation_block = {"counts": _match_observed_counts(counts, link_flows or {}),
                        "bus_delay": _observed_bus_validation(buses, junction)}
    exposure, casualty_risk_block = _observed_casualty_risk(stats, demand, scenario)
    bus_benchmark = (validation_block.get("bus_delay") or {}).get("benchmark") or {}
    return {
        "traffic_counts": counts,
        "bus_delays": buses,
        "stats19": {"status": stats.get("status"), "counts": stats.get("counts"),
                    "by_group": by_group, "by_severity": by_severity},
        "validation": validation_block,
        "casualty_risk": casualty_risk_block,
        "exposure": exposure,
        "summary": {
            "count_sites": len(counts.get("observed") or []),
            "count_sites_matched": len((validation_block.get("counts") or {}).get("matched") or []),
            "bus_periods": sorted((buses.get("modelled_min") or {}).keys()),
            "bus_benchmark_passed": bus_benchmark.get("passed"),
            "collisions": (stats.get("counts") or {}).get("collisions", 0),
            "casualties": (stats.get("counts") or {}).get("casualties", 0),
            "ksi": (stats.get("counts") or {}).get("ksi", 0),
            "casualty_groups": len((casualty_risk_block or {}).get("groups") or {}),
        },
        "ready_for": ["validate_counts", "benchmark_bus_delay", "casualty_risk"],
    }


def _stations_with_access(stations: dict[str, dict],
                          penalties: dict[str, float]) -> dict[str, dict]:
    """Station copies carrying one variant's access penalty minutes."""
    if not penalties:
        return stations
    return {sid: dict(station, access_penalty_min=float(penalties.get(sid, 0.0)))
            for sid, station in stations.items()}


def run_model(scenario: dict, use_osm: bool = True) -> dict:
    """Run the full ImperialTAG model for one scenario (base vs scheme)."""
    base_zones = scenario_zones(scenario, "base")
    scheme_zones = scenario_zones(scenario, "scheme")
    base_services = scenario_services(scenario, "base")
    scheme_services = scenario_services(scenario, "scheme")
    stations = {s["id"]: s for s in scenario["stations"]}
    base_stations = _stations_with_access(stations, scenario_station_access(scenario, "base"))
    scheme_stations = _stations_with_access(stations, scenario_station_access(scenario, "scheme"))
    values = scenario["assumptions"]["values"]
    hs_block = scenario.get("healthy_streets")
    healthy = evaluate_healthy_streets(hs_block) if hs_block else None
    safety_block = scenario.get("safety")
    try:
        safety = safety_report(safety_block) if safety_block else None
    except ValueError as exc:
        raise ScenarioError(f"invalid 'safety' block: {exc}") from exc

    walk = build_walk_network(scenario, use_osm=use_osm)
    cycle_enabled = (any(sv.get("mode") == "cycle" for sv in scenario["services"])
                     or float((values.get("mode_targets") or {}).get("cycle", 0.0) or 0.0) > 0.0)
    base_model = TransportModel(
        base_zones, base_stations, base_services, walk, values,
        cycle_enabled=cycle_enabled, variant="base",
        car_penalties=scenario_car_penalties(scenario, "base")).build()
    if healthy:
        uplift = junction_uplift(healthy)
        scheme_values = healthy_streets_adjusted_values(
            values, uplift["walk_weight_factor"], uplift["interchange_penalty_factor"])
    else:
        scheme_values = values
    scheme_model = TransportModel(
        scheme_zones, scheme_stations, scheme_services, walk, scheme_values,
        cycle_enabled=cycle_enabled, variant="scheme",
        car_penalties=scenario_car_penalties(scenario, "scheme")).build()

    demand = build_demand(scenario, base_model, scheme_model)
    crowding = service_crowding(demand, base_model, scheme_model, values)
    # Opt-in crowding feedback: peak load factors inflate in-vehicle time, the
    # demand is recomputed and the loads refreshed until the multipliers settle.
    iterations = max(int(values.get("crowding_iterations", 0) or 0), 0)
    tolerance = float(values.get("crowding_tolerance", 0.01))
    history: list[dict] = []
    applied: dict[str, dict[str, float]] = {"base": {}, "scheme": {}}
    for iteration in range(iterations):
        multipliers = crowding_multipliers(crowding)
        delta = max((abs(multipliers[v].get(sid, 1.0) - applied[v].get(sid, 1.0))
                     for v in ("base", "scheme")
                     for sid in set(multipliers[v]) | set(applied[v])), default=0.0)
        history.append({"iteration": iteration + 1, "max_multiplier_change": round(delta, 6)})
        if iteration > 0 and delta <= tolerance:
            break
        base_model.crowding_multipliers = multipliers["base"]
        scheme_model.crowding_multipliers = multipliers["scheme"]
        applied = multipliers
        demand = build_demand(scenario, base_model, scheme_model)
        crowding = service_crowding(demand, base_model, scheme_model, values)
    crowding["feedback"] = {
        "enabled": iterations > 0,
        "iterations": len(history),
        "max_iterations": iterations,
        "tolerance": tolerance,
        "converged": not history or history[-1]["max_multiplier_change"] <= tolerance,
        "history": history,
    }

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

    # CIVE70120: agent-based demand engine when enabled. It synthesises a
    # household population from the zones and validates its commute OD against
    # the gravity demand rather than silently replacing it.
    if curriculum.get("abm_demand"):
        try:
            from .tour_abm import (abm_od_matrix, allocate_household_tours,
                                   synthetic_population, validate_population)
            # Household records only: tours derive from them, and the
            # per-person list would be ~500 MB on a million-person scenario.
            population = synthetic_population(base_zones, include_people=False)
            tours = allocate_household_tours(population)
            od = abm_od_matrix(base_zones, tours)
            order = [od["zones"].index(zid) for zid in demand.zone_ids]
            abm = np.array(od["matrix"])[np.ix_(order, order)].ravel()
            gravity = np.asarray(demand.purposes["commute"]["arrays"]["T1"],
                                 dtype=float).ravel()
            agreement_corr = (float(np.corrcoef(abm, gravity)[0, 1])
                              if abm.std() > 0 and gravity.std() > 0 else 0.0)
            gravity_total = float(gravity.sum())
            curriculum_block["abm_demand"] = {
                "households": len(population["households"]),
                "people": sum(int(h["size"]) for h in population["households"]),
                "tours": od["tours"],
                "validation": validate_population(population, base_zones),
                "gravity_agreement": {
                    "correlation": round(agreement_corr, 4),
                    "total_ratio": (round(float(abm.sum()) / gravity_total, 4)
                                    if gravity_total > 0 else 0.0),
                },
            }
        except Exception as exc:  # a research engine must not break an appraisal
            curriculum_block["abm_demand"] = {"error": f"{type(exc).__name__}: {exc}"}

    # CIVE70120: WP1/WP2 assignment and the Price of Anarchy on the commute OD.
    # v2.3: optional scenario "junction" variants restrain link travel times by
    # their approach cost factors (matched on link id or head node); in_base and
    # in_scheme pick which network each variant restrains.
    junction_variants = scenario_junctions(scenario)
    base_junction_factors: dict[str, float] = {}
    junction_factors: dict[str, float] = {}
    junction_summary: dict = {"enabled": False}
    if junction_variants:
        rows = []
        for block in junction_variants:
            restraint = capacity_restraint(junction_from_dict(block))
            factors = {aid: float(row["cost_factor"])
                       for aid, row in restraint["approaches"].items()}
            row = {"id": str(block.get("id", "junction")),
                   "in_base": bool(block.get("in_base")),
                   "in_scheme": bool(block.get("in_scheme")),
                   "converged": restraint["converged"],
                   "oversaturated": restraint["oversaturated"],
                   "total_delay_veh_h": restraint["total_delay_veh_h"]}
            rows.append(row)
            if row["in_base"]:
                base_junction_factors.update(factors)
            if row["in_scheme"]:
                junction_factors.update(factors)
        scheme_rows = [row for row in rows if row["in_scheme"]]
        junction_summary = {"enabled": bool(scheme_rows), "cost_factors": junction_factors,
                            "variants": rows}
        if scheme_rows:
            junction_summary.update({
                "converged": all(row["converged"] for row in scheme_rows),
                "oversaturated": any(row["oversaturated"] for row in scheme_rows),
                "total_delay_veh_h": round(
                    sum(row["total_delay_veh_h"] for row in scheme_rows), 4),
            })
        if base_junction_factors:
            junction_summary["base"] = {
                "cost_factors": base_junction_factors,
                "variants": [row["id"] for row in rows if row["in_base"]],
            }
    junction_links_restrained = 0
    assignment_mode = str(curriculum.get("assignment", "both")).lower()
    link_flows: dict[str, float] = {}
    if assignment_mode == "off":
        assignment_block: dict = {"enabled": False, "requested": assignment_mode}
    else:
        try:
            from .assignment import (build_od_network, class_share_summary,
                                     column_generation, dial, displaced_car_traffic,
                                     frank_wolfe, multi_class_msa,
                                     price_of_anarchy, stochastic_user_equilibrium,
                                     stochastic_user_equilibrium_probit)
            # Feed the demand model's car OD into the assignment network instead
            # of the synthetic 1%-of-residents flows.
            commute_arrays = demand.purposes["commute"]["arrays"]
            car_col = mode_index("car")
            occupancy = max(float(values.get("car_occupancy", 1.2)), 1e-9)
            od_vehicles = np.nan_to_num(
                commute_arrays["T1"] * commute_arrays["p1"][:, :, car_col] / occupancy,
                nan=0.0, posinf=0.0, neginf=0.0)
            od_source = "demand.commute.car"
            if float(od_vehicles.sum()) <= 0:
                od_vehicles, od_source = None, "synthetic"
            network = build_od_network(base_zones, C1, k=2,
                                       speed_kmh=float(values.get("car_speed_kmh", 30.0)),
                                       od_matrix=od_vehicles)
            if junction_factors:
                before = [link.t0 for link in network["links"]]
                network["links"] = apply_capacity_restraint(network["links"], junction_factors)
                junction_links_restrained = sum(
                    1 for old, link in zip(before, network["links"]) if old != link.t0)
            ue = frank_wolfe(network["links"], network["paths"], network["od_flows"],
                             objective="ue", max_iter=100, tol=1e-5)
            link_flows = {link.id: float(flow)
                          for link, flow in zip(network["links"], ue["link_flows"], strict=True)}
            so = frank_wolfe(network["links"], network["paths"], network["od_flows"],
                             objective="so", max_iter=100, tol=1e-5)
            dial_result = dial(network["links"], network["paths"], network["od_flows"],
                               theta=float(values.get("dial_theta", 1.0)),
                               max_iter=50, tol=1e-4)
            probit = stochastic_user_equilibrium_probit(
                network["links"], network["paths"], network["od_flows"],
                sigma=float(values.get("probit_sigma", 0.15)),
                draws=int(values.get("probit_draws", 8)),
                seed=int(values.get("probit_seed", 2026)), max_iter=50, tol=1e-4,
                method=str(values.get("probit_method", "monte_carlo")))
            # 500 MSA iterations no longer converge on the demand-coupled OD;
            # 2000 reaches the 1e-3 fixed-point tolerance on the benchmark set.
            sue = stochastic_user_equilibrium(
                network["links"], network["paths"], network["od_flows"],
                theta=float(values.get("sue_theta", 1.0)), max_iter=2000, tol=1e-3)

            def _summary(res: dict) -> dict:
                out = {k: res.get(k) for k in
                       ("objective", "total_time", "total_cost", "iterations",
                        "gap", "converged", "objective_value", "gap_history")}
                for key in ("theta", "sigma", "draws", "seed", "method"):
                    if key in res:
                        out[key] = res[key]
                if "expected_min_cost" in res:
                    out["expected_min_cost"] = res["expected_min_cost"]
                raw_shares = res.get("path_shares")
                shares = [] if raw_shares is None else [float(s) for s in raw_shares]
                out["path_share_summary"] = {
                    "paths": len(shares),
                    "max": round(max(shares), 6) if shares else 0.0,
                    "mean": round(sum(shares) / len(shares), 6) if shares else 0.0,
                    "top": [round(s, 6) for s in sorted(shares, reverse=True)[:5]],
                }
                out["convergence"] = res.get("convergence")
                return out

            assignment_block = {
                "enabled": True, "requested": assignment_mode,
                "od_source": od_source,
                "links": len(network["links"]), "paths": len(network["paths"]),
                "od_pairs": len(network.get("od_pairs", [])),
                "link_flows": {link.id: float(flow) for link, flow in
                               zip(network["links"], ue["link_flows"], strict=True)},
                "ue": _summary(ue), "so": _summary(so),
                "dial": _summary(dial_result), "probit": _summary(probit),
                "sue": _summary(sue),
                "price_of_anarchy": price_of_anarchy(ue, so),
                "sue_vs_ue_total_time_pct": (
                    round((sue["total_time"] - ue["total_time"]) / ue["total_time"] * 100.0, 4)
                    if ue["total_time"] > 0 else 0.0),
            }
            if bool(curriculum.get("column_generation", False)):
                cg = column_generation(network["links"], network["od_pairs"],
                                       network["od_flows"], k=2, max_iter=10)
                assignment_block["column_generation"] = {
                    "paths": len(cg["paths"]), "iterations": cg["iterations"],
                    "gap": cg["gap"], "converged": cg["converged"],
                    "total_time": cg["total_time"], "added_paths": cg["added_paths"],
                    "gap_history": cg["gap_history"],
                }
            if bool(curriculum.get("multi_class", False)):
                classes = {"car": (0.9, 1.0), "hgv": (0.1, 2.0)}
                mc = multi_class_msa(
                    network["links"], network["paths"],
                    {name: network["od_flows"] * share for name, (share, _) in classes.items()},
                    {name: vot for name, (_, vot) in classes.items()},
                    max_iter=200, tol=1e-3)
                assignment_block["multi_class"] = {
                    "classes": class_share_summary(mc), "iterations": mc["iterations"],
                    "gap": mc["gap"], "per_class_gap": mc["per_class_gap"],
                    "converged": mc["converged"], "total_time": mc["total_time"],
                }
            # Displaced traffic: reassign the car share of the demand OD matrices
            # on the base and scheme networks and diff the link flows.
            assignment_block["displaced_traffic"] = displaced_car_traffic(
                base_zones, C0, C1,
                commute_arrays["T0"] * commute_arrays["p0"][:, :, car_col],
                commute_arrays["T1"] * commute_arrays["p1"][:, :, car_col], k=2,
                speed_kmh=float(values.get("car_speed_kmh", 30.0)),
                occupancy=float(values.get("car_occupancy", 1.0)),
                base_factors=base_junction_factors or None,
                scheme_factors=junction_factors or None)
        except Exception as exc:  # parallel module may still be landing
            assignment_block = {"enabled": True, "requested": assignment_mode,
                                "error": f"{type(exc).__name__}: {exc}"}
    assignment_block["junction_restraint"] = junction_summary | {
        "links_restrained": junction_links_restrained}

    # Frequency-weighted stop access and the equity/severance audit.
    zone_map = {z["id"]: z for z in base_zones}
    station_ids = list(stations)
    access_base = stop_access_scores(station_ids, base_services, walk, zone_map)
    access_scheme = stop_access_scores(station_ids, scheme_services, walk, zone_map)
    equity_flags = equity_severance_audit(base_zones, access_base, access_scheme)

    scenario = dict(scenario)
    scenario["_access_change_pct"] = access_change_pct
    scenario["_healthy_streets"] = healthy
    observed_stats19 = load_stats19(write_fallback=False)
    scenario["_observed_casualties"] = observed_stats19.get("casualties") or []
    appraisal = appraise(scenario, demand, base_model, scheme_model, equity_flags)
    appraisal["advanced"] = _advanced_appraisal(scenario, demand, base_model, scheme_model,
                                                base_zones, scheme_zones, appraisal)
    _apply_appraisal_plugins(scenario, appraisal)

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

    appraisal["advanced"]["place_based"] = place_based_analysis(
        base_zones, appraisal["zone_benefit_m"],
        accessibility={row["id"]: row["delta_access_pct"] for row in zone_rows})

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

    specialists = _specialist_reports(scenario)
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
        "healthy_streets": healthy,
        "crowding": crowding,
        "safety": safety,
        "curriculum": curriculum_block,
        "assignment": assignment_block,
        "observed_data": _observed_data(scenario, demand=demand,
                                         junction=specialists["junction"],
                                         link_flows=link_flows),
        "junction": specialists["junction"],
        "junctions": specialists["junctions"],
        "junction_comparison": specialists["junction_comparison"],
        "validation": specialists["validation"],
    }


# ---------------------------------------------------------------------------
# Advanced appraisal: nested logit, WEIs, data fusion, consensus, glass box
# ---------------------------------------------------------------------------
def _nested_logit_report(demand, base_model, scheme_model, values: dict) -> dict:
    mu = float(values.get("nest_mu", 0.5))
    lam = float(values["logit_lambda"])
    nests = nested_logit.resolve_nests(values)
    # The opt-in nested-active demand carries walk, so mirror its alternative
    # set here; the default demand has the core modes only.
    modes = list(demand.modes)
    extended = "walk" in modes
    # Mixed logit is opt-in: a positive sigma turns on the simulated comparison.
    sigma = float(values.get("mixed_logit_sigma", 0.0))
    draws = int(values.get("mixed_logit_draws", 128))
    keys = ("mnl_base", "mnl_scheme", "nl_base", "nl_scheme", "mx_base", "mx_scheme")
    acc = {k: np.zeros(len(modes)) for k in keys}
    cv_mnl = cv_nl = cv_mixed = weight_total = 0.0
    for purpose in PURPOSES:
        c0 = (_extended_cost_stack(base_model, purpose) if extended
              else _cost_stack(base_model, purpose))
        c1 = (_extended_cost_stack(scheme_model, purpose) if extended
              else _cost_stack(scheme_model, purpose))
        T0 = demand.purposes[purpose]["arrays"]["T0"]
        n = c0.shape[0]
        v0 = np.where(np.isfinite(c0), -lam * c0, -np.inf).reshape(n * n, len(modes))
        v1 = np.where(np.isfinite(c1), -lam * c1, -np.inf).reshape(n * n, len(modes))
        weight = T0.ravel().astype(float)
        diagonal = np.zeros(n * n, dtype=bool)
        diagonal[::n + 1] = True  # i == j cells are intrazonal
        weight[diagonal | ~np.isfinite(v0).any(axis=1) | ~np.isfinite(v1).any(axis=1)
               | (weight <= 0)] = 0.0
        weight_total += float(weight.sum())
        comparison = nested_logit.compare_models_matrix(v0, v1, modes, nests, mu, lam)
        for key, matrix in (("mnl_base", comparison["mnl"]["shares_base"]),
                            ("mnl_scheme", comparison["mnl"]["shares_scheme"]),
                            ("nl_base", comparison["nested"]["shares_base"]),
                            ("nl_scheme", comparison["nested"]["shares_scheme"])):
            acc[key] += (matrix * weight[:, None]).sum(axis=0)
        cv_mnl += float((comparison["mnl"]["cv"] * weight).sum())
        cv_nl += float((comparison["nested"]["cv"] * weight).sum())
        if sigma > 0:  # the simulated model is opt-in and stays per-cell
            for row in np.where(weight > 0)[0]:
                i, j = divmod(int(row), n)
                common = {m: float(c0[i, j, k]) for k, m in enumerate(modes)
                          if np.isfinite(c0[i, j, k]) and np.isfinite(c1[i, j, k])}
                if not common:
                    continue
                mixed = mixed_logit.compare_with_mnl(
                    common, {m: float(c1[i, j, modes.index(m)]) for m in common},
                    {m: sigma for m in common}, draws=draws, lam=lam)
                for key, mode_shares in (("mx_base", mixed["mixed"]["shares_base"]),
                                         ("mx_scheme", mixed["mixed"]["shares_scheme"])):
                    for m, share in mode_shares.items():
                        acc[key][modes.index(m)] += weight[row] * share
                cv_mixed += weight[row] * mixed["mixed"]["cv"]

    def shares(key: str) -> dict[str, float]:
        if weight_total <= 0:
            return {mode: 0.0 for mode in modes}
        return {mode: round(float(acc[key][k] / weight_total), 6)
                for k, mode in enumerate(modes)}

    mnl_scheme, nl_scheme = shares("mnl_scheme"), shares("nl_scheme")
    report = {
        "mu": mu,
        "nests": {k: list(v) for k, v in nests.items()},
        "mnl": {"shares_base": shares("mnl_base"), "shares_scheme": mnl_scheme,
                "cv_gbp_weighted": round(cv_mnl / weight_total, 6) if weight_total else 0.0},
        "nested": {"shares_base": shares("nl_base"), "shares_scheme": nl_scheme,
                   "cv_gbp_weighted": round(cv_nl / weight_total, 6) if weight_total else 0.0},
        "share_difference_scheme": {m: round(nl_scheme[m] - mnl_scheme[m], 6) for m in modes},
        "cv_difference_pct": (round((cv_nl - cv_mnl) / abs(cv_mnl) * 100.0, 4)
                              if cv_mnl else 0.0),
        "red_bus_blue_bus": nested_logit.red_bus_blue_bus(mu),
    }
    if sigma > 0:
        mixed_scheme = shares("mx_scheme")
        report["mixed"] = {
            "sigma": sigma, "draws": draws,
            "shares_base": shares("mx_base"), "shares_scheme": mixed_scheme,
            "cv_gbp_weighted": round(cv_mixed / weight_total, 6) if weight_total else 0.0,
            "share_difference_vs_nl": {m: round(mixed_scheme[m] - nl_scheme[m], 6)
                                       for m in modes},
        }
    return report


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
    if float(thin.sum()) <= 0:
        # A scheme with no trips (e.g. -100% land-use growth) has nothing to fuse.
        return {"thin_total": 0.0, "fused_total": 0.0, "totals_preserved": True,
                "iterations": 0, "max_error": 0.0, "thick_records": 0,
                "attributes": [], "attribute_means": {}, "privacy": []}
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


def _latent_cycling_report(demand, base_model, scheme_model, values: dict) -> dict:
    """Latent cycling demand for the base and scheme OD matrices (WebTAG A5.1).

    Cycle is already an alternative when enabled, so this is an independent
    suppressed-demand estimate: a binary logit between cycling and the best
    motorised alternative, tapered by distance propensity.
    """
    zone_ids = demand.zone_ids
    lam = float(values.get("logit_lambda", 0.08))
    report: dict = {}
    for label, model, matrix in (
            ("base", base_model, demand.purposes["commute"]["arrays"]["T0"]),
            ("scheme", scheme_model, demand.purposes["commute"]["arrays"]["T1"])):
        cost_matrix = model.cost_matrix("commute")
        cycle_costs = {key: value for key, value in cost_matrix.get("cycle", {}).items()
                       if math.isfinite(value)}
        alternative: dict = {}
        for mode in ("rail", "bus", "car"):
            for key, value in cost_matrix.get(mode, {}).items():
                if math.isfinite(value) and value < alternative.get(key, math.inf):
                    alternative[key] = value
        trips = {(o, d): float(matrix[i, j])
                 for i, o in enumerate(zone_ids) for j, d in enumerate(zone_ids)
                 if i != j}
        legs = model.legs.get("commute", {}).get("cycle", {})
        segregated = sum(1 for leg in legs.values()
                         if leg.services or float(getattr(leg, "ivt_weight", 1.0)) < 1.0)
        quality = 0.4 + 0.6 * segregated / len(legs) if legs else 0.0
        report[label] = cycling.latent_cycling_demand(
            model.zones, cycle_costs, alternative, trips, lam=lam, quality=quality)
    report["delta_latent_trips"] = round(
        report["scheme"]["latent_trips"] - report["base"]["latent_trips"], 3)
    report["unit"] = "latent cycle trips per modelled day"
    return report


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
        "latent_cycling": _latent_cycling_report(demand, base_model, scheme_model, values),
        "consensus": consensus.analyse(),
        "inspector": _inspector_report(run_like, wei_result),
    }

