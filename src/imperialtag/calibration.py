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

from .assignment import build_od_network, frank_wolfe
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
