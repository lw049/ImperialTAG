"""TAG Unit A4.3 place-based analysis: place profiles, benefits and regeneration.

A4.2 (``sdi.py``) asks *who* is affected; A4.3 asks *where*.  Zones are grouped
into places by a scenario attribute (borough by default) and each place is
profiled, scored for regeneration priority and turned into AST/Five Cases rows.
Indicators are sketch-level planning proxies, not estimated effects.
"""

from __future__ import annotations

import re

import numpy as np

# IMD deciles 1-3 are the most deprived 30% (the same screen spatial.py uses).
DEPRIVED_IMD_MAX = 3
# Deprivation weight in the regeneration score; the rest is employment access.
REGENERATION_DEPRIVATION_WEIGHT = 0.6
# A zone below this car-ownership share counts as car-free in the default groups.
CAR_FREE_OWNERSHIP = 0.30


def _number(zone: dict, key: str, default: float) -> float:
    """Float zone attribute, falling back when it is missing, None or invalid."""
    value = zone.get(key, default)
    try:
        return float(default if value is None else value)
    except (TypeError, ValueError):
        return float(default)


def _zone_value(mapping: dict, zone: dict) -> float:
    """Zone value from a mapping keyed by id (string or original type), else zero."""
    zid = zone.get("id")
    return float(mapping.get(zid, mapping.get(str(zid), 0.0)) or 0.0)


def _weighted(values: list[float], weights: list[float]) -> float:
    """Weighted mean, falling back to the plain mean when weights are zero."""
    total = float(sum(weights))
    if total > 0:
        return float(sum(v * w for v, w in zip(values, weights)) / total)
    return float(sum(values) / len(values)) if values else 0.0


def _slug(text: str) -> str:
    """Lower-case place identifier from a label."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "place"


def _gini(values: list[float], weights: list[float]) -> float:
    """Weighted Gini of non-negative values (0 = equality, 1 = concentration)."""
    # Local copy of cba.gini: this module must stay importable without the
    # appraisal core, which will import place_based once it is integrated.
    v = np.clip(np.asarray(values, dtype=float), 0.0, None)
    w = np.asarray(weights, dtype=float)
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


def _direction(value: float) -> str:
    """AST direction keyword for a signed value."""
    return "beneficial" if value > 0 else "adverse" if value < 0 else "neutral"


def place_profiles(zones: list[dict], grouping: str = "borough") -> dict:
    """Group zones into places and aggregate each place's socio-economic profile."""
    grouped: dict[str, list[dict]] = {}
    for zone in zones:
        label = zone.get(grouping) or zone.get("name") or zone.get("id") or "place"
        grouped.setdefault(str(label), []).append(zone)
    places = []
    for name in sorted(grouped):
        members = grouped[name]
        populations = [max(_number(z, "population", 0.0), 0.0) for z in members]
        imd = [_number(z, "imd_decile", 5.0) for z in members]
        car = [min(1.0, max(0.0, _number(z, "car_ownership", 0.0))) for z in members]
        population = sum(populations)
        deprived_population = sum(p for p, d in zip(populations, imd)
                                  if d <= DEPRIVED_IMD_MAX)
        deprived_share = (deprived_population / population if population > 0 else
                          sum(1 for d in imd if d <= DEPRIVED_IMD_MAX) / len(members))
        places.append({
            "id": _slug(name),
            "name": name,
            "zones": sorted(str(z.get("id", "")) for z in members),
            "population": population,
            "employment": sum(_number(z, "employment", 0.0) for z in members),
            "mean_imd_decile": round(_weighted(imd, populations), 3),
            "car_ownership": round(_weighted(car, populations), 4),
            "deprived_share": round(deprived_share, 4),
        })
    return {"places": places, "n_places": len(places), "grouping": grouping}


def place_based_analysis(zones: list[dict], benefits_by_zone: dict,
                         accessibility: dict | None = None,
                         grouping: str = "borough") -> dict:
    """Per-place benefits, per-capita terms, accessibility and regeneration score."""
    profiles = place_profiles(zones, grouping)
    by_id = {str(z.get("id", "")): z for z in zones}
    places = []
    for profile in profiles["places"]:
        members = [by_id[zid] for zid in profile["zones"] if zid in by_id]
        population = profile["population"]
        benefit = sum(_zone_value(benefits_by_zone, z) for z in members)
        access = (None if accessibility is None else _weighted(
            [_zone_value(accessibility, z) for z in members],
            [max(_number(z, "population", 0.0), 0.0) for z in members]))
        # Regeneration priority: deprivation (IMD 1 = most deprived) plus
        # employment access (jobs per resident, saturating at 1.0).
        deprivation = min(1.0, max(0.0, (10.0 - profile["mean_imd_decile"]) / 9.0))
        pool = profile["employment"] + population
        job_access = profile["employment"] / pool if pool > 0 else 0.0
        regeneration = round(100.0 * (
            REGENERATION_DEPRIVATION_WEIGHT * deprivation
            + (1.0 - REGENERATION_DEPRIVATION_WEIGHT) * job_access), 1)
        places.append({
            **profile,
            "benefit_m": round(benefit, 4),
            "benefit_per_capita_gbp": round(benefit * 1e6 / population
                                            if population > 0 else 0.0, 2),
            "accessibility_delta": None if access is None else round(access, 4),
            "regeneration_score": regeneration,
        })
    per_capita = [p["benefit_per_capita_gbp"] for p in places]
    populations = [p["population"] for p in places]
    most = max(places, key=lambda p: p["benefit_m"]) if places else None
    least = min(places, key=lambda p: p["benefit_m"]) if places else None
    summary = {
        "n_places": len(places),
        "total_benefit_m": round(sum(p["benefit_m"] for p in places), 4),
        "gini_per_capita_benefit": round(_gini(per_capita, populations), 4),
        "population_weighted_mean_benefit_per_capita_gbp": round(
            _weighted(per_capita, populations), 2),
        "most_benefiting_place": most["name"] if most else None,
        "least_benefiting_place": least["name"] if least else None,
    }
    return {"places": places, "summary": summary, "grouping": grouping}


def place_impacts(analysis: dict) -> list[dict]:
    """AST/Five Cases rows for each place's economic, social and environmental effect."""
    rows = []
    for place in analysis.get("places", []):
        benefit = float(place.get("benefit_m", 0.0))
        rows.append({
            "impact": "Economic", "place": place.get("name", ""),
            "measure": "Net benefit (GBP m)", "value": round(benefit, 4),
            "direction": _direction(benefit),
        })
        regeneration = float(place.get("regeneration_score", 0.0))
        rows.append({
            "impact": "Social", "place": place.get("name", ""),
            "measure": "Regeneration score (0-100)", "value": regeneration,
            # Regeneration only counts as an effect where need is high.
            "direction": _direction(benefit) if regeneration >= 50 else "neutral",
        })
        access = place.get("accessibility_delta")
        if access is not None:
            rows.append({
                "impact": "Environmental", "place": place.get("name", ""),
                "measure": "Accessibility change", "value": float(access),
                "direction": _direction(float(access)),
            })
        else:
            car_free = round(1.0 - float(place.get("car_ownership", 0.0)), 4)
            rows.append({
                "impact": "Environmental", "place": place.get("name", ""),
                "measure": "Car-free population share", "value": car_free,
                "direction": "beneficial",
            })
    return rows


def place_accessibility_by_group(zones: list[dict], access: dict,
                                 groups: dict | None = None) -> dict:
    """Accessibility change by social group; ``groups`` maps a group name to zone ids."""
    lookups = {str(z.get("id", "")): z for z in zones}
    if groups is None:
        from .sdi import SDI_GROUPS  # lazy: keeps this module standalone
        groups = {
            SDI_GROUPS[0]: [zid for zid, z in lookups.items()
                            if _number(z, "imd_decile", 5.0) <= DEPRIVED_IMD_MAX],
            SDI_GROUPS[1]: [zid for zid, z in lookups.items()
                            if _number(z, "car_ownership", 1.0) < CAR_FREE_OWNERSHIP],
        }
    by_group: dict[str, dict] = {}
    for name, zone_ids in groups.items():
        members = [lookups[str(zid)] for zid in zone_ids if str(zid) in lookups]
        weights = [max(_number(z, "population", 0.0), 0.0) for z in members]
        values = [_zone_value(access, z) for z in members]
        by_group[name] = {
            "zones": [str(z.get("id", "")) for z in members],
            "population": sum(weights),
            "accessibility_delta": round(_weighted(values, weights), 4),
        }
    overall = _weighted([_zone_value(access, z) for z in lookups.values()],
                        [max(_number(z, "population", 0.0), 0.0)
                         for z in lookups.values()])
    deltas = [g["accessibility_delta"] for g in by_group.values()]
    spread = max(deltas) - min(deltas) if deltas else 0.0
    return {
        "groups": by_group,
        "overall_accessibility_delta": round(overall, 4),
        "most_improved_group": (max(by_group, key=lambda g: by_group[g]["accessibility_delta"])
                                if spread > 0 else None),
        "least_improved_group": (min(by_group, key=lambda g: by_group[g]["accessibility_delta"])
                                 if spread > 0 else None),
    }
