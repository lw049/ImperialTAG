"""Safety and equity analysis for scheme appraisal.

Offline, deterministic building blocks:

* :func:`empirical_bayes_before_after` - Hauer's empirical Bayes before-after
  estimator: shrink the observed before count toward an SPF, then scale by a
  comparison group to remove period trend.
* :func:`near_miss_analysis` / :func:`near_miss_before_after` - near-miss
  counts, exposure rates, a safety pyramid and a Poisson rate-ratio test.
* :func:`casualty_risk` - casualty/KSI rates per road-user group, risk ratios
  and a Gini concentration of the KSI burden.
* :func:`normalise_stats19` - schema-level tidy-up of a STATS19 collision.

The EB estimator is observational, not a causal RCT, and near-miss counts are noisy proxies for injury risk.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

SEVERITY_BY_CODE = {1: "fatal", 2: "serious", 3: "slight"}  # STATS19 codes
SEVERITY_CODE_BY_LABEL = {v: k for k, v in SEVERITY_BY_CODE.items()}
SEVERITY_ALIASES = {"killed": "fatal", "minor": "slight"}
KSI_SEVERITIES = frozenset({"fatal", "serious"})
CASUALTY_CLASS_BY_CODE = {1: "driver_rider", 2: "passenger", 3: "pedestrian"}
# Safety pyramid, base upwards: near misses outnumber slight, then serious/fatal.
PYRAMID_ORDER = ("near_miss", "slight", "serious", "fatal")
Z95 = 1.959963984540054  # two-sided 95% normal quantile


def _total(records: Any) -> int:
    """Total events from either a plain count or a sequence of records."""
    if isinstance(records, (int, float)):
        total = int(records)
        if total != records or total < 0:
            raise ValueError("counts must be non-negative whole numbers")
        return total
    return len(records)


def _tally(records: Any, key: str, default: str, normalise=None) -> dict[str, int]:
    """Count records by one field; a plain count carries no breakdown."""
    if isinstance(records, (int, float)):
        return {}
    counts: Counter[str] = Counter()
    for record in records:
        label = record.get(key, default) if isinstance(record, Mapping) else record
        if normalise is not None:
            try:
                label = normalise(label)
            except (TypeError, ValueError):
                pass
        counts[str(label)] += 1
    return dict(sorted(counts.items()))


def _severity_label(value: Any) -> str:
    """Normalise a STATS19 severity code or label to fatal/serious/slight."""
    if isinstance(value, bool):
        raise ValueError(f"unknown severity {value!r}")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, int) and value in SEVERITY_BY_CODE:
        return SEVERITY_BY_CODE[value]
    label = str(value).strip().lower()
    if label.isdigit() and int(label) in SEVERITY_BY_CODE:
        return SEVERITY_BY_CODE[int(label)]
    label = SEVERITY_ALIASES.get(label, label)
    if label in SEVERITY_CODE_BY_LABEL:
        return label
    raise ValueError(f"unknown severity {value!r}; expected 1/2/3 or fatal/serious/slight")


def _severity_pyramid(near_total: int, collisions: Any) -> dict[str, int]:
    """Near misses at the base, then collision severities up to fatal."""
    counts: Counter[str] = Counter({"near_miss": near_total})
    if isinstance(collisions, (int, float)) and collisions:
        counts["collision"] += int(collisions)
    elif not isinstance(collisions, (int, float)):
        for record in collisions:
            raw = record.get("severity") if isinstance(record, Mapping) else record
            try:
                label = _severity_label(raw)
            except ValueError:
                # Near-miss-style labels ("high", "low") stay as their own tier.
                label = "collision" if raw is None else str(raw).strip().lower()
            counts[label] += 1
    order = PYRAMID_ORDER + tuple(sorted(set(counts) - set(PYRAMID_ORDER)))
    return {label: counts[label] for label in order if label in counts}


def _gini(values: Sequence[float]) -> float:
    """Gini coefficient of non-negative values: 0 even, 1 fully concentrated."""
    data = [float(value) for value in values]
    total = sum(data)
    if not data or total <= 0:
        return 0.0
    spread = sum(abs(a - b) for a in data for b in data)
    return spread / (2.0 * len(data) * total)


def empirical_bayes_before_after(
    site_before: float,
    site_after: float,
    comparison_before: float,
    comparison_after: float,
    spf_before: float,
    overdispersion_k: float,
) -> dict[str, Any]:
    """Hauer's empirical Bayes before-after estimate for one treated site.

    ``w = 1 / (1 + k * spf_before)`` weights the SPF, so the EB expected
    before count is ``m_b = w * spf_before + (1 - w) * site_before`` with
    ``var(m_b) = (1 - w) * m_b``.  The comparison ratio
    ``r = comparison_after / comparison_before`` gives the expected after
    count without treatment ``m_a = m_b * r`` and ``var(m_a) = r**2 *
    var(m_b)``.  The index of effectiveness is
    ``theta = (site_after / m_a) / (1 + var(m_a) / m_a**2)``, hence
    ``reduction_pct = (1 - theta) * 100``.

    ``overdispersion_k`` is the SPF's NB2 overdispersion (0 = Poisson).  The
    Poisson z-score is ``(site_after - m_a) / sqrt(m_a)`` (negative = fewer
    collisions than expected); the theta CI is log-normal, not causal proof.
    """
    if site_before < 0 or site_after < 0 or comparison_after < 0:
        raise ValueError("accident counts must be non-negative")
    if comparison_before <= 0:
        raise ValueError("comparison_before must be positive")
    if spf_before <= 0:
        raise ValueError("spf_before must be positive")
    if overdispersion_k < 0:
        raise ValueError("overdispersion_k must be non-negative")

    weight = 1.0 / (1.0 + overdispersion_k * spf_before)
    expected_before = weight * spf_before + (1.0 - weight) * site_before
    comparison_ratio = comparison_after / comparison_before
    expected_after = expected_before * comparison_ratio
    if expected_after <= 0:
        raise ValueError("expected after-period accidents must be positive")

    var_before = (1.0 - weight) * expected_before
    var_after = comparison_ratio**2 * var_before
    index = (site_after / expected_after) / (1.0 + var_after / expected_after**2)

    z_score = (site_after - expected_after) / math.sqrt(expected_after)
    p_value = math.erfc(abs(z_score) / math.sqrt(2.0))
    # Delta method on log theta: Poisson noise in the after count plus the
    # uncertainty carried by the EB expected count.
    rel_var = 1.0 / site_after if site_after > 0 else 1.0 / expected_after
    se_log = math.sqrt(rel_var + var_after / expected_after**2)

    return {
        "eb_weight": weight,
        "expected_before": expected_before, "var_expected_before": var_before,
        "comparison_ratio": comparison_ratio,
        "expected_after": expected_after, "var_expected_after": var_after,
        "index_of_effectiveness": index,
        "reduction_pct": (1.0 - index) * 100.0,
        "potential_reduction": expected_after - site_after,
        "poisson_z": z_score, "p_value": p_value,
        "ci95_low": index * math.exp(-Z95 * se_log),
        "ci95_high": index * math.exp(Z95 * se_log),
    }


def near_miss_analysis(
    near_misses: int | Sequence[Mapping[str, Any]],
    collisions: int | Sequence[Mapping[str, Any]],
    exposure_vkm: float | None = None,
    severity_weights: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Summarise near misses against collisions.

    ``near_misses`` and ``collisions`` are plain counts or sequences of record
    mappings (near misses may carry ``type``/``severity``, collisions
    ``severity``).  Returns counts by type and severity, the near-miss per
    collision ratio (``None`` without collisions), rates per million
    vehicle-km when ``exposure_vkm`` is given, and a safety pyramid.
    ``severity_weights`` optionally weights pyramid tiers into a score.
    """
    if not isinstance(near_misses, (int, float)):
        near_misses = list(near_misses)
    if not isinstance(collisions, (int, float)):
        collisions = list(collisions)
    near_total = _total(near_misses)
    collision_total = _total(collisions)

    if exposure_vkm is not None:
        if exposure_vkm <= 0:
            raise ValueError("exposure_vkm must be positive")
        near_rate, collision_rate = near_total / exposure_vkm * 1e6, collision_total / exposure_vkm * 1e6
    else:
        near_rate = collision_rate = None

    pyramid = _severity_pyramid(near_total, collisions)
    weights = severity_weights or {}
    weighted = sum(count * float(weights.get(label, 1.0)) for label, count in pyramid.items())

    return {
        "near_misses": near_total, "collisions": collision_total,
        "near_miss_by_type": _tally(near_misses, "type", "unknown"),
        "near_miss_by_severity": _tally(near_misses, "severity", "unclassified"),
        "collision_by_severity": _tally(collisions, "severity", "collision",
                                        normalise=_severity_label),
        "near_miss_per_collision": near_total / collision_total if collision_total else None,
        "near_miss_rate_per_million_vkm": near_rate,
        "collision_rate_per_million_vkm": collision_rate,
        "severity_pyramid": pyramid, "weighted_severity_score": weighted,
    }


def near_miss_before_after(
    before: int | Sequence[Any],
    after: int | Sequence[Any],
    exposure_before: float | None = None,
    exposure_after: float | None = None,
) -> dict[str, Any]:
    """Poisson rate-ratio test for near misses before and after a scheme.

    ``before``/``after`` are counts (or record sequences); exposures default
    to 1, so with them the ratio is ``(after / exposure_after) /
    (before / exposure_before)`` and otherwise the raw count ratio.  The 95%
    CI is the log-normal (Katz) interval ``RR * exp(+/- 1.96 * se)`` with
    ``se = sqrt(1/after + 1/before)``; the two-sided p-value is the normal
    approximation to ``log(RR)``.  A 0.5 continuity correction applies only to
    zero counts; ``rate_ratio < 1`` means near misses fell.
    """
    before_total = _total(before)
    after_total = _total(after)
    time_before = 1.0 if exposure_before is None else float(exposure_before)
    time_after = 1.0 if exposure_after is None else float(exposure_after)
    if time_before <= 0 or time_after <= 0:
        raise ValueError("exposures must be positive")

    corrected = before_total == 0 or after_total == 0
    a = after_total + 0.5 if corrected else float(after_total)
    b = before_total + 0.5 if corrected else float(before_total)
    ratio = (a / time_after) / (b / time_before)
    se_log = math.sqrt(1.0 / a + 1.0 / b)
    z_score = math.log(ratio) / se_log if se_log else 0.0
    p_value = math.erfc(abs(z_score) / math.sqrt(2.0))

    return {
        "before": before_total, "after": after_total,
        "exposure_before": time_before, "exposure_after": time_after,
        "rate_before": before_total / time_before,
        "rate_after": after_total / time_after,
        "rate_ratio": ratio, "change_pct": (ratio - 1.0) * 100.0,
        "ci95_low": ratio * math.exp(-Z95 * se_log),
        "ci95_high": ratio * math.exp(Z95 * se_log),
        "z": z_score, "p_value": p_value,
        "continuity_correction": corrected,
    }


def casualty_risk(
    casualties: Sequence[Mapping[str, Any]],
    exposure_by_group: Mapping[str, float],
) -> dict[str, Any]:
    """Casualty and KSI rates per road-user group.

    Each casualty is a mapping with a ``group`` and a STATS19 ``severity``
    (1/2/3 or fatal/serious/slight).  ``exposure_by_group`` supplies exposure
    in a consistent unit (trips, vehicle-km, ...) for every casualty group.

    Per group: casualty/KSI counts and rates, severity mix, risk ratios
    against the pooled overall rate and share of the KSI burden.  The
    ``ksi_gini`` is the Gini coefficient of KSI counts across groups
    (0 = evenly spread, 1 = all burden in one group).
    """
    if not isinstance(exposure_by_group, Mapping):
        raise ValueError("exposure_by_group must be a mapping of group -> exposure")
    exposure = {str(group): float(value) for group, value in exposure_by_group.items()}
    if any(value < 0 for value in exposure.values()):
        raise ValueError("exposures must be non-negative")

    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for record in casualties:
        if not isinstance(record, Mapping):
            raise ValueError("each casualty must be a mapping")
        if "group" not in record or "severity" not in record:
            raise ValueError("each casualty requires a 'group' and a 'severity'")
        group = str(record["group"])
        if group not in exposure:
            raise ValueError(f"no exposure supplied for group {group!r}")
        counts[group][_severity_label(record["severity"])] += 1

    total = sum(sum(severity.values()) for severity in counts.values())
    total_ksi = sum(n for severity in counts.values() for label, n in severity.items()
                    if label in KSI_SEVERITIES)
    total_exposure = sum(exposure.values())
    overall_rate = total / total_exposure if total_exposure > 0 else None
    overall_ksi_rate = total_ksi / total_exposure if total_exposure > 0 else None

    groups: dict[str, dict[str, Any]] = {}
    for group in sorted(exposure):
        severity_counts = dict(sorted(counts[group].items()))
        n = sum(severity_counts.values())
        ksi = sum(c for label, c in severity_counts.items() if label in KSI_SEVERITIES)
        value = exposure[group]
        casualty_rate = n / value if value > 0 else None
        ksi_rate = ksi / value if value > 0 else None
        groups[group] = {
            "casualties": n, "ksi": ksi, "exposure": value,
            "casualty_rate": casualty_rate, "ksi_rate": ksi_rate,
            "severity_counts": severity_counts,
            "severity_mix": {label: c / n for label, c in severity_counts.items()} if n else {},
            "risk_ratio": casualty_rate / overall_rate if casualty_rate is not None and overall_rate else None,
            "ksi_risk_ratio": ksi_rate / overall_ksi_rate if ksi_rate is not None and overall_ksi_rate else None,
            "ksi_share": ksi / total_ksi if total_ksi else None,
        }

    return {
        "groups": groups,
        "overall": {
            "casualties": total, "ksi": total_ksi, "exposure": total_exposure,
            "casualty_rate": overall_rate, "ksi_rate": overall_ksi_rate,
        },
        "ksi_gini": _gini([groups[group]["ksi"] for group in groups]),
    }


def _parse_date(value: Any) -> date:
    """Accept a date object, ISO YYYY-MM-DD or UK DD/MM/YYYY."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value).strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date {value!r}; use YYYY-MM-DD or DD/MM/YYYY")


def _casualty_class(value: Any) -> str:
    """STATS19 casualty_class as a label (1 driver/rider, 2 passenger, 3 pedestrian)."""
    if value is None:
        return "unknown"
    if isinstance(value, int) and value in CASUALTY_CLASS_BY_CODE:
        return CASUALTY_CLASS_BY_CODE[value]
    label = str(value).strip().lower()
    aliases = {"1": "driver_rider", "2": "passenger", "3": "pedestrian",
               "driver": "driver_rider", "rider": "driver_rider"}
    return aliases.get(label, label)


def normalise_stats19(
    collision: Mapping[str, Any],
    casualties: Sequence[Mapping[str, Any]] = (),
    vehicles: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Flatten one STATS19 collision, its casualties and vehicles into a tidy dict.

    ``collision`` must carry ``date`` (date, YYYY-MM-DD or DD/MM/YYYY) and
    ``severity`` (1 fatal, 2 serious, 3 slight, or the label).  Coordinates
    are optional complete pairs: ``easting``/``northing`` or
    ``longitude``/``latitude`` (``lon``/``lat`` accepted).  Each casualty needs
    a ``severity``; ``casualty_class`` and ``vehicle_type`` are tallied.
    Unknown severities raise ``ValueError``.
    """
    if not isinstance(collision, Mapping):
        raise ValueError("collision must be a mapping")
    if "date" not in collision or "severity" not in collision:
        raise ValueError("collision requires a 'date' and a 'severity'")
    collision_date = _parse_date(collision["date"])
    severity = _severity_label(collision["severity"])

    easting, northing = collision.get("easting"), collision.get("northing")
    longitude = collision.get("longitude", collision.get("lon"))
    latitude = collision.get("latitude", collision.get("lat"))
    for name, a, b in (("easting/northing", easting, northing),
                      ("longitude/latitude", longitude, latitude)):
        if (a is None) != (b is None):
            raise ValueError(f"{name} must be supplied as a pair")

    casualty_list, vehicle_list = list(casualties), list(vehicles)
    class_counts: Counter[str] = Counter()
    casualty_severities: Counter[str] = Counter()
    ksi = 0
    for casualty in casualty_list:
        if not isinstance(casualty, Mapping) or "severity" not in casualty:
            raise ValueError("each casualty must be a mapping with a 'severity'")
        label = _severity_label(casualty["severity"])
        casualty_severities[label] += 1
        ksi += label in KSI_SEVERITIES
        class_counts[_casualty_class(casualty.get("casualty_class"))] += 1

    vehicle_types: Counter[str] = Counter()
    for vehicle in vehicle_list:
        if not isinstance(vehicle, Mapping):
            raise ValueError("each vehicle must be a mapping")
        vehicle_types[str(vehicle.get("vehicle_type", "unknown"))] += 1

    return {
        "date": collision_date.isoformat(),
        "severity": severity, "severity_code": SEVERITY_CODE_BY_LABEL[severity],
        "easting": easting, "northing": northing,
        "longitude": longitude, "latitude": latitude,
        "n_vehicles": len(vehicle_list),
        "vehicle_types": dict(sorted(vehicle_types.items())),
        "n_casualties": len(casualty_list),
        "casualty_classes": dict(sorted(class_counts.items())),
        "casualty_severities": dict(sorted(casualty_severities.items())),
        "ksi_casualties": ksi,
    }


def safety_report(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Run whichever safety analyses a JSON payload provides.

    Recognised keys: ``before_after`` (kwargs for
    :func:`empirical_bayes_before_after`), ``near_misses`` plus optional
    ``collisions`` / ``exposure_vkm`` / ``severity_weights``,
    ``near_miss_before_after`` (kwargs), ``casualties`` plus
    ``exposure_by_group``, and ``stats19`` (``collision``, ``casualties``,
    ``vehicles``).  This is the shared CLI/API adapter, so the web and command
    line surfaces run exactly the same code.
    """
    if not isinstance(payload, Mapping):
        raise ValueError("payload must be a mapping")
    out: dict[str, Any] = {}
    if "before_after" in payload:
        out["before_after"] = empirical_bayes_before_after(**payload["before_after"])
    if "near_misses" in payload:
        out["near_misses"] = near_miss_analysis(
            payload["near_misses"], payload.get("collisions", 0),
            exposure_vkm=payload.get("exposure_vkm"),
            severity_weights=payload.get("severity_weights"))
    if "near_miss_before_after" in payload:
        out["near_miss_before_after"] = near_miss_before_after(
            **payload["near_miss_before_after"])
    if "casualties" in payload:
        out["casualty_risk"] = casualty_risk(
            payload["casualties"], payload.get("exposure_by_group") or {})
    if "stats19" in payload:
        block = payload["stats19"]
        out["stats19"] = normalise_stats19(block.get("collision", {}),
                                           block.get("casualties", ()),
                                           block.get("vehicles", ()))
    if not out:
        raise ValueError("provide before_after, near_misses, casualties or stats19")
    return out
