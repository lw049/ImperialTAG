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
from .tour_abm import (SIX_DIMENSIONS, TourLeg, compare_tour_vs_trips,
                       evaluate_policy)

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


def cmd_serve(args: argparse.Namespace) -> int:
    from .research_web import serve

    serve(host=args.host, port=args.port, open_browser=args.open,
          verbose=args.verbose)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="imperialtag-research",
        description="CIVE70120 research modules: tour ABM, bid-rent land "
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

    s = sub.add_parser("serve", help="launch the research web UI")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8601)
    s.add_argument("--open", action="store_true", help="open the browser")
    s.add_argument("--verbose", action="store_true")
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
