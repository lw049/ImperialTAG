"""TAG Unit M4 uncertainty analysis: proportionality and bespoke scenarios.

TAG Unit M4 was revised in December 2025 / May 2026. Common Analytical
Scenarios are no longer mandatory: promoters define bespoke scenarios for
their scheme, use the CAS only as a fallback, and let proportionality decide
how much analysis is proportionate. This module is the framework-neutral part
of that workflow; it does not duplicate :func:`imperialtag.cba.uncertainty_log`,
which classifies individual risks into Model Parameter Error, National Demand
Growth and Local Dependent-Development Risk.

Proportionality heuristic (explicitly not a TAG-mandated threshold):

====================  ==================  =========================
Capex (GBP million)   Size band           Base level
====================  ==================  =========================
< 25                  small               0
25 to 250             medium              1
>= 250                large               2
====================  ==================  =========================

Strategic risk shifts the level by -1 (low), 0 (medium) or +1 (high); the
result is clamped to 0..2 and mapped onto :data:`PROPORTIONALITY_SCALES`.
"""

from __future__ import annotations

import copy
import statistics

PROPORTIONALITY_SCALES: dict[str, str] = {
    "minimal": "Small, low-risk scheme: a bounded demand range and a short uncertainty review are proportionate.",
    "standard": "Medium scheme or medium strategic risk: bespoke demand and cost scenarios plus targeted sensitivity tests.",
    "comprehensive": "Large or strategically risky scheme: the full bespoke scenario set, sensitivities and Monte Carlo where evidence allows.",
}

SCENARIO_TEMPLATES: dict[str, dict] = {
    "demand_low": {
        "name": "Low demand growth",
        "narrative": "Slower population, employment and income growth leaves demand flat over the appraisal period.",
        "overrides": {"appraisal": {"demand_growth_pct_per_year": 0.0}},
    },
    "demand_central": {
        "name": "Central demand growth",
        "narrative": "Long-run central growth, used as the reference bespoke case.",
        "overrides": {"appraisal": {"demand_growth_pct_per_year": 1.2}},
    },
    "demand_high": {
        "name": "High demand growth",
        "narrative": "Rapid population and employment growth doubles the central growth rate.",
        "overrides": {"appraisal": {"demand_growth_pct_per_year": 2.4}},
    },
    "cost_optimistic": {
        "name": "Optimistic cost",
        "narrative": "Efficient delivery with a low optimism-bias uplift of 20%.",
        "overrides": {"appraisal": {"optimism_bias_pct": 20.0}},
    },
    "cost_pessimistic": {
        "name": "Pessimistic cost",
        "narrative": "Scope creep and price pressure push the optimism-bias uplift to 60%.",
        "overrides": {"appraisal": {"optimism_bias_pct": 60.0}},
    },
    "delivery_delay": {
        "name": "Delayed delivery",
        "narrative": "Benefits ramp in more slowly than planned because delivery slips.",
        "overrides": {"appraisal": {"ramp_up": [0.3, 0.6, 0.85, 1.0]}},
    },
    "policy_change": {
        "name": "Policy change",
        "narrative": "A change in fares or national policy trims values of time by 10% (applied by the caller).",
        "overrides": {"_vot_factor": 0.9},
    },
    "land_use_upside": {
        "name": "Land-use upside",
        "narrative": "Development comes forward around the scheme, adding population and employment growth.",
        "overrides": {"appraisal": {"land_use_growth": {
            "population_pct": 15.0, "employment_pct": 18.0}}},
    },
}

_RISK_OFFSET = {"low": -1, "medium": 0, "high": 1}
_SIZE_BANDS = ("small", "medium", "large")
_SCALE_SCENARIOS = {
    "minimal": ["demand_low", "demand_high"],
    "standard": ["demand_low", "demand_high", "cost_pessimistic"],
    "comprehensive": list(SCENARIO_TEMPLATES),
}


def proportionality_assessment(capex_m: float, strategic_risk: str = "medium") -> dict:
    """Recommend an uncertainty scale from scheme size and strategic risk."""
    capex = float(capex_m)
    if capex < 0:
        raise ValueError("capex_m must be non-negative")
    risk = str(strategic_risk).strip().lower()
    if risk not in _RISK_OFFSET:
        raise ValueError(f"strategic_risk must be one of {tuple(_RISK_OFFSET)}")
    capex_level = 0 if capex < 25 else 1 if capex < 250 else 2
    level = max(0, min(2, capex_level + _RISK_OFFSET[risk]))
    scale = tuple(PROPORTIONALITY_SCALES)[level]
    return {
        "scale": scale,
        "rationale": (
            f"Capex of {capex:g}m (GBP) is a {_SIZE_BANDS[capex_level]} scheme and "
            f"strategic risk is {risk}, which points to a {scale} uncertainty analysis."
        ),
        "scenarios_recommended": list(_SCALE_SCENARIOS[scale]),
        "sensitivity_recommended": scale != "minimal",
        "notes": (
            "Heuristic only: TAG M4 leaves proportionality to the promoter, and the "
            "Common Analytical Scenarios are a fallback rather than a requirement."
        ),
    }


def _merge(target: dict, overrides: dict) -> dict:
    """Recursively merge overrides into target, replacing lists wholesale."""
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _merge(target[key], value)
        else:
            target[key] = copy.deepcopy(value)
    return target


def bespoke_scenarios(base: dict, names: list[str] | None = None) -> list[dict]:
    """Build deep-copied bespoke scenarios from the template library."""
    selected = list(SCENARIO_TEMPLATES) if names is None else list(names)
    out: list[dict] = []
    for key in selected:
        template = SCENARIO_TEMPLATES.get(key)
        if template is None:
            raise ValueError(f"unknown scenario template: {key}")
        out.append({
            "id": key,
            "name": template["name"],
            "narrative": template["narrative"],
            "assumptions": _merge(copy.deepcopy(base), template["overrides"]),
        })
    return out


def _stats(values: list[float]) -> dict:
    """Min, median, max and mean, or Nones when there is nothing to summarise."""
    if not values:
        return {"min": None, "median": None, "max": None, "mean": None}
    return {
        "min": round(min(values), 4),
        "median": round(statistics.median(values), 4),
        "max": round(max(values), 4),
        "mean": round(sum(values) / len(values), 4),
    }


def scenario_set_summary(results: list[dict]) -> dict:
    """Aggregate scenario BCRs and NPVs and flag whether every BCR clears 1.0."""
    bcrs = [(row.get("id"), float(row["bcr"])) for row in results if row.get("bcr") is not None]
    npvs = [float(row["npv_m"]) for row in results if row.get("npv_m") is not None]
    if not bcrs:
        return {
            "count": len(results),
            "bcr": _stats([]),
            "npv_m": _stats(npvs),
            "worst": None,
            "best": None,
            "below_one": [],
            "robust": False,
        }
    return {
        "count": len(results),
        "bcr": _stats([bcr for _, bcr in bcrs]),
        "npv_m": _stats(npvs),
        "worst": min(bcrs, key=lambda item: item[1])[0],
        "best": max(bcrs, key=lambda item: item[1])[0],
        "below_one": [scenario_id for scenario_id, bcr in bcrs if bcr < 1.0],
        "robust": all(bcr >= 1.0 for _, bcr in bcrs),
    }


def scenario_set(scenario: dict, names: list[str] | None = None,
                 use_osm: bool = False) -> dict:
    """Run bespoke scenarios through the appraisal and summarise their BCRs."""
    from .config import apply_overrides
    from .model import run_model

    cases = bespoke_scenarios(scenario["assumptions"], names)
    results = []
    for case in cases:
        assumptions = case["assumptions"]
        vot_factor = assumptions.pop("_vot_factor", None)
        adjusted = apply_overrides(dict(scenario, assumptions=assumptions),
                                   {"vot_factor": vot_factor} if vot_factor else None)
        run = run_model(adjusted, use_osm=use_osm)
        results.append({"id": case["id"], "name": case["name"],
                        "bcr": run["appraisal"]["npv"]["bcr"],
                        "npv_m": run["appraisal"]["npv"]["net_m"]})
    return {"cases": [{"id": case["id"], "name": case["name"]} for case in cases],
            "results": results, "summary": scenario_set_summary(results)}
