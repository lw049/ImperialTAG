"""TAG Unit A4.2 distributional post-processing for the SDI.

The seven-point SDI matrix in :mod:`imperialtag.cba` is the headline.  This
module adds the two A4.2 pieces the matrix alone does not show:

* stage-1 screening - is an impact large enough, or uneven enough across
  social groups, to deserve distributional assessment?
* accident analysis - severity bands and casualty risk by road-user group,
  either from observed casualty records (the ``safety.casualty_risk`` shape)
  or, when only the scenario's aggregate STATS19 context exists, as a
  clearly-labelled sketch allocation.

Everything is pure and returns plain dicts of Python scalars, so a result can
be dropped straight into the appraisal JSON or a teaching view.  This is a
transparent screening aid, not a substitute for the full A4.2 evidence base.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping

# Seven-point A4.2 scale, identical to cba.SDI_SCALE (a test guards the pair).
SEVERITY_SCALE = {-3: "Large adverse", -2: "Moderate adverse", -1: "Slight adverse",
                  0: "Neutral", 1: "Slight beneficial", 2: "Moderate beneficial",
                  3: "Large beneficial"}

# A4.2 stage-1 defaults: one point of the seven-point scale is the smallest
# change a reader would call material, either in magnitude or between groups.
SPREAD_THRESHOLD = 1.0
MAGNITUDE_THRESHOLD = 1.0


def severity_score(value: float) -> int:
    """Continuous SDI score to the seven-point A4.2 scale (-3..+3).

    Bands are half-open on magnitude: >= 2.5 large, >= 1.5 moderate,
    >= 0.5 slight, otherwise neutral; the sign of ``value`` sets direction.
    """
    value = float(value)
    if not math.isfinite(value):
        return 3 if value > 0 else (-3 if value < 0 else 0)
    magnitude = abs(value)
    if magnitude >= 2.5:
        step = 3
    elif magnitude >= 1.5:
        step = 2
    elif magnitude >= 0.5:
        step = 1
    else:
        step = 0
    return step if value > 0 else (-step if value < 0 else 0)


def severity_label(value: float, scale: dict | None = None) -> str:
    """A4.2 severity label for a continuous score (``scale`` defaults to ours)."""
    table = scale or SEVERITY_SCALE
    return table[severity_score(value)]


def _quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = q * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _gini(values: list[float]) -> float:
    """Gini of non-negative values (0 evenly spread, 1 all in one group)."""
    clean = [max(float(v), 0.0) for v in values]
    total = sum(clean)
    if total <= 0:
        return 0.0
    clean.sort()
    n = len(clean)
    weighted = sum((index + 1) * value for index, value in enumerate(clean))
    return (2.0 * weighted) / (n * total) - (n + 1.0) / n


def screen_impacts(impact_groups: dict, spread_threshold: float = SPREAD_THRESHOLD,
                   magnitude_threshold: float = MAGNITUDE_THRESHOLD) -> dict:
    """A4.2 stage 1: screen each impact on group spread and peak magnitude.

    ``impact_groups`` maps an impact name to its per-group continuous scores.
    An impact is assessed when either the spread between the best and worst
    group, or the largest absolute group score, reaches its threshold.  The
    reason string records which test fired so the judgement is auditable.
    """
    rows: dict[str, dict] = {}
    for impact, scores in impact_groups.items():
        values = [float(score) for score in scores]
        mean = sum(values) / len(values) if values else 0.0
        spread = (max(values) - min(values)) if values else 0.0
        peak = max((abs(value) for value in values), default=0.0)
        reasons = []
        if spread >= float(spread_threshold):
            reasons.append(f"group spread {spread:.2f} >= {float(spread_threshold):g}")
        if peak >= float(magnitude_threshold):
            reasons.append(f"peak |score| {peak:.2f} >= {float(magnitude_threshold):g}")
        rows[impact] = {"scores": values, "mean": round(mean, 4),
                        "spread": round(spread, 4), "peak": round(peak, 4),
                        "screened": bool(reasons),
                        "reason": "; ".join(reasons) or "below A4.2 significance thresholds"}
    assessed = [impact for impact, row in rows.items() if row["screened"]]
    return {"unit": "TAG A4.2 stage 1 (screening)",
            "thresholds": {"spread": float(spread_threshold),
                           "magnitude": float(magnitude_threshold)},
            "impacts": rows, "assessed": assessed,
            "screened_out": [impact for impact in rows if impact not in assessed]}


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
        "ksi_gini": round(_gini([row["allocated_serious"] for row in groups.values()]), 6),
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
        "ksi_gini": round(_gini([ksi[group] for group in groups]), 6),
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
