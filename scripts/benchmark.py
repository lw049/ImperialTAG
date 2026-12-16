#!/usr/bin/env python3
"""Time every scenario end-to-end and enforce the roadmap performance budget.

Usage
-----
    python scripts/benchmark.py                 # all scenarios, 60 s budget
    python scripts/benchmark.py --outputs       # include artefact writing
    python scripts/benchmark.py --no-packs --limit 4 --threshold 30

Runs from a checkout without installing the package (src/ is added to the path).
Exits 1 when the total exceeds the threshold, so CI or a release check can use it.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from imperialtag.config import load_scenario  # noqa: E402
from imperialtag.model import run_model  # noqa: E402
from imperialtag.reporting import assemble_result, write_outputs  # noqa: E402


def scenario_paths(include_packs: bool = True) -> list[Path]:
    paths = sorted((ROOT / "scenarios").glob("*.json"))
    if include_packs:
        paths += sorted((ROOT / "scenarios" / "uk_packs").glob("*.json"))
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--threshold", type=float, default=60.0,
                        help="total budget in seconds (default 60)")
    parser.add_argument("--no-packs", action="store_true",
                        help="only the top-level scenarios")
    parser.add_argument("--limit", type=int, help="stop after N scenarios")
    parser.add_argument("--outputs", action="store_true",
                        help="also write the appraisal artefacts (charts dominate)")
    parser.add_argument("--osm", action="store_true",
                        help="use the cached OSM walk graphs instead of the deterministic network")
    args = parser.parse_args(argv)

    paths = scenario_paths(not args.no_packs)
    if args.limit:
        paths = paths[:args.limit]
    if not paths:
        print("no scenarios found", file=sys.stderr)
        return 2

    print(f"{'scenario':<34}{'seconds':>9}{'BCR':>8}")
    total = 0.0
    worst = (0.0, "")
    for path in paths:
        start = time.perf_counter()
        scenario = load_scenario(path)
        run = run_model(scenario, use_osm=args.osm)
        result = assemble_result(run)
        if args.outputs:
            write_outputs(run, result, ROOT / "outputs" / scenario["slug"])
        elapsed = time.perf_counter() - start
        total += elapsed
        worst = max(worst, (elapsed, path.stem))
        print(f"{path.stem:<34}{elapsed:>9.2f}{result['kpis']['bcr']:>8.2f}")

    verdict = "within" if total <= args.threshold else "OVER"
    print(f"\n{len(paths)} scenarios in {total:.1f} s "
          f"({verdict} the {args.threshold:.0f} s budget); slowest {worst[1]} at {worst[0]:.1f} s")
    return 0 if total <= args.threshold else 1


if __name__ == "__main__":
    raise SystemExit(main())
