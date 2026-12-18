"""TfL Healthy Streets Check for Designers - junction scoring engine.

This is a Python replication of the TfL workbook
``healthy-streets-check-for-designers.xlsx`` as inspected with GridCraft:

* 31 designer check metrics, each scored 0-3 (equal weight 1);
* every metric contributes to one or more of the 10 Healthy Streets
  Indicators (the workbook's ``P``/``_`` matrix);
* an Indicator percentage is ``sum(metric scores) / (3 x metrics) * 100``;
* the overall Check score is ``sum(Indicator raw scores) / 420 * 100``
  (420 = 31 metrics x 3 points x the workbook's contribution totals);
* ten metrics can score 0 - the known road-danger issues - and any 0 is a
  critical safety/crossing red flag.

The Base ("existing layout") and Proposed ("proposed layout") columns are
aggregated separately. A proposed metric scored ``N/A`` keeps the existing
score, and the bus/station prompt questions zero the affected metrics when
answered ``N`` - both exactly as the workbook formulas do.
"""

from __future__ import annotations

from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Workbook constants (Healthy Streets Check sheet, rows 6-42 and 48-58)
# ---------------------------------------------------------------------------
INDICATORS: tuple[str, ...] = (
    "Pedestrians from all walks of life",
    "Easy to cross",
    "Shade and shelter",
    "Places to stop and rest",
    "Not too noisy",
    "People choose to walk, cycle and use public transport",
    "People feel safe",
    "Things to see and do",
    "People feel relaxed",
    "Clean air",
)

METRICS: dict[int, str] = {
    1: "Total volume of two way motorised traffic",
    2: "Interaction between large vehicles and people cycling",
    3: "Speed of motorised traffic",
    4: "Traffic noise based on peak hour motorised traffic volumes",
    5: "Noise from large vehicles",
    6: "NO2 concentration (from London Atmospheric Emission Inventory)",
    7: "Reducing private car use",
    8: "Ease of crossing side roads for people walking",
    9: "Controlled crossings to meet pedestrian desire lines",
    10: "Type and suitability of pedestrian crossings away from junctions",
    11: "Additional features to support people using controlled crossings",
    12: "Width of clear continuous walking space",
    13: "Sharing of footway with people cycling",
    14: "Collision risk between people cycling and turning motor vehicles",
    15: "Effective width for cycling",
    16: "Impact of kerbside activity on cycling",
    17: "Quality of carriageway surface",
    18: "Quality of footway surface",
    19: "Surveillance of public spaces",
    20: "Provision of cycle parking",
    21: "Street trees",
    22: "Planting at footway-level (excluding trees)",
    23: "Walking distance between resting points (benches and other informal seating)",
    24: "Walking distance between sheltered areas protecting from rain",
    25: "Factors influencing bus passenger journey time",
    26: "Bus stop accessibility",
    27: "Bus lane operation",
    28: "Impact of kerbside activity on bus operations",
    29: "Bus stop connectivity with other public transport services",
    30: "Step-free access from the street to the station entrance",
    31: "Support for interchange between cycling and underground/rail",
}

# Metric -> Indicator contribution matrix, exactly as the workbook's Y:AH
# columns (P = contributes). Each Indicator is the sum of its metrics.
INDICATOR_METRICS: tuple[tuple[int, ...], ...] = (
    (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31),
    (1, 3, 7, 8, 9, 10, 11, 13, 18),
    (21, 24),
    (12, 19, 21, 22, 23),
    (4, 5, 7, 21, 22),
    (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31),
    (1, 2, 3, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22),
    (21, 22, 23, 24),
    (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31),
    (6, 7, 21, 22),
)

MAX_METRIC_SCORE = 3
INDICATOR_MAX: tuple[int, ...] = tuple(
    MAX_METRIC_SCORE * len(metrics) for metrics in INDICATOR_METRICS)
TOTAL_MAX = sum(INDICATOR_MAX)  # 420, matching the workbook O58/P58

# The ten metrics that can score 0: known high-risk road-danger issues.
ZERO_METRICS: frozenset[int] = frozenset({1, 2, 3, 8, 12, 14, 15, 16, 17, 18})
BUS_METRICS: frozenset[int] = frozenset({25, 26, 27, 28})
STATION_METRICS: frozenset[int] = frozenset({29, 30, 31})

_NA_TOKENS = frozenset({"", "N/A", "NA", "X", "NONE", "NULL"})

# Perceived-cost coupling: how a junction Healthy Streets gain translates into
# the active-travel generalised-cost parameters.  Conservative caps keep a
# single junction audit from dominating the appraisal.
WALK_WEIGHT_ELASTICITY = 0.5
INTERCHANGE_ELASTICITY = 0.7
MIN_WALK_FACTOR = 0.60
MIN_INTERCHANGE_FACTOR = 0.50


def is_na(value: Any) -> bool:
    """True for a blank, ``N/A`` or ``X`` metric entry."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip().upper() in _NA_TOKENS
    return False


def _score(value: Any, metric: int) -> float:
    if is_na(value):
        return 0.0
    try:
        score = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"metric {metric}: score must be 0-3, 'N/A' or blank") from None
    if not 0.0 <= score <= MAX_METRIC_SCORE:
        raise ValueError(f"metric {metric}: score {value!r} is outside 0-3")
    return score


def _score_sequence(scores: Any) -> list[Any]:
    if isinstance(scores, dict):
        return [scores.get(str(m), scores.get(m)) for m in METRICS]
    if isinstance(scores, Sequence) and not isinstance(scores, (str, bytes)):
        if len(scores) != len(METRICS):
            raise ValueError(f"expected {len(METRICS)} metric scores, got {len(scores)}")
        return list(scores)
    raise ValueError("metric scores must be a list of 31 values or a metric-id object")


def _flag(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().upper() not in ("N", "NO", "FALSE", "0")
    return bool(value)


def _prompt(value: Any, layout: str) -> bool:
    """Bus/station prompt for one layout; ``value`` may be a bool or a dict."""
    if isinstance(value, dict):
        return _flag(value.get(layout, True))
    if value is None:
        return True
    return _flag(value)


def _pct(raw: float, maximum: float) -> float:
    return round(raw / maximum * 100.0, 6) if maximum else 0.0


def _indicator_entry(index: int, raw_existing: float, raw_proposed: float) -> dict:
    maximum = INDICATOR_MAX[index]
    existing_pct = _pct(raw_existing, maximum)
    proposed_pct = _pct(raw_proposed, maximum)
    return {
        "name": INDICATORS[index],
        "max": maximum,
        "existing_raw": raw_existing,
        "proposed_raw": raw_proposed,
        "existing_pct": existing_pct,
        "proposed_pct": proposed_pct,
        "delta_pct": round(proposed_pct - existing_pct, 6),
    }


def _overall(indicator_rows: list[dict]) -> dict:
    raw_e = sum(row["existing_raw"] for row in indicator_rows)
    raw_p = sum(row["proposed_raw"] for row in indicator_rows)
    existing_pct = _pct(raw_e, TOTAL_MAX)
    proposed_pct = _pct(raw_p, TOTAL_MAX)
    return {
        "existing_raw": raw_e,
        "proposed_raw": raw_p,
        "max": TOTAL_MAX,
        "existing_pct": existing_pct,
        "proposed_pct": proposed_pct,
        "delta_pct": round(proposed_pct - existing_pct, 6),
    }


def _red_flags(metrics: dict[int, dict]) -> list[dict]:
    flags = []
    for metric in sorted(ZERO_METRICS):
        row = metrics.get(metric) or {}
        layouts = [layout for layout in ("existing", "proposed")
                   if row.get(f"{layout}_score") is not None
                   and row.get(f"{layout}_adjusted") == 0]
        if layouts:
            flags.append({
                "metric": metric,
                "name": METRICS[metric],
                "layouts": layouts,
                "message": (f"Metric {metric} scores 0 ({', '.join(layouts)}): a known "
                            "road-danger issue that needs a design response."),
            })
    return flags


def _red_flag_status(flags: list[dict], complete: bool) -> str:
    if flags:
        return "flags"
    if complete:
        return "clear"
    return "incomplete"


# ---------------------------------------------------------------------------
# Public engine
# ---------------------------------------------------------------------------
def evaluate_healthy_streets(metrics_or_scores: dict) -> dict:
    """Score a junction against the TfL Healthy Streets Check.

    Accepts either a metric-level block::

        {"metrics": {"existing": {...31 scores...}, "proposed": {...}},
         "bus_served": {"existing": true, "proposed": true},
         "station_accessible": {"existing": true, "proposed": true}}

    or an indicator-level block (e.g. the Monument Junction scheme PDF)::

        {"indicators": {"units": "raw" | "pct",
                        "existing": [10 values], "proposed": [10 values]}}

    Returns the 10 Indicator sub-scores, the overall Base % vs Proposed %
    score, the net delta and the critical red flags.
    """
    data = metrics_or_scores or {}
    if not isinstance(data, dict):
        raise ValueError("healthy_streets input must be an object")
    if "metrics" in data:
        return _evaluate_metrics(data)
    if "indicators" in data:
        return _evaluate_indicators(data)
    raise ValueError("healthy_streets needs a 'metrics' or 'indicators' block")


def _evaluate_metrics(data: dict) -> dict:
    raw = data.get("metrics") or {}
    existing_scores = _score_sequence(raw.get("existing"))
    proposed_scores = _score_sequence(raw.get("proposed"))
    bus = data.get("bus_served")
    station = data.get("station_accessible")
    prompts = {}
    for layout in ("existing", "proposed"):
        prompts[layout] = {"bus": _prompt(bus, layout), "station": _prompt(station, layout)}

    adjusted = {"existing": [], "proposed": []}
    metric_rows: dict[int, dict] = {}
    complete = True
    for index, metric in enumerate(METRICS):
        base = _score(existing_scores[index], metric)
        if metric in BUS_METRICS and not prompts["existing"]["bus"]:
            base = 0.0
        if metric in STATION_METRICS and not prompts["existing"]["station"]:
            base = 0.0
        # The workbook keeps the existing score when the proposal is N/A, then
        # applies the bus/station prompt (N33 = IF(prompt=N, 0, IF(J=N/A, M, J))).
        proposed = _score(proposed_scores[index], metric)
        proposed_effective = base if is_na(proposed_scores[index]) else proposed
        if metric in BUS_METRICS and not prompts["proposed"]["bus"]:
            proposed_effective = 0.0
        if metric in STATION_METRICS and not prompts["proposed"]["station"]:
            proposed_effective = 0.0
        adjusted["existing"].append(base)
        adjusted["proposed"].append(proposed_effective)
        if is_na(existing_scores[index]):
            complete = False
        metric_rows[metric] = {
            "name": METRICS[metric],
            "existing_score": None if is_na(existing_scores[index]) else round(base, 3),
            "proposed_score": None if is_na(proposed_scores[index]) else round(proposed, 3),
            "existing_adjusted": base,
            "proposed_adjusted": proposed_effective,
            "zero_capable": metric in ZERO_METRICS,
        }

    rows = []
    for i, metrics in enumerate(INDICATOR_METRICS):
        raw_e = sum(adjusted["existing"][m - 1] for m in metrics)
        raw_p = sum(adjusted["proposed"][m - 1] for m in metrics)
        rows.append(_indicator_entry(i, raw_e, raw_p))
    overall = _overall(rows)
    flags = _red_flags(metric_rows)
    zero = {
        "existing": sum(1 for m in ZERO_METRICS
                        if metric_rows[m]["existing_score"] is not None
                        and adjusted["existing"][m - 1] == 0),
        "proposed": sum(1 for m in ZERO_METRICS
                        if metric_rows[m]["proposed_score"] is not None
                        and adjusted["proposed"][m - 1] == 0),
    }
    return {
        "source": "metrics",
        "indicators": rows,
        "overall": overall,
        "red_flags": flags,
        "red_flag_status": _red_flag_status(flags, complete),
        "zero_scores": zero,
        "bus_served": prompts["existing"]["bus"] and prompts["proposed"]["bus"],
        "station_accessible": (prompts["existing"]["station"]
                               and prompts["proposed"]["station"]),
        "metrics": [dict(metric=m, **row) for m, row in metric_rows.items()],
        "published_overall": data.get("published_overall"),
        "source_note": data.get("source"),
    }


def _evaluate_indicators(data: dict) -> dict:
    block = data.get("indicators") or {}
    units = str(block.get("units", "raw")).lower()
    existing = block.get("existing")
    proposed = block.get("proposed")
    for label, values in (("existing", existing), ("proposed", proposed)):
        if not isinstance(values, Sequence) or isinstance(values, (str, bytes)) \
                or len(values) != len(INDICATORS):
            raise ValueError(f"indicators.{label} must be a list of 10 values")
    rows = []
    for i, maximum in enumerate(INDICATOR_MAX):
        try:
            value_e = float(existing[i])
            value_p = float(proposed[i])
        except (TypeError, ValueError):
            raise ValueError(f"indicator {i + 1}: values must be numeric") from None
        if units == "pct":
            raw_e, raw_p = value_e / 100.0 * maximum, value_p / 100.0 * maximum
        else:
            raw_e, raw_p = value_e, value_p
        if not 0.0 <= raw_e <= maximum or not 0.0 <= raw_p <= maximum:
            raise ValueError(f"indicator {i + 1}: value is outside 0-{maximum}")
        rows.append(_indicator_entry(i, raw_e, raw_p))
    overall = _overall(rows)
    flags = [dict(flag) for flag in data.get("red_flags") or []]
    return {
        "source": "indicators",
        "indicators": rows,
        "overall": overall,
        "red_flags": flags,
        "red_flag_status": "flags" if flags else "not_assessed",
        "zero_scores": data.get("zero_scores"),
        "bus_served": data.get("bus_served"),
        "station_accessible": data.get("station_accessible"),
        "metrics": [],
        "published_overall": data.get("published_overall"),
        "source_note": data.get("source"),
    }


# ---------------------------------------------------------------------------
# Helpers used by the appraisal and presentation layers
# ---------------------------------------------------------------------------
def indicator_delta(result: dict, name: str) -> float:
    """Proposed-minus-existing percentage points for one Indicator."""
    for row in result.get("indicators") or []:
        if row.get("name") == name:
            return float(row.get("delta_pct", 0.0))
    return 0.0


def junction_uplift(result: dict) -> dict:
    """Perceived-cost multipliers from the 'Easy to cross' and 'People feel safe' gains.

    A junction that improves crossing ease and perceived safety reduces the
    disutility of walking and of interchange.  The factors are floored so one
    sketch audit cannot swamp the appraisal.
    """
    gain = max(0.0, 0.5 * (indicator_delta(result, "Easy to cross")
                          + indicator_delta(result, "People feel safe"))) / 100.0
    walk_factor = max(MIN_WALK_FACTOR, 1.0 - WALK_WEIGHT_ELASTICITY * gain)
    interchange_factor = max(MIN_INTERCHANGE_FACTOR, 1.0 - INTERCHANGE_ELASTICITY * gain)
    return {
        "gain": round(gain, 6),
        "walk_weight_factor": round(walk_factor, 6),
        "interchange_penalty_factor": round(interchange_factor, 6),
        "easy_to_cross_delta": round(indicator_delta(result, "Easy to cross"), 6),
        "safety_delta": round(indicator_delta(result, "People feel safe"), 6),
    }


def appraisal_summary(result: dict) -> dict:
    """Compact block for AST/SDI/UI: headline scores and the coupling factors."""
    overall = result.get("overall") or {}
    uplift = junction_uplift(result)
    return {
        "existing_pct": overall.get("existing_pct"),
        "proposed_pct": overall.get("proposed_pct"),
        "delta_pct": overall.get("delta_pct"),
        "red_flag_status": result.get("red_flag_status"),
        "red_flags": result.get("red_flags") or [],
        "easy_to_cross_delta": uplift["easy_to_cross_delta"],
        "safety_delta": uplift["safety_delta"],
        "active_travel_delta": round(indicator_delta(
            result, "People choose to walk, cycle and use public transport"), 6),
        "walk_weight_factor": uplift["walk_weight_factor"],
        "interchange_penalty_factor": uplift["interchange_penalty_factor"],
        "source": result.get("source_note"),
    }


def cycle_safety_factor(result: dict | None) -> float:
    """Risk multiplier for cycling from the 'People feel safe' and active-travel gains.

    A junction that improves perceived safety and active-travel quality lowers
    the casualty risk per cycle-km; the factor is floored at 0.5 so one audit
    cannot remove all risk.
    """
    if not result:
        return 1.0
    safety = max(indicator_delta(result, "People feel safe"), 0.0) / 100.0
    active = max(indicator_delta(
        result, "People choose to walk, cycle and use public transport"), 0.0) / 100.0
    return max(0.5, 1.0 - 0.5 * safety - 0.2 * active)


def validate_healthy_streets(block: Any) -> list[str]:
    """Schema-level validation for a scenario ``healthy_streets`` block."""
    if block is None:
        return []
    if not isinstance(block, dict):
        return ["'healthy_streets' must be an object"]
    errors: list[str] = []
    if "metrics" not in block and "indicators" not in block:
        return ["'healthy_streets' needs a 'metrics' or 'indicators' block"]
    published = block.get("published_overall")
    if published is not None:
        if not isinstance(published, dict):
            errors.append("'healthy_streets.published_overall' must be an object")
        else:
            for field in ("existing", "proposed", "change_pp"):
                if field in published and not isinstance(published[field], (int, float)):
                    errors.append(f"'healthy_streets.published_overall.{field}' must be numeric")
    try:
        evaluate_healthy_streets(block)
    except ValueError as exc:
        errors.append(f"'healthy_streets': {exc}")
    return errors
