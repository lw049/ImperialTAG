"""Casualty-risk post-processing for the TAG A4.2 accident step.

The A4.2 workflow itself (screening, scoping, significance, distributional
analysis, mitigation) lives in :mod:`imperialtag.sdi`.  This module adds the
road-user casualty view it does not cover: observed casualty records when they
are available, otherwise a clearly-labelled sketch allocation of the
scenario's aggregate STATS19 context.  It also holds the one weighted Gini
helper shared by the safety, distributional and ethical reports.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

import numpy as np


def gini(values, weights=None) -> float:
    """Weighted Gini coefficient of non-negative values (0 = equality).

    Negative values are clipped at zero because the Gini index is defined on
    non-negative quantities; the appraisal reports per-capita benefits.
    """
    v = np.clip(np.asarray(values, dtype=float), 0.0, None)
    w = np.ones_like(v) if weights is None else np.asarray(weights, dtype=float)
    keep = (w > 0) & np.isfinite(v)
    v, w = v[keep], w[keep]
    if v.size == 0 or w.sum() <= 0 or float((v * w).sum()) <= 0:
        return 0.0
    order = np.argsort(v)
    v, w = v[order], w[order]
    p = w / w.sum()
    q = v * w / (v * w).sum()
    cum_q = np.cumsum(q)
    area = float(np.sum(p * (cum_q + np.concatenate(([0.0], cum_q[:-1])))))
    return float(1.0 - area)


def _observed_casualty_risk(safety: dict) -> dict:
    """Normalise a ``safety.casualty_risk`` result into the A4.2 accident block."""
    groups: dict[str, dict] = {}
    for name, row in (safety.get("groups") or {}).items():
        groups[str(name)] = {
            "casualties": row.get("casualties"), "ksi": row.get("ksi"),
            "exposure": row.get("exposure"),
            "casualty_rate": row.get("casualty_rate"),
            "ksi_rate": row.get("ksi_rate"),
            "risk_ratio": row.get("risk_ratio"),
            "ksi_risk_ratio": row.get("ksi_risk_ratio"),
            "ksi_share": row.get("ksi_share"),
            "source": "observed casualty records",
        }
    return {"unit": "TAG A4.2 accidents",
            "basis": safety.get("basis") or "observed casualty records",
            "groups": groups, "overall": safety.get("overall"),
            "ksi_gini": safety.get("ksi_gini"),
            "notes": list(safety.get("notes") or [])
            + ["Normalised from observed casualty records for TAG A4.2."]}


def _sketch_casualty_risk(collisions: dict, cycle: dict | None) -> dict:
    """A4.2 accident block from aggregate STATS19 context (clearly a sketch)."""
    total = max(float(collisions.get("total", 0) or 0), 0.0)
    cyclists = max(float(collisions.get("cycle", 0) or 0), 0.0)
    pedestrians = max(float(collisions.get("pedestrian", 0) or 0), 0.0)
    serious = max(float(collisions.get("serious", 0) or 0), 0.0)
    # One collision can involve both a cyclist and a pedestrian, so involvement
    # can exceed the collision total; the larger figure is the honest denominator.
    involved = max(total, cyclists + pedestrians)
    others = max(involved - cyclists - pedestrians, 0.0)
    counts = {"Cyclists": cyclists, "Pedestrians": pedestrians,
              "Other road users": others}
    denominator = sum(counts.values()) or 1.0
    groups: dict[str, dict] = {}
    remaining = serious
    names = list(counts)
    for index, name in enumerate(names):
        count = counts[name]
        share = count / denominator
        allocated = (round(serious * share, 3) if index < len(names) - 1
                     else round(remaining, 3))
        remaining -= allocated
        groups[name] = {
            "collisions": round(count, 3),
            "involvement_share": round(share, 6),
            "allocated_serious": allocated,
            "exposure": None, "casualty_rate": None, "risk_ratio": None,
            "ksi_share": round(share, 6),
            "source": "collision involvement (sketch)",
        }
    # Cyclists are the one group with a modelled exposure (cycle-km/day).
    cycle_km = float(((cycle or {}).get("km") or {}).get("scheme_daily") or 0.0)
    if cycle_km > 0 and cyclists > 0:
        groups["Cyclists"]["exposure"] = round(cycle_km, 3)
        groups["Cyclists"]["involvement_per_million_cycle_km"] = round(
            cyclists / cycle_km * 1e6, 4)
    return {
        "unit": "TAG A4.2 accidents",
        "basis": "collision involvement (sketch)",
        "groups": groups,
        "overall": {"collisions": round(involved, 3),
                    "collision_total": round(total, 3),
                    "serious": round(serious, 3)},
        "ksi_gini": round(gini([row["allocated_serious"] for row in groups.values()]), 6),
        "notes": [
            "STATS19 context counts collisions, not casualties, and serious "
            "collisions are allocated by involvement share.",
            "Involvement shares overlap when one collision involves several "
            "user types; rates are shown only where exposure is modelled.",
        ],
    }


def observed_casualty_block(casualties, exposure_by_group: dict | None = None) -> dict:
    """A4.2 accident block from observed casualty records.

    ``casualties`` are STATS19-style records carrying ``group`` and
    ``severity``.  With ``exposure_by_group`` (group -> exposure in a
    consistent unit) the block is exactly
    :func:`imperialtag.safety.casualty_risk`: rates, risk ratios and KSI
    shares.  Without exposure the block reports casualty/KSI counts, KSI
    shares and the KSI Gini, and documents why rates are omitted - a rate
    needs a denominator the records do not carry.
    """
    records = [dict(record) for record in (casualties or ())
               if isinstance(record, Mapping)]
    if not records:
        return {"unit": "TAG A4.2 accidents", "basis": "unavailable", "groups": {},
                "overall": None, "ksi_gini": None,
                "notes": ["No casualty records were supplied."]}
    if exposure_by_group:
        from .safety import casualty_risk

        return _observed_casualty_risk(casualty_risk(records, exposure_by_group))

    counts: Counter[str] = Counter()
    ksi: Counter[str] = Counter()
    for record in records:
        group = str(record.get("group", "Unknown"))
        counts[group] += 1
        if str(record.get("severity", "")).strip().lower() in (
                "1", "2", "fatal", "serious", "killed"):
            ksi[group] += 1
    total = sum(counts.values())
    total_ksi = sum(ksi.values())
    groups = {
        group: {"casualties": counts[group], "ksi": ksi[group],
                "exposure": None, "casualty_rate": None, "risk_ratio": None,
                "ksi_share": (ksi[group] / total_ksi if total_ksi else None),
                "source": "observed casualty records"}
        for group in sorted(counts)
    }
    return {
        "unit": "TAG A4.2 accidents",
        "basis": "observed casualty records (no exposure)",
        "groups": groups,
        "overall": {"casualties": total, "ksi": total_ksi, "exposure": None,
                    "casualty_rate": None, "ksi_rate": None},
        "ksi_gini": round(gini([ksi[group] for group in groups]), 6),
        "notes": [
            "Casualty records carry no exposure denominator, so rates and risk "
            "ratios are omitted; KSI shares are of the pooled KSI total.",
            "Supply exposure_by_group to get casualty/KSI rates and risk ratios.",
        ],
    }


def user_group_casualty_risk(collisions: dict | None = None,
                            cycle: dict | None = None,
                            safety: dict | None = None) -> dict:
    """A4.2 accident analysis by road-user group.

    Preference order:

    1. ``safety`` - a ``safety.casualty_risk`` result on observed casualty
       records (per-group rates, risk ratios, KSI shares, KSI Gini);
    2. ``collisions`` - aggregate STATS19 context from the scenario, allocated
       by collision involvement and labelled as a sketch;
    3. ``cycle["collision_context"]`` as a fallback source for (2).

    Returns ``{"unit","basis","groups","overall","ksi_gini","notes"}``; with no
    evidence at all it returns ``basis: "unavailable"`` and no groups rather
    than inventing numbers.
    """
    if safety and isinstance(safety.get("groups"), dict):
        return _observed_casualty_risk(safety)
    context = dict(collisions or {})
    if not context and cycle:
        fallback = cycle.get("collision_context") or {}
        if fallback.get("total") is not None:
            context = {"total": fallback.get("total"), "cycle": fallback.get("cycle")}
    if context:
        return _sketch_casualty_risk(context, cycle)
    return {"unit": "TAG A4.2 accidents", "basis": "unavailable", "groups": {},
            "overall": None, "ksi_gini": None,
            "notes": ["No collision context and no casualty records were supplied."]}
