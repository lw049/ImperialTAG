"""End-to-end count calibration: observed counts against assigned link flows.

The pipeline is the one the data audit asked for:

1. load observed counts (a JSON list, or ``{"counts": [...]}``) with
   :func:`load_count_file` - records name a ``link_id`` (``"origin->destination"``)
   or an ``origin``/``destination`` pair;
2. normalise and validate them with
   :func:`imperialtag.observations.normalise_observations` (kind
   ``link_counts``);
3. run the scenario and re-derive its deterministic assignment network;
4. report GEH, RMSE and regression diagnostics per matched link with
   :func:`imperialtag.validation.validate_counts`, plus an optional
   least-squares scale factor and the validation after scaling.

This is a sketch-model calibration check: it compares the strategic assignment
against external counts, it does not re-estimate the demand model from them.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .assignment import build_od_network, frank_wolfe, path_link_incidence
from .distribution import estimate_od_matrix, furness
from .observations import normalise_observations
from .validation import calibrate_scale_factor, validate_counts


def load_count_file(path: str | Path) -> list[dict]:
    """Load count records from JSON, deriving ``link_id`` from origin/destination.

    Each record needs ``link_id`` (``"origin->destination"``) or an
    ``origin``/``destination`` pair, plus ``count``.  ``period`` and ``minutes``
    are optional and passed through to the observation schema.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    records = data.get("counts") if isinstance(data, dict) else data
    if not isinstance(records, list):
        raise ValueError("count file must be a list or an object with 'counts'")
    out = []
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("every count record must be an object")
        row = dict(record)
        if "link_id" not in row and row.get("origin") is not None \
                and row.get("destination") is not None:
            row["link_id"] = f"{row['origin']}->{row['destination']}"
        out.append(row)
    return out


def modelled_link_flows(run: dict, k: int = 2) -> tuple[list[str], np.ndarray]:
    """Re-derive a completed run's assignment network and return (link ids, UE flows).

    ``run_model`` reports only assignment summaries, so the deterministic
    Frank-Wolfe assignment is re-run here to expose per-link flows.
    """
    zones = run["base_model"].zones
    values = run["scenario"]["assumptions"]["values"]
    cost = run["demand"].purposes["commute"]["arrays"]["C1"]
    network = build_od_network(zones, cost, k=k,
                               speed_kmh=float(values.get("car_speed_kmh", 30.0)))
    ue = frank_wolfe(network["links"], network["paths"], network["od_flows"],
                     objective="ue", max_iter=100, tol=1e-5)
    return [link.id for link in network["links"]], np.asarray(ue["link_flows"], dtype=float)


def calibrate_counts(scenario: dict, counts: list[dict], *, use_osm: bool = False,
                     scale: bool = False, geh_pass: float = 5.0) -> dict:
    """Run the scenario and validate observed counts against assigned link flows.

    Returns ``{"scenario", "count_records", "links_matched", "links_unmatched",
    "geh_pass_threshold", "validation"}`` and, when ``scale`` is true,
    ``"scale": {"factor", "validation"}`` with the least-squares multiplier
    applied to the modelled flows.  ``validation.passed`` uses the TAG GEH rule.
    """
    from .model import run_model  # local import keeps this module import-light

    run = run_model(scenario, use_osm=use_osm)
    link_ids, flows = modelled_link_flows(run)
    by_link = dict(zip(link_ids, flows))

    normalised = normalise_observations("link_counts", counts)
    if normalised["errors"]:
        raise ValueError(f"invalid count records: {normalised['errors'][:3]}")
    records = normalised["records"]
    if not records:
        raise ValueError("no count records to calibrate against")

    modelled, observed, labels = [], [], []
    unmatched: list[str] = []
    for record in records:
        link = record["link_id"]
        if link not in by_link:
            unmatched.append(link)
            continue
        modelled.append(float(by_link[link]))
        observed.append(float(record["count"]))
        labels.append(link)
    if not modelled:
        raise ValueError("none of the observed links exist in the assignment network")

    out = {
        "scenario": run["scenario"]["slug"],
        "count_records": len(records),
        "links_matched": len(modelled),
        "links_unmatched": sorted(set(unmatched)),
        "geh_pass_threshold": float(geh_pass),
        "validation": validate_counts(modelled, observed, labels, geh_pass=geh_pass),
    }
    if scale:
        factor = calibrate_scale_factor(modelled, observed)
        out["scale"] = {
            "factor": factor,
            "validation": validate_counts([value * factor for value in modelled],
                                          observed, labels, geh_pass=geh_pass),
        }
    return out


def pivot_matrix(model_matrix, target_matrix, max_iter: int = 100,
                 tol: float = 1e-8) -> dict:
    """Furness-pivot a model OD matrix onto a target matrix's row and column totals."""
    model = np.asarray(model_matrix, dtype=float)
    target = np.asarray(target_matrix, dtype=float)
    if model.ndim != 2 or model.shape != target.shape:
        raise ValueError("model_matrix and target_matrix must be 2D with the same shape")
    if np.any(model < 0) or np.any(target < 0):
        raise ValueError("matrices must be non-negative")
    rows = target.sum(axis=1)
    cols = target.sum(axis=0)
    if rows.sum() <= 0:
        raise ValueError("target_matrix must have a positive total")
    balance = furness(model, rows, cols, tol=tol, max_iter=max_iter)
    matrix = balance.matrix
    row_error = float(np.abs(matrix.sum(axis=1) - rows).max())
    col_error = float(np.abs(matrix.sum(axis=0) - cols).max())
    return {"matrix": matrix, "row_error": row_error, "col_error": col_error,
            "iterations": balance.iterations,
            "converged": bool(max(row_error, col_error) < tol)}


def estimate_od_from_counts(run: dict, counts: list[dict], max_iter: int = 100,
                            tol: float = 1e-6) -> dict:
    """Estimate an OD matrix from link counts, seeded with the modelled OD."""
    zones = run["base_model"].zones
    ids = [zone["id"] for zone in zones]
    values = run["scenario"]["assumptions"]["values"]
    arrays = run["demand"].purposes["commute"]["arrays"]
    network = build_od_network(zones, arrays["C1"], k=2,
                               speed_kmh=float(values.get("car_speed_kmh", 30.0)))
    link_ids = [link.id for link in network["links"]]
    od_pairs = network["od_pairs"]
    if not od_pairs:
        raise ValueError("the assignment network has no OD paths")
    # Each OD owns k grouped paths; split its demand equally across them.
    incidence = path_link_incidence(network["paths"], link_ids)
    group = incidence.shape[1] // len(od_pairs)
    path_incidence = incidence.reshape(incidence.shape[0], len(od_pairs), group).mean(axis=2)

    index = {zone_id: i for i, zone_id in enumerate(ids)}
    prior = np.array([arrays["T1"][index[o], index[d]] for o, d in od_pairs], dtype=float)

    normalised = normalise_observations("link_counts", counts)
    if normalised["errors"]:
        raise ValueError(f"invalid count records: {normalised['errors'][:3]}")
    link_index = {link_id: a for a, link_id in enumerate(link_ids)}
    observed = np.zeros(len(link_ids))
    matched: list[int] = []
    for record in normalised["records"]:
        a = link_index.get(record["link_id"])
        if a is None or a in matched:
            continue
        observed[a] = float(record["count"])
        matched.append(a)
    if not matched:
        raise ValueError("none of the observed links exist in the assignment network")

    estimate = estimate_od_matrix(observed[matched], path_incidence[matched], prior,
                                  max_iter=max_iter, tol=tol)
    matrix = np.zeros((len(ids), len(ids)))
    for column, (origin, destination) in enumerate(od_pairs):
        matrix[index[origin], index[destination]] = estimate["matrix"][column]
    return {"matrix": matrix, "link_ids": [link_ids[a] for a in matched],
            "estimate": estimate,
            "validation": validate_counts(estimate["link_counts"], observed[matched],
                                          labels=[link_ids[a] for a in matched])}


def validation_markdown(report: dict) -> str:
    """Render a calibrate_counts report as a capped Markdown table plus a summary."""
    validation = report.get("validation", report)
    rows = validation["rows"]
    lines = ["| Link | Modelled | Observed | GEH | Pass |",
             "| --- | ---: | ---: | ---: | :---: |"]
    for row in rows[:20]:
        mark = "yes" if row["passed"] else "no"
        lines.append(f"| {row['label']} | {row['modelled']:.1f} | {row['observed']:.1f} "
                     f"| {row['geh']:.2f} | {mark} |")
    if len(rows) > 20:
        lines.append(f"\n... {len(rows) - 20} more")
    pct_rmse = "n/a" if not np.isfinite(validation["pct_rmse"]) \
        else f"{validation['pct_rmse']:.1f}%"
    lines.append(f"\n**Summary:** {validation['count_passing']}/{validation['count']} links "
                 f"passing GEH < {validation['geh_pass_threshold']:g} · "
                 f"RMSE {validation['rmse']:.2f} · %RMSE {pct_rmse} · "
                 f"R² {validation['r2']:.3f}")
    return "\n".join(lines)
