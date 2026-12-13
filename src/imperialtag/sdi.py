"""TAG Unit A4.2 social and distributional impact workflow.

The seven-step matrix is only the last step of A4.2.  This module implements
the workflow around it:

1. **Screening / proportionality** (:func:`screen_sdi`) - the scheme changes
   that trigger an SDI assessment and whether a full or simplified assessment
   is proportionate.
2. **Scoping** (:func:`scope_sdi`) - the groups and impact areas carried
   forward.
3. **Impact assessment** (:func:`assess_impact`, :func:`assess_matrix`) -
   magnitude x likelihood x group sensitivity on the DfT seven-point scale.
4. **Distributional analysis** (:func:`distributional_analysis`) - which
   groups are disproportionately affected relative to the average, and which
   impacts are significant.
5. **Mitigation** (:func:`mitigation_actions`) and a summary rating.

The scores are evidence-based but sketch-level: base impact magnitudes come
from the appraisal's monetised changes, and group sensitivities are planning
assumptions, not estimated from observed travel surveys.
"""

from __future__ import annotations

import math

SDI_SCALE: dict[int, str] = {
    -3: "Large adverse", -2: "Moderate adverse", -1: "Slight adverse",
    0: "Neutral", 1: "Slight beneficial", 2: "Moderate beneficial",
    3: "Large beneficial",
}
SDI_GROUPS: list[str] = [
    "Low income", "Car-free households", "Disabled people", "Young people",
    "Older people", "Minoritised ethnic groups", "Women",
]
SDI_IMPACTS: list[str] = [
    "User benefits", "Affordability", "Accessibility", "Severance",
    "Accidents", "Physical activity", "Noise",
]

# Group sensitivity by impact (rows align with SDI_GROUPS/IMPACTS).  These are
# planning assumptions from TAG A4.2 guidance, not estimated parameters.
GROUP_SENSITIVITY: dict[str, list[float]] = {
    "Low income": [1.2, 1.5, 1.2, 1.3, 1.0, 1.0, 1.1],
    "Car-free households": [1.1, 1.3, 1.4, 1.3, 1.0, 1.2, 1.0],
    "Disabled people": [1.0, 1.2, 1.5, 1.2, 1.1, 0.8, 1.1],
    "Young people": [0.9, 1.3, 1.0, 1.0, 1.2, 1.1, 0.9],
    "Older people": [1.0, 1.1, 1.2, 1.1, 1.4, 0.9, 1.2],
    "Minoritised ethnic groups": [1.1, 1.2, 1.1, 1.1, 1.0, 1.0, 1.1],
    "Women": [1.0, 1.1, 1.2, 1.1, 1.1, 1.0, 1.1],
}

# Likelihood that the impact materialises at the assessed magnitude, by the
# quality of the underlying evidence (monetised = 1, sketch proxy < 1).
IMPACT_LIKELIHOOD: dict[str, float] = {
    "User benefits": 1.0, "Affordability": 1.0, "Accessibility": 1.0,
    "Severance": 0.8, "Accidents": 0.8, "Physical activity": 0.8, "Noise": 0.8,
}

# Triggers that make an SDI assessment necessary (TAG A4.2 screening).
SCREENING_THRESHOLD_PCT = 1.0
# Proportionality thresholds for a full assessment.
FULL_ASSESSMENT_PCT = 5.0

MITIGATION = {
    "User benefits": "Target service improvements at low-income and car-free groups.",
    "Affordability": "Fare concessions, caps or discounted products for protected groups.",
    "Accessibility": "Walking/cycling access, step-free interchange and stop upgrades.",
    "Severance": "Crossing upgrades and community severance mitigation.",
    "Accidents": "Speed management and protection for vulnerable road users.",
    "Physical activity": "Active-travel promotion and secure cycle parking.",
    "Noise": "Noise barriers, low-noise surfacing and night-time restrictions.",
}


def clip7(value: float) -> int:
    """Clip a score to the DfT seven-point scale (-3..+3)."""
    if not math.isfinite(value):
        return 3 if value > 0 else (-3 if value < 0 else 0)
    return int(max(-3, min(3, round(value))))


def screen_sdi(*, fare_change_pct: float = 0.0, access_change_pct: float = 0.0,
               car_vkm_change_pct: float = 0.0, trips_change_pct: float = 0.0,
               equity_flags=(), healthy_streets: dict | None = None,
               cycle: dict | None = None) -> dict:
    """Screening and proportionality step: is a full SDI assessment needed?"""
    equity_flags = list(equity_flags or ())
    triggers = []
    if abs(fare_change_pct) >= SCREENING_THRESHOLD_PCT:
        triggers.append("Fare change (affordability)")
    if abs(access_change_pct) >= SCREENING_THRESHOLD_PCT:
        triggers.append("Accessibility change")
    if abs(car_vkm_change_pct) >= SCREENING_THRESHOLD_PCT:
        triggers.append("Traffic change (accidents, noise, air quality)")
    if abs(trips_change_pct) >= SCREENING_THRESHOLD_PCT:
        triggers.append("Travel demand change (physical activity)")
    if equity_flags:
        triggers.append("Severance or equity flags")
    if healthy_streets is not None:
        triggers.append("Junction safety / crossing change")
    if cycle is not None and (cycle.get("enabled") or cycle.get("km")):
        triggers.append("Active travel (cycle) change")
    major = sum(1 for flag in equity_flags if flag.get("severity") == "major")
    substantial = (major > 0
                   or abs(fare_change_pct) >= FULL_ASSESSMENT_PCT
                   or abs(access_change_pct) >= FULL_ASSESSMENT_PCT
                   or abs(car_vkm_change_pct) >= FULL_ASSESSMENT_PCT
                   or len(triggers) >= 3)
    return {
        "required": bool(triggers),
        "proportionality": "full" if substantial else "simplified",
        "triggers": triggers,
        "major_equity_flags": major,
        "note": ("No SDI-relevant change: assessment may be recorded as not required."
                 if not triggers else
                 "Significant effects likely: assess every scoped group and impact."
                 if substantial else
                 "Simplified assessment: screen the scoped groups on the main impacts."),
    }


def scope_sdi(screening: dict) -> dict:
    """Scoping step: groups and impacts carried into the assessment."""
    required = bool(screening.get("required"))
    return {
        "groups": list(SDI_GROUPS) if required else [],
        "impacts": list(SDI_IMPACTS) if required else [],
        "proportionality": screening.get("proportionality", "simplified"),
        "carried_forward": required,
    }


def assess_impact(impact: str, base_score: float, sensitivity: float,
                  likelihood: float | None = None) -> dict:
    """Assess one impact for one group on the seven-point scale.

    The adjusted impact is ``base_score * sensitivity``; the reported score
    also carries the evidence likelihood.  A cell is *significant* when it is
    at least moderate (|score| >= 2) and the evidence likelihood is >= 0.7.
    """
    likelihood = (IMPACT_LIKELIHOOD.get(impact, 0.8)
                  if likelihood is None else float(likelihood))
    adjusted = float(base_score) * float(sensitivity)
    score = clip7(adjusted * likelihood)
    return {
        "impact": impact, "base_score": float(base_score),
        "sensitivity": float(sensitivity), "likelihood": likelihood,
        "adjusted": round(adjusted, 4), "score": score,
        "significance": SDI_SCALE[score],
        "significant": bool(abs(score) >= 2 and likelihood >= 0.7),
    }


def assess_matrix(base_scores: dict, groups: list[str] | None = None,
                  impacts: list[str] | None = None,
                  sensitivities: dict | None = None) -> dict:
    """Assess every group x impact cell; returns the matrix and the evidence."""
    groups = list(groups or SDI_GROUPS)
    impacts = list(impacts or SDI_IMPACTS)
    sensitivities = sensitivities or GROUP_SENSITIVITY
    matrix: list[list[int]] = []
    by_impact: dict[str, dict] = {impact: {"base_score": float(base_scores.get(impact, 0.0)),
                                          "groups": {}} for impact in impacts}
    for group in groups:
        # A caller-supplied group with no sensitivity profile is assessed
        # neutrally instead of raising KeyError.
        profile = sensitivities.get(group) or [1.0] * len(impacts)
        row = []
        for index, impact in enumerate(impacts):
            cell = assess_impact(impact, base_scores.get(impact, 0.0),
                                 profile[index])
            row.append(cell["score"])
            by_impact[impact]["groups"][group] = cell
        matrix.append(row)
    return {"matrix": matrix, "by_impact": by_impact,
            "groups": groups, "impacts": impacts}


def distributional_analysis(matrix: list[list[int]], groups: list[str] | None = None,
                            impacts: list[str] | None = None) -> dict:
    """Which groups are disproportionately affected, impact by impact.

    A group is disproportionate when its score is adverse and at least one
    point worse than the cross-group mean for that impact.  A group is
    significantly affected when its score is at least moderate (|score| >= 2).
    """
    groups = list(groups or SDI_GROUPS)
    impacts = list(impacts or SDI_IMPACTS)
    if not matrix or len(matrix) != len(groups) or any(
            len(row) != len(impacts) for row in matrix):
        raise ValueError("matrix must be groups x impacts")

    by_impact = {}
    for index, impact in enumerate(impacts):
        column = [row[index] for row in matrix]
        mean = sum(column) / len(column)
        adverse = [groups[i] for i, value in enumerate(column) if value < 0]
        disproportionate = [groups[i] for i, value in enumerate(column)
                            if value < 0 and value <= mean - 1.0]
        significant = [groups[i] for i, value in enumerate(column) if abs(value) >= 2]
        worst_index = min(range(len(column)), key=lambda i: column[i])
        by_impact[impact] = {
            "mean_score": round(mean, 3),
            "adverse_groups": adverse,
            "disproportionate_groups": disproportionate,
            "significant_groups": significant,
            "worst_group": groups[worst_index],
            "worst_score": column[worst_index],
            "range": max(column) - min(column),
        }
    flagged = [impact for impact, row in by_impact.items()
               if row["disproportionate_groups"]]
    worst_groups: dict[str, int] = {}
    for row in by_impact.values():
        for group in row["disproportionate_groups"]:
            worst_groups[group] = worst_groups.get(group, 0) + 1
    return {
        "by_impact": by_impact,
        "impacts_with_disproportionate_effect": flagged,
        "groups_most_affected": sorted(worst_groups, key=worst_groups.get, reverse=True),
        "any_adverse": any(row["adverse_groups"] for row in by_impact.values()),
    }


def mitigation_actions(distributional: dict) -> list[dict]:
    """Mitigation for each impact with a disproportionate adverse effect."""
    actions = []
    for impact in distributional.get("impacts_with_disproportionate_effect", []):
        row = distributional["by_impact"][impact]
        actions.append({
            "impact": impact,
            "groups": row["disproportionate_groups"],
            "action": MITIGATION.get(impact, "Design mitigation for the affected groups."),
        })
    return actions


def sdi_a42(base_scores: dict, *, fare_change_pct: float = 0.0,
            access_change_pct: float = 0.0, car_vkm_change_pct: float = 0.0,
            trips_change_pct: float = 0.0, equity_flags=(),
            healthy_streets: dict | None = None, cycle: dict | None = None,
            groups: list[str] | None = None, impacts: list[str] | None = None,
            sensitivities: dict | None = None,
            casualty_risk: dict | None = None) -> dict:
    """Run the TAG A4.2 workflow and return the matrix plus every step's output.

    ``casualty_risk`` is an optional road-user-group casualty block (the
    ``safety.casualty_risk`` shape, or an observed-records summary).  It is
    carried through unchanged as the additive ``casualty_risk`` key and its
    basis is recorded in the summary; it does not move the matrix.
    """
    groups = list(groups or SDI_GROUPS)
    impacts = list(impacts or SDI_IMPACTS)
    screening = screen_sdi(fare_change_pct=fare_change_pct,
                           access_change_pct=access_change_pct,
                           car_vkm_change_pct=car_vkm_change_pct,
                           trips_change_pct=trips_change_pct,
                           equity_flags=equity_flags,
                           healthy_streets=healthy_streets, cycle=cycle)
    scoping = scope_sdi(screening)
    if scoping["carried_forward"]:
        assessment = assess_matrix(base_scores, groups, impacts, sensitivities)
        distributional = distributional_analysis(assessment["matrix"], groups, impacts)
        mitigation = mitigation_actions(distributional)
    else:
        # Screening found no SDI-relevant change: do not present a matrix as if
        # an assessment had been required.
        groups, impacts = [], []
        assessment = {"matrix": [], "by_impact": {}, "groups": [], "impacts": []}
        distributional = {"by_impact": {}, "impacts_with_disproportionate_effect": [],
                          "groups_most_affected": [], "any_adverse": False}
        mitigation = []

    significant_adverse = sum(
        1 for impact in assessment["by_impact"].values()
        for cell in impact["groups"].values()
        if cell["significant"] and cell["score"] < 0)
    significant_beneficial = sum(
        1 for impact in assessment["by_impact"].values()
        for cell in impact["groups"].values()
        if cell["significant"] and cell["score"] > 0)
    if significant_adverse > significant_beneficial:
        overall = "adverse"
    elif significant_beneficial > significant_adverse:
        overall = "beneficial"
    else:
        overall = "neutral"
    risk = casualty_risk if isinstance(casualty_risk, dict) else {
        "unit": "TAG A4.2 accidents", "basis": "unavailable", "groups": {},
        "overall": None, "ksi_gini": None,
        "notes": ["No casualty records or collision context were supplied."],
    }
    return {
        "unit": "DfT TAG Unit A4.2 - Social and Distributional Impacts",
        "groups": groups, "impacts": impacts,
        "scale": {str(k): v for k, v in SDI_SCALE.items()},
        "matrix": assessment["matrix"],
        "screening": screening,
        "scoping": scoping,
        "assessment": assessment,
        "distributional": distributional,
        "mitigation": mitigation,
        "casualty_risk": risk,
        "summary": {
            "overall_rating": overall,
            "significant_adverse_cells": significant_adverse,
            "significant_beneficial_cells": significant_beneficial,
            "impacts_flagged": distributional["impacts_with_disproportionate_effect"],
            "groups_most_affected": distributional["groups_most_affected"],
            "mitigation_actions": len(mitigation),
            "casualty_risk_basis": risk.get("basis"),
        },
    }
