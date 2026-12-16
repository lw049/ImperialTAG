"""Command-line entry point for the CIVE70120 research modules.

    python -m imperialtag.research_cli abm
    python -m imperialtag.research_cli abm --policy '{"agent": ["*"]}' --legs @tour.json
    python -m imperialtag.research_cli bid-rent --input @market.json
    python -m imperialtag.research_cli governance --mode road --exposure trip_generation=0.9
    python -m imperialtag.research_cli serve --open

Every command runs on built-in demo data when no input is given and accepts
``--json`` for machine-readable output. The main ImperialTAG CLI is untouched.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .bid_rent import Bidder, Zone, clear_market
from .flyvbjerg_audit import (governance_gaps, governance_matrix,
                             profile_forecast)
from .junction import analyse_junction, junction_from_dict
from .junction_sumo import write_sumo
from .junction_vissim import write_vissim
from .safety import safety_report
from .tour_abm import (SIX_DIMENSIONS, TourLeg, compare_tour_vs_trips,
                       evaluate_policy)
from .validation import validation_report

DEMO_POLICY: dict[str, list[str]] = {
    "agent": ["heterogeneous_agents", "household_interaction"],
    "activities": ["purpose_chain", "substitution"],
    "facilities": ["capacity", "opening_hours"],
    "location": ["space_time_accessibility"],
    "time": ["time_of_day", "time_budget"],
    "resources": ["vehicle_ownership"],
}
DEMO_LEGS: list[dict] = [
    {"purpose": "work", "start_min": 540, "end_min": 1020, "distance_km": 8.0},
    {"purpose": "shopping", "start_min": 1040, "end_min": 1060, "distance_km": 3.0},
    {"purpose": "home", "start_min": 1080, "end_min": 1110, "distance_km": 5.0},
]
DEMO_ZONES: list[dict] = [
    {"id": "city-centre", "accessibility": 8.0, "supply": 10.0, "base_rent": 0.0},
    {"id": "inner-suburb", "accessibility": 5.0, "supply": 14.0, "base_rent": 0.0},
    {"id": "outer-suburb", "accessibility": 2.0, "supply": 20.0, "base_rent": 0.0},
]
DEMO_BIDDERS: list[dict] = [
    {"id": "households", "wtp_base": 10.0, "wtp_access": 4.0, "demand": 26.0},
    {"id": "firms", "wtp_base": 8.0, "wtp_access": 5.0, "demand": 22.0},
]
DEMO_COUNTS: dict = {
    "modelled": [105.0, 210.0, 330.0, 90.0],
    "observed": [100.0, 200.0, 300.0, 100.0],
    "labels": ["A", "B", "C", "D"],
}
DEMO_BUS_DELAY: dict = {"modelled_min": {"peak": 3.2, "off_peak": 1.6}}
DEMO_CAPACITIES: dict = {"flows": [900.0, 1200.0, 400.0],
                         "capacities": [1000.0, 1000.0, 500.0]}
DEMO_JUNCTION: dict = {
    "id": "monument",
    "lost_time_s": 5.0,
    "approaches": [
        {"id": "kw_n", "flow_vph": 650, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.08, "pedestrian_crossing_m": 12.0,
         "conflicting_with": ["kw_s", "fish_e"]},
        {"id": "kw_s", "flow_vph": 600, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.10, "pedestrian_crossing_m": 12.0,
         "conflicting_with": ["kw_n"]},
        {"id": "fish_e", "flow_vph": 300, "saturation_vph": 1600, "lanes": 1,
         "bus_share": 0.05, "pedestrian_crossing_m": 9.0,
         "conflicting_with": ["kw_n"]},
    ],
    "stages": [
        {"id": "kw", "movements": ["kw_n", "kw_s"], "min_green_s": 12},
        {"id": "fish", "movements": ["fish_e"], "min_green_s": 8},
    ],
}
DEMO_SAFETY: dict = {
    "before_after": {"site_before": 10, "site_after": 6, "comparison_before": 100,
                     "comparison_after": 110, "spf_before": 10.0,
                     "overdispersion_k": 0.1},
    "near_misses": [{"type": "cycle_car", "severity": "severe"},
                    {"type": "cycle_car", "severity": "moderate"},
                    {"type": "ped_car", "severity": "moderate"},
                    {"type": "ped_bus", "severity": "minor"}],
    "collisions": [{"severity": "serious"}, {"severity": "slight"}],
    "exposure_vkm": 2000000.0,
    "near_miss_before_after": {"before": 40, "after": 25,
                               "exposure_before": 1.0, "exposure_after": 1.1},
    "casualties": [{"group": "pedestrian", "severity": 2},
                   {"group": "pedestrian", "severity": 3},
                   {"group": "cyclist", "severity": 1},
                   {"group": "cyclist", "severity": 2},
                   {"group": "car_occupant", "severity": 3}],
    "exposure_by_group": {"pedestrian": 1000000.0, "cyclist": 500000.0,
                          "car_occupant": 10000000.0},
    "stats19": {"collision": {"date": "2026-03-14", "severity": 2,
                              "lon": -0.086, "lat": 51.5106},
                "casualties": [{"severity": 2, "casualty_class": "pedestrian"}],
                "vehicles": [{"vehicle_type": "car"},
                             {"vehicle_type": "pedal cycle"}]},
}


def _json_arg(value: str):
    """Parse raw JSON or ``@path`` file content."""
    if value.startswith("@"):
        return json.loads(Path(value[1:]).read_text(encoding="utf-8"))
    return json.loads(value)


def _bar(value: float, maximum: float = 10.0, width: int = 20) -> str:
    filled = max(0, min(width, round(width * value / maximum)))
    return "#" * filled + "-" * (width - filled)


def _legs(payload: list[dict]) -> list[TourLeg]:
    return [TourLeg(str(leg["purpose"]), float(leg["start_min"]),
                    float(leg["end_min"]), float(leg["distance_km"]))
            for leg in payload]


def cmd_abm(args: argparse.Namespace) -> int:
    policy = _json_arg(args.policy) if args.policy else DEMO_POLICY
    weights = _json_arg(args.weights) if args.weights else None
    legs_payload = _json_arg(args.legs) if args.legs else DEMO_LEGS
    matrix = evaluate_policy(policy, weights)
    cmp = compare_tour_vs_trips(_legs(legs_payload))
    payload = {
        "matrix": matrix.summary(),
        "tour": {
            "chained": cmp["chained"].summary(),
            "independent": cmp["independent"].summary(),
            "saved_g": cmp["saved_g"],
            "saved_pct": cmp["saved_pct"],
        },
        "legs": list(cmp["chained"].per_leg),
    }
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print("Six-dimensional ABM matrix (1-10)")
    for dim in SIX_DIMENSIONS:
        score = matrix.scores[dim]
        flag = "  <- breaking point" if dim in matrix.breaking_points else ""
        print(f"  {dim.capitalize():<12}{score:5.1f}  {_bar(score)}{flag}")
    print(f"  {'Aggregate':<12}{matrix.aggregate:5.1f}")
    print("\nTour chaining vs independent trips (grams)")
    print(f"  {'pollutant':<10}{'chained':>12}{'independent':>14}{'saved':>10}{'saved %':>10}")
    for pollutant in ("nox", "co", "hc"):
        print(f"  {pollutant.upper():<10}"
              f"{cmp['chained'].totals_g[pollutant]:>12.2f}"
              f"{cmp['independent'].totals_g[pollutant]:>14.2f}"
              f"{cmp['saved_g'][pollutant]:>10.2f}"
              f"{cmp['saved_pct'][pollutant]:>9.1f}%")
    print(f"  starts: chained {cmp['chained'].start_counts}  "
          f"independent {cmp['independent'].start_counts}")
    return 0


def cmd_bid_rent(args: argparse.Namespace) -> int:
    data = _json_arg(args.input) if args.input else {
        "zones": DEMO_ZONES, "bidders": DEMO_BIDDERS}
    zones = [
        Zone(str(z.get("id", f"zone-{i}")), float(z["accessibility"]),
             float(z["supply"]), float(z.get("cost", 0.0)),
             float(z.get("base_rent", 0.0)))
        for i, z in enumerate(data["zones"])
    ]
    bidders = [
        Bidder(str(b.get("id", f"bidder-{i}")), float(b["wtp_base"]),
               float(b["wtp_access"]), float(b["demand"]))
        for i, b in enumerate(data["bidders"])
    ]
    result = clear_market(zones, bidders, beta=args.beta, step=args.step,
                          max_iter=args.max_iter)
    payload = result.summary()
    payload["allocation"] = result.allocation
    payload["bids"] = result.bids
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    status = "converged" if result.converged else "not converged"
    print(f"Endogenous zonal rents ({result.iterations} iterations, {status})")
    print(f"  {'zone':<16}{'rent':>10}{'demand':>10}{'excess':>10}")
    for zone in zones:
        print(f"  {zone.id:<16}{result.rents[zone.id]:>10.2f}"
              f"{result.zone_demand[zone.id]:>10.2f}"
              f"{result.excess_demand[zone.id]:>10.4f}")
    print("\nAllocated plots")
    header = "  " + f"{'bidder':<16}" + "".join(f"{z.id[:12]:>14}" for z in zones)
    print(header)
    for bidder in bidders:
        row = result.allocation[bidder.id]
        print(f"  {bidder.id:<16}" + "".join(f"{row[z.id]:>14.2f}" for z in zones))
    exo = result.exogenous
    print("\nExogenous discrete-choice comparison (fixed planning rents)")
    print(f"  allocation shift        {exo['allocation_shift_plots']:.2f} plots")
    print(f"  consumer surplus delta  {exo['consumer_surplus_delta']:.2f}")
    print(f"  revalued zones          {', '.join(exo['zones_revalued']) or '-'}")
    print(f"  devalued zones          {', '.join(exo['zones_devalued']) or '-'}")
    return 0


def cmd_governance(args: argparse.Namespace) -> int:
    exposure: dict[str, float] = {}
    for item in args.exposure or []:
        key, sep, value = item.partition("=")
        if not sep:
            raise ValueError(f"--exposure expects MODE=0..1, got {item!r}")
        exposure[key.strip()] = float(value)
    profile = profile_forecast(args.mode, exposure or None)
    matrix = governance_matrix()
    gaps = governance_gaps(args.available) if args.available is not None else None
    payload = {"profile": profile.summary(), "matrix": matrix, "gaps": gaps}
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Forecast risk profile: {profile.transport_mode}")
    for key in profile.ranking:
        risk = profile.risk_scores[key]
        print(f"  {key:<32}{risk:6.1f}  {_bar(risk, 100.0)}")
    print(f"  {'overall risk index':<32}{profile.overall_risk:6.1f}")
    print("\nRecommended input validation controls")
    for control in profile.recommended_controls:
        print(f"  - {control}")
    print("\nFive Case evidence coverage")
    for case in matrix:
        items = ", ".join(matrix[case]["items"]) or "-"
        print(f"  {case.capitalize():<12}{len(matrix[case]['items']):>2}  {items}")
    if gaps is not None:
        print("\nEvidence gaps")
        for case, detail in gaps.items():
            missing = [k for stage in detail["missing"].values() for k in stage]
            print(f"  {case.capitalize():<12}{'complete' if detail['complete'] else ', '.join(missing)}")
    return 0


def cmd_validation(args: argparse.Namespace) -> int:
    data = _json_arg(args.input) if args.input else {}
    report = validation_report(
        counts=data.get("counts", DEMO_COUNTS),
        bus_delay=data.get("bus_delay", DEMO_BUS_DELAY),
        capacities=data.get("capacities", DEMO_CAPACITIES),
    )
    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    counts = report["counts"]
    print("Count validation (GEH < 5 per pair)")
    for row in counts["rows"]:
        print(f"  {str(row['label']):<6}{row['modelled']:>10.1f}{row['observed']:>10.1f}"
              f"{row['geh']:>8.2f}  {'pass' if row['passed'] else 'FAIL'}")
    print(f"  {counts['count_passing']}/{counts['count']} pass · RMSE {counts['rmse']:.2f} · "
          f"%RMSE {counts['pct_rmse']:.1f} · R2 {counts['r2']:.2f}")
    bus = report["bus_delay"]
    print("\nTfL bus-delay benchmark (min)")
    for period, row in bus["periods"].items():
        print(f"  {period:<10} modelled {row['modelled']:.2f}  forecast {row['forecast']:.2f}  "
              f"{'pass' if row['passed'] else 'FAIL'}")
    caps = report["capacities"]
    print(f"\nCapacity screen: {len(caps['overloaded'])} overloaded of {len(caps['rows'])} "
          f"({caps['share_overloaded']:.0%})")
    print(f"Overall: {'PASS' if report['passed'] else 'FAIL'}")
    return 0


def cmd_junction(args: argparse.Namespace) -> int:
    data = _json_arg(args.input) if args.input else DEMO_JUNCTION
    junction = junction_from_dict(data)
    payload = analyse_junction(junction, window_h=args.window_h)
    if args.sumo_dir:
        written = write_sumo(junction, args.sumo_dir)
        message = (f"SUMO documents written to {args.sumo_dir}: "
                   + ", ".join(path.name for path in written.values()))
        # Keep stdout machine-readable in --json mode.
        print(message, file=sys.stderr if args.json else sys.stdout)
    if args.vissim_dir:
        written = write_vissim(junction, args.vissim_dir)
        message = (f"VISSIM interchange documents written to {args.vissim_dir}: "
                   + ", ".join(path.name for path in written.values()))
        print(message, file=sys.stderr if args.json else sys.stdout)
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    timing, sim = payload["timing"], payload["simulation"]
    print(f"Signal timing: cycle {timing['cycle_s']:.0f} s, Y {timing['y_total']:.2f}, "
          f"lost {timing['lost_time_s']:.0f} s")
    for stage_id, green in timing["green_by_stage"].items():
        print(f"  stage {stage_id:<10} green {green:5.1f} s")
    print("\nApproach performance")
    print(f"  {'approach':<10}{'flow':>8}{'capacity':>10}{'v/c':>7}{'delay s':>9}"
          f"{'queue':>8}  LOS")
    for approach_id, row in sim["approaches"].items():
        print(f"  {approach_id:<10}{row['flow_vph']:>8.0f}{row['capacity_vph']:>10.0f}"
              f"{row['degree_of_saturation']:>7.2f}{row['delay_s']:>9.1f}"
              f"{row['queue_avg_veh']:>8.1f}  {row['los']}")
    print(f"  junction LOS {sim['junction_los']} · average delay "
          f"{sim['average_delay_s']:.1f} s/veh · oversaturated {sim['oversaturated']}")

    bus = payload["bus"]
    print(f"\nBus delay: {bus['average_bus_delay_s']:.1f} s average, "
          f"{bus['passenger_delay_hr']:.2f} passenger-h, dwell {bus['dwell_s']:.0f} s")
    crossing = payload["crossing"]
    print(f"Pedestrian crossings: max average wait {crossing['max_average_wait_s']:.1f} s, "
          f"max total {crossing['max_total_s']:.1f} s")
    conflicts = payload["conflicts"]
    if conflicts["ranked"]:
        worst = conflicts["ranked"][0]
        print(f"Conflict exposure: {len(conflicts['ranked'])} pairs, worst "
              f"{worst['a']}-{worst['b']} {worst['exposure']:.0f} encounters/h")
    else:
        print("Conflict exposure: no conflicting movement pairs")
    print(f"Loading conflicts inside stages: {len(conflicts['loading_conflicts'])}")
    return 0


def cmd_safety(args: argparse.Namespace) -> int:
    data = _json_arg(args.input) if args.input else DEMO_SAFETY
    report = safety_report(data)
    if args.json:
        print(json.dumps(report, indent=2))
        return 0

    eb = report["before_after"]
    print("Empirical Bayes before-after")
    print(f"  EB weight {eb['eb_weight']:.3f} · expected before {eb['expected_before']:.2f}")
    print(f"  expected after {eb['expected_after']:.2f} vs observed {data['before_after']['site_after']}")
    print(f"  index {eb['index_of_effectiveness']:.3f} · reduction "
          f"{eb['reduction_pct']:.1f}% (95% CI {eb['ci95_low']:.2f}-{eb['ci95_high']:.2f}) · "
          f"p={eb['p_value']:.4f}")
    nm = report["near_misses"]
    print("\nNear misses")
    print(f"  {nm['near_misses']} near misses / {nm['collisions']} collisions "
          f"(ratio {nm['near_miss_per_collision']:.2f})")
    print(f"  {nm['near_miss_rate_per_million_vkm']:.2f} near misses per million veh-km · "
          f"pyramid {nm['severity_pyramid']}")
    ba = report["near_miss_before_after"]
    print(f"  before/after rate ratio {ba['rate_ratio']:.3f} "
          f"({ba['change_pct']:+.1f}%, p={ba['p_value']:.4f})")
    cr = report["casualty_risk"]
    print("\nCasualty risk by user group")
    for group, row in cr["groups"].items():
        print(f"  {group:<14}{row['casualties']:>4} casualties  KSI {row['ksi']:>2}  "
              f"risk ratio {row['risk_ratio']:>6.2f}")
    print(f"  KSI Gini {cr['ksi_gini']:.3f}")
    s19 = report["stats19"]
    print(f"\nSTATS19 collision {s19['date']} · {s19['severity']} · "
          f"{s19['n_vehicles']} vehicles · {s19['n_casualties']} casualties · "
          f"KSI {s19['ksi_casualties']}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .research_web import serve

    serve(host=args.host, port=args.port, open_browser=args.open,
          verbose=args.verbose, allow_remote_writes=args.allow_remote_writes)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="imperialtag-research",
        description="Research modules: tour ABM, bid-rent land "
                    "market and forecast governance.")
    sub = p.add_subparsers(dest="command", required=True)

    a = sub.add_parser("abm", help="score a policy and simulate tour emissions")
    a.add_argument("--policy", help="JSON object (dimension -> indicators) or @file")
    a.add_argument("--weights", help="JSON object of dimension weights or @file")
    a.add_argument("--legs", help="JSON list of tour legs or @file")
    a.add_argument("--json", action="store_true", help="print full JSON")
    a.set_defaults(func=cmd_abm)

    b = sub.add_parser("bid-rent", help="clear an endogenous land market")
    b.add_argument("--input", help="JSON with zones and bidders, or @file")
    b.add_argument("--beta", type=float, default=0.6)
    b.add_argument("--step", type=float, default=1.0)
    b.add_argument("--max-iter", type=int, default=1000)
    b.add_argument("--json", action="store_true", help="print full JSON")
    b.set_defaults(func=cmd_bid_rent)

    g = sub.add_parser("governance", help="Flyvbjerg profile and Five Case matrix")
    g.add_argument("--mode", choices=("rail", "road"), default="rail")
    g.add_argument("--exposure", action="append", metavar="MODE=0..1")
    g.add_argument("--available", nargs="*",
                   help="evidence item keys present (checks for gaps)")
    g.add_argument("--json", action="store_true", help="print full JSON")
    g.set_defaults(func=cmd_governance)

    v = sub.add_parser("validation", help="validate counts and benchmark bus delay")
    v.add_argument("--input", help="JSON with counts/bus_delay/capacities, or @file")
    v.add_argument("--json", action="store_true", help="print full JSON")
    v.set_defaults(func=cmd_validation)

    j = sub.add_parser("junction", help="signal timing, queues, bus, crossing and conflicts")
    j.add_argument("--input", help="JSON junction object, or @file")
    j.add_argument("--window-h", type=float, default=1.0,
                   help="conflict-exposure window in hours")
    j.add_argument("--sumo-dir", help="write SUMO XML documents to this directory")
    j.add_argument("--vissim-dir",
                   help="write VISSIM interchange XML/CSV and the COM template here")
    j.add_argument("--json", action="store_true", help="print full JSON")
    j.set_defaults(func=cmd_junction)

    f = sub.add_parser("safety", help="EB before-after, near misses, casualty risk")
    f.add_argument("--input", help="JSON safety payload, or @file")
    f.add_argument("--json", action="store_true", help="print full JSON")
    f.set_defaults(func=cmd_safety)

    s = sub.add_parser("serve", help="launch the research web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8601)
    s.add_argument("--open", action="store_true", help="open the browser")
    s.add_argument("--verbose", action="store_true")
    s.add_argument("--allow-remote-writes", action="store_true",
                   help="permit POST from non-loopback clients")
    s.set_defaults(func=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
