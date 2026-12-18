"""ImperialTAG command line interface.

    python -m imperialtag init --name my-scheme
    python -m imperialtag run --scenario scenarios/wlo.json
    python -m imperialtag data --online
    python -m imperialtag serve
    python -m imperialtag verify
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .config import (ScenarioError, load_scenario, outputs_dir, save_scenario,
                     scenarios_dir, template_scenario)
from .data_pipeline import (DATASETS, ensure_all, load_manifest, verify_cache,
                            verify_observed_data)
from .model import run_model
from .reporting import assemble_result, jsonable, write_outputs


def _fmt(value, spec: str = ",.1f") -> str:
    """Format a number that may have been nulled by jsonable (non-finite)."""
    return "n/a" if value is None else format(value, spec)


def _print_summary(result: dict, manifest: dict) -> None:
    k = result["kpis"]
    mc = result["monte_carlo"]
    print(f"\n{result['meta']['name']}  ({result['meta']['slug']})")
    print(f"  BCR               {_fmt(k['bcr'], '.2f')}  ({k['vfm_rating']} value for money)")
    print(f"  NPV               £{_fmt(k['npv_m'])}m")
    print(f"  Benefits / costs  £{_fmt(k['benefits_m'])}m / £{_fmt(k['costs_m'])}m")
    print(f"  User benefits     £{_fmt(k['user_benefits_m'])}m")
    print(f"  Daily trips       {_fmt(k['trips_scheme_daily'], ',.0f')}")
    print(f"  Car vkm change    {_fmt(k['car_vkm_change_daily'], '+,.0f')} per day")
    print(f"  Accessibility     {_fmt(k['accessibility_change_pct'], '+.2f')}%")
    print(f"  Monte Carlo P5/P50/P95  {_fmt(mc['p5'], '.2f')} / "
          f"{_fmt(mc['p50'], '.2f')} / {_fmt(mc['p95'], '.2f')}"
          f"  P(BCR>1)={_fmt(None if mc['prob_bcr_gt_1'] is None else mc['prob_bcr_gt_1'] * 100, '.0f')}%")
    print(f"  Outputs           {manifest['out_dir']}  ({len(manifest['files'])} files)")


def cmd_init(args: argparse.Namespace) -> int:
    name = args.name.strip()
    if not name:
        print("error: --name must not be empty", file=sys.stderr)
        return 2
    sc = template_scenario(name)
    path = Path(args.out) if args.out else scenarios_dir() / f"{sc['slug']}.json"
    if path.exists() and not args.force:
        print(f"error: {path} already exists (use --force to overwrite)", file=sys.stderr)
        return 2
    save_scenario(sc, path)
    print(f"Created {path}")
    print(f"Next: edit the zones, stations and services, then run")
    print(f"  python -m imperialtag run --scenario {path}")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    try:
        scenario = load_scenario(args.scenario)
    except ScenarioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.online:
        ensure_all(online=True)
    run = run_model(scenario)
    result = assemble_result(run)
    out_dir = Path(args.out) if args.out else outputs_dir() / scenario["slug"]
    manifest = write_outputs(run, result, out_dir)
    if args.json:
        public = {k: v for k, v in result.items() if k != "report_markdown"}
        print(json.dumps(public, indent=2))
    else:
        _print_summary(result, manifest)
    return 0


def cmd_data(args: argparse.Namespace) -> int:
    names = args.dataset or None
    if names:
        unknown = [n for n in names if n not in DATASETS]
        if unknown:
            print(f"error: unknown dataset(s): {', '.join(unknown)}", file=sys.stderr)
            return 2
    manifest = ensure_all(online=args.online, force=args.force, names=names,
                          bbox=tuple(args.bbox) if args.bbox else None,
                          observed_online=args.online)
    print(f"{'dataset':<22}{'status':<10}{'records':>10}  source")
    for name, entry in manifest["datasets"].items():
        print(f"{name:<22}{entry['status']:<10}{entry['records']:>10}  {entry['source']}")
        if entry.get("error") or entry.get("refresh_error"):
            print(f"{'':<22}{'':<10}{'':>10}  -> "
                  f"{entry.get('refresh_error') or entry.get('error')}")
    return 1 if any(e.get("status") == "error" for e in manifest["datasets"].values()) else 0


def cmd_serve(args: argparse.Namespace) -> int:
    from .web import serve

    serve(host=args.host, port=args.port, open_browser=args.open, verbose=args.verbose,
          allow_remote_writes=args.allow_remote_writes)
    return 0


def cmd_research(args: argparse.Namespace) -> int:
    from .research_cli import main as research_main

    try:
        return research_main(args.research_args)
    except SystemExit as exc:  # nested argparse --help / usage errors
        return int(exc.code or 0)


def cmd_calibrate(args: argparse.Namespace) -> int:
    from .calibration import (calibrate_counts, estimate_od_from_counts, load_count_file,
                              pivot_matrix, validation_markdown)

    try:
        scenario = load_scenario(args.scenario)
        counts = load_count_file(args.counts)
        report = calibrate_counts(scenario, counts, use_osm=not args.no_osm,
                                  scale=args.scale, geh_pass=args.geh_pass)
        if args.matrix or args.estimate:
            import numpy as np

            from .model import run_model

            run = run_model(scenario, use_osm=not args.no_osm)
            prior = run["demand"].purposes["commute"]["arrays"]["T1"]
            if args.matrix:
                raw = json.loads(Path(args.matrix).read_text(encoding="utf-8"))
                target = np.asarray(raw["matrix"] if isinstance(raw, dict) else raw,
                                    dtype=float)
                report["pivot"] = pivot_matrix(prior, target)
            if args.estimate:
                report["estimate"] = estimate_od_from_counts(run, counts)
        if args.report:
            Path(args.report).write_text(validation_markdown(report), encoding="utf-8")
            if not args.json:  # keep stdout parseable when JSON is requested
                print(f"wrote {args.report}")
    except (ScenarioError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(jsonable(report), indent=2))
    else:
        v = report["validation"]
        print(f"\nCalibration: {report['scenario']}  "
              f"({report['links_matched']} links matched)")
        print(f"  {'link':<28}{'modelled':>12}{'observed':>12}{'GEH':>8}  pass")
        for row in v["rows"][:20]:
            print(f"  {str(row['label']):<28}{row['modelled']:>12.1f}"
                  f"{row['observed']:>12.1f}{row['geh']:>8.2f}"
                  f"  {'yes' if row['passed'] else 'NO'}")
        print(f"  {v['count_passing']}/{v['count']} links pass "
              f"GEH < {v['geh_pass_threshold']:g} · RMSE {v['rmse']:.1f} · "
              f"%RMSE {v['pct_rmse']:.1f} · R2 {v['r2']:.2f}")
        if report["links_unmatched"]:
            print(f"  unmatched: {', '.join(report['links_unmatched'])}")
        if "scale" in report:
            s = report["scale"]
            print(f"  scale factor {s['factor']:.4f} -> "
                  f"{s['validation']['count_passing']}/{s['validation']['count']} pass · "
                  f"RMSE {s['validation']['rmse']:.1f}")
        if "pivot" in report:
            p = report["pivot"]
            print(f"  pivot: row error {p['row_error']:.2e}, col error "
                  f"{p['col_error']:.2e}, converged={p['converged']}")
        if "estimate" in report:
            e = report["estimate"]["estimate"]
            print(f"  OD estimate: {e['iterations']} iterations, max error "
                  f"{e['max_error']:.3g}, converged={e['converged']}")
    return 0 if report["validation"]["passed"] else 1


def cmd_uncertainty(args: argparse.Namespace) -> int:
    from .uncertainty import proportionality_assessment, scenario_set

    scenario = load_scenario(args.scenario)
    appraisal = scenario["assumptions"]["appraisal"]
    prop = proportionality_assessment(float(appraisal.get("capex_m", 0.0)), args.risk)
    report: dict = {"scenario": scenario["slug"], "proportionality": prop}
    if args.run:
        names = args.names or prop["scenarios_recommended"]
        report.update(scenario_set(scenario, names, use_osm=not args.no_osm))
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print(f"\nUncertainty: {scenario['name']}  (scale: {prop['scale']})")
    print(f"  {prop['rationale']}")
    print(f"  recommended scenarios: {', '.join(prop['scenarios_recommended'])}")
    if args.run:
        print(f"  {'scenario':<24}{'BCR':>8}{'NPV £m':>12}")
        for row in report["results"]:
            print(f"  {row['id']:<24}{row['bcr']:>8.2f}{row['npv_m']:>12.1f}")
        summary = report["summary"]
        print(f"  BCR range {summary['bcr']['min']:.2f}-{summary['bcr']['max']:.2f}, "
              f"robust={summary['robust']}, "
              f"below 1: {summary['below_one'] or 'none'}")
    return 0


def cmd_portfolio(args: argparse.Namespace) -> int:
    from .model import run_model
    from .portfolio import (compare_options, efficient_frontier, option_record,
                            portfolio_summary, staged_decision)

    options = []
    for ref in args.scenarios:
        scenario = load_scenario(ref)
        result = assemble_result(run_model(scenario, use_osm=not args.no_osm))
        options.append(option_record(result, name=scenario["name"]))
    comparison = compare_options(options)
    staged = staged_decision(options)
    summary = portfolio_summary(options, budget_m=args.budget)
    report = {"options": options, "comparison": comparison,
              "frontier": efficient_frontier(options),
              "staged": staged, "summary": summary}
    if args.json:
        print(json.dumps(jsonable(report), indent=2))
        return 0
    print(f"\nPortfolio: {len(options)} options")
    print(f"  {'option':<30}{'BCR':>8}{'NPV £m':>12}{'score':>8}")
    for option in options:
        score = comparison["scores"].get(option["id"], 0.0)
        print(f"  {option['id'][:30]:<30}{option['bcr']:>8.2f}"
              f"{option['npv_m']:>12.1f}{score:>8.3f}")
    print(f"  best: {comparison['best']} · frontier: "
          f"{', '.join(o['id'] for o in report['frontier']) or 'none'}")
    print(f"  portfolio BCR {summary['bcr']:.2f} · staged recommendation: "
          f"{staged['recommended']}")
    if summary["package"]:
        print(f"  budget package ({summary['package']['budget_m']:.0f}m): "
              f"{', '.join(summary['package']['options']) or 'none'}")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from .exports import docx_export, pdf_export, pptx_export, zip_bundle

    scenario = load_scenario(args.scenario)
    result = assemble_result(run_model(scenario, use_osm=not args.no_osm))
    default_dir = outputs_dir() / scenario["slug"]
    writers = {"pptx": (pptx_export, "presentation.pptx"),
               "docx": (docx_export, "report.docx"),
               "pdf": (pdf_export, "report.pdf")}
    if args.format in writers:
        build, default_name = writers[args.format]
        out = Path(args.out) if args.out else default_dir / default_name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(build(result))
    else:
        out = Path(args.out) if args.out else default_dir / "export.zip"
        zip_bundle(result, out)
    print(f"wrote {out}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    ok, problems = verify_cache()
    manifest = load_manifest()
    print(f"Cache: {len(manifest['datasets'])} datasets, "
          f"{'OK' if ok else 'PROBLEMS'}")
    for name, entry in manifest["datasets"].items():
        print(f"  {name:<22}{entry.get('status', '?'):<10}{entry.get('records', 0):>10}")
    for p in problems:
        print(f"  ! {p}")
    observed_ok, observed_problems = verify_observed_data()
    print(f"Observed data: {'OK' if observed_ok else 'PROBLEMS'}")
    for p in observed_problems:
        print(f"  ! {p}")
    if not ok or not observed_ok:
        return 1
    if args.scenarios:
        failures = 0
        for path in sorted(scenarios_dir().glob("*.json")):
            try:
                sc = load_scenario(path)
                run = run_model(sc)
                result = assemble_result(run)
                out = outputs_dir() / sc["slug"]
                m = write_outputs(run, result, out)
                print(f"  scenario {sc['slug']:<16} BCR {_fmt(result['kpis']['bcr'], '.2f')}  "
                      f"{len(m['files'])} files -> {out}")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"  ! scenario {path.name}: {type(exc).__name__}: {exc}")
        if failures:
            return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="imperialtag",
        description="ImperialTAG - UK Transport Planning & Policy Appraisal Suite "
                    "(WebTAG + Five Cases).")
    p.add_argument("--version", action="version", version=f"ImperialTAG {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    i = sub.add_parser("init", help="scaffold a new scenario JSON")
    i.add_argument("--name", required=True, help="scenario name, e.g. 'Bakerloo Extension'")
    i.add_argument("--out", help="output path (default scenarios/<slug>.json)")
    i.add_argument("--force", action="store_true", help="overwrite an existing file")
    i.set_defaults(func=cmd_init)

    r = sub.add_parser("run", help="run the appraisal for a scenario")
    r.add_argument("--scenario", required=True, help="scenario JSON path or slug")
    r.add_argument("--out", help="output directory (default outputs/<slug>)")
    r.add_argument("--online", action="store_true", help="refresh cached datasets from source")
    r.add_argument("--json", action="store_true", help="print the full result JSON")
    r.set_defaults(func=cmd_run)

    c = sub.add_parser("calibrate",
                       help="validate assigned link flows against observed counts")
    c.add_argument("--scenario", required=True, help="scenario JSON path or slug")
    c.add_argument("--counts", required=True,
                   help="counts JSON: a list or {'counts': [...]} with link_id/count")
    c.add_argument("--scale", action="store_true",
                   help="also report the least-squares scale factor")
    c.add_argument("--geh-pass", type=float, default=5.0,
                   help="GEH pass threshold (default 5, the TAG convention)")
    c.add_argument("--no-osm", action="store_true",
                   help="use the deterministic walk network")
    c.add_argument("--json", action="store_true", help="print the full report JSON")
    c.add_argument("--matrix", help="observed OD matrix JSON to pivot the modelled matrix onto")
    c.add_argument("--estimate", action="store_true", help="estimate the OD matrix from the counts")
    c.add_argument("--report", help="write a Markdown validation report to this path")
    c.set_defaults(func=cmd_calibrate)

    d = sub.add_parser("data", help="download/cache the UK evidence base")
    d.add_argument("--online", action="store_true", help="try live sources before fallbacks")
    d.add_argument("--force", action="store_true", help="ignore the existing cache")
    d.add_argument("--dataset", nargs="*", choices=sorted(DATASETS), help="subset of datasets")
    d.add_argument("--bbox", nargs=4, type=float, metavar=("XMIN", "YMIN", "XMAX", "YMAX"),
                   help="download bounding box in lon/lat (default United Kingdom)")
    d.set_defaults(func=cmd_data)
    s = sub.add_parser("serve", help="launch the local web app")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8600)
    s.add_argument("--open", action="store_true", help="open the browser")
    s.add_argument("--verbose", action="store_true", help="log every request")
    s.add_argument("--allow-remote-writes", action="store_true",
                   help="permit POST/DELETE from non-loopback clients")
    s.set_defaults(func=cmd_serve)

    v = sub.add_parser("verify", help="verify the offline cache (and optionally run scenarios)")
    v.add_argument("--scenarios", action="store_true", help="also run every scenario end-to-end")
    v.set_defaults(func=cmd_verify)

    u = sub.add_parser("uncertainty",
                       help="TAG M4 uncertainty: proportionality and bespoke scenarios")
    u.add_argument("--scenario", required=True, help="scenario JSON path or slug")
    u.add_argument("--risk", default="medium", choices=["low", "medium", "high"],
                   help="strategic risk level (default medium)")
    u.add_argument("--names", nargs="*", help="bespoke scenario templates to run")
    u.add_argument("--run", action="store_true",
                   help="run the scenarios and summarise the BCRs")
    u.add_argument("--no-osm", action="store_true",
                   help="use the deterministic walk network")
    u.add_argument("--json", action="store_true", help="print the full report JSON")
    u.set_defaults(func=cmd_uncertainty)

    pf = sub.add_parser("portfolio", help="compare several scenarios as options")
    pf.add_argument("scenarios", nargs="+", help="scenario JSON paths or slugs")
    pf.add_argument("--budget", type=float, help="capital budget for a package (GBP m)")
    pf.add_argument("--no-osm", action="store_true",
                    help="use the deterministic walk network")
    pf.add_argument("--json", action="store_true", help="print the full report JSON")
    pf.set_defaults(func=cmd_portfolio)

    ex = sub.add_parser("export", help="write a portable appraisal bundle (ZIP)")
    ex.add_argument("--scenario", required=True, help="scenario JSON path or slug")
    ex.add_argument("--out", help="output path (default outputs/<slug>/export.zip, "
                                 "presentation.pptx, report.docx or report.pdf)")
    ex.add_argument("--format", choices=["zip", "pptx", "docx", "pdf"], default="zip",
                    help="portable ZIP bundle (default), PowerPoint deck, Word document "
                         "or PDF")
    ex.add_argument("--no-osm", action="store_true",
                    help="use the deterministic walk network")
    ex.set_defaults(func=cmd_export)

    r = sub.add_parser("research",
                       help="research modules (ABM, bid-rent, governance)")
    r.add_argument("research_args", nargs=argparse.REMAINDER,
                   help="subcommand and options, e.g. 'abm --json' or 'serve --open'")
    r.set_defaults(func=cmd_research)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except ScenarioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
