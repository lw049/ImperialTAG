"""TAG Unit E1 monitoring and evaluation: logic model, indicators, questions,
evaluation design and the full evaluation plan.

Standard library only and fully deterministic.  The thresholds here are
evaluation design choices, not published TAG values; TAG conventions are cited
qualitatively only.
"""

from __future__ import annotations

import math

DEFAULT_OBJECTIVES: tuple[str, ...] = (
    "Improve access to opportunities",
    "Support sustainable growth",
    "Shift trips to public transport and active travel",
    "Improve equity for deprived and car-free households",
    "Deliver value for money",
)

_DEFAULT_INPUTS: tuple[str, ...] = (
    "Capital and operating funding",
    "Scheme design, delivery and operating capability",
    "Existing transport network and services",
)

_DEFAULT_OUTPUTS: tuple[str, ...] = (
    "New or upgraded services and rolling stock",
    "New or upgraded stops, interchanges and walking/cycling access",
    "Fares, information and marketing",
)


# ---------------------------------------------------------------------------
# Small value helpers
# ---------------------------------------------------------------------------
def _num(value: object) -> float | None:
    """Finite number rounded to 4 dp, else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return round(number, 4) if math.isfinite(number) else None


def _baseline(value: object) -> float | str | None:
    """Numeric baseline where possible, else a non-empty string or None."""
    number = _num(value)
    if number is not None:
        return number
    if isinstance(value, str) and value.strip():
        return value
    return None


def _indicator(indicator_id: str, indicator: str, unit: str, baseline: object,
               target: str, source: str, frequency: str) -> dict:
    """One monitoring indicator row."""
    return {"id": indicator_id, "indicator": indicator, "unit": unit,
            "baseline": _baseline(baseline), "target": target,
            "source": source, "frequency": frequency}


# ---------------------------------------------------------------------------
# Logic model
# ---------------------------------------------------------------------------
_IMPACT_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("deprived", "car-free", "car free", "equity", "household", "afford"),
     "Fairer distribution of access and cost"),
    (("shift", "mode", "car", "active"),
     "Lower car vehicle-km and emissions from mode shift"),
    (("access",),
     "More destinations reachable within the same travel time"),
    (("housing", "growth", "employment", "development"),
     "Additional homes and jobs in accessible locations"),
    (("value for money", "bcr", "benefit", "cost"),
     "Net present value and value for money delivered"),
)


def _impact_for(objective: str) -> str:
    """Impact statement matched to an objective's keywords."""
    text = objective.lower()
    for keywords, impact in _IMPACT_RULES:
        if any(keyword in text for keyword in keywords):
            return impact
    return "Measurable progress against the objective"


def logic_model(objectives: list[str], inputs: list[str] | None = None,
                outputs: list[str] | None = None) -> dict:
    """Four-Case-style chain from inputs and outputs to outcomes and impacts."""
    objectives = [str(objective) for objective in objectives]
    impacts: list[str] = []
    for objective in objectives:
        impact = _impact_for(objective)
        if impact not in impacts:
            impacts.append(impact)
    # Inputs and outputs are delivery assumptions; outcomes are the objectives
    # themselves and impacts are derived from them.
    return {"objectives": objectives,
            "inputs": list(inputs) if inputs is not None else list(_DEFAULT_INPUTS),
            "outputs": list(outputs) if outputs is not None else list(_DEFAULT_OUTPUTS),
            "outcomes": objectives,
            "impacts": impacts}


# ---------------------------------------------------------------------------
# Monitoring indicators
# ---------------------------------------------------------------------------
def monitoring_indicators(result: dict) -> list[dict]:
    """8-15 monitoring indicators derived from an appraisal result."""
    result = result if isinstance(result, dict) else {}
    kpis = result.get("kpis") or {}
    carbon = result.get("carbon") or {}
    sdi = result.get("sdi") or {}
    accounts = (result.get("public_accounts") or {}).get("total") or {}
    matrix = sdi.get("matrix") or []
    flags = sdi.get("equity_flags") or []
    adverse_groups = (sum(1 for row in matrix
                          if any(_num(score) is not None and score < 0 for score in row))
                      if matrix else None)
    cycle_share = kpis.get("cycle_share_scheme")
    if cycle_share is None:
        cycle_share = (result.get("cycle") or {}).get("share_scheme")
    return [
        _indicator("EV-01", "Benefit-Cost Ratio", "ratio", kpis.get("bcr"),
                   "Maintain >= 1.0 and no material fall below the appraised value",
                   "Economic appraisal (AMCB)", "At each evaluation milestone"),
        _indicator("EV-02", "Net present value", "GBP m PV", kpis.get("npv_m"),
                   ">= 0 at the appraisal price base",
                   "Economic appraisal (AMCB)", "At each evaluation milestone"),
        _indicator("EV-03", "Daily trips in the scheme case", "trips/day",
                   kpis.get("trips_scheme_daily"),
                   "At or above the scheme-case forecast",
                   "Demand model and passenger counts", "Annual"),
        _indicator("EV-04", "Daily car vehicle-km change", "car-km/day",
                   kpis.get("car_vkm_change_daily"),
                   "No increase on the appraised change",
                   "Traffic counts and the demand model", "Annual"),
        _indicator("EV-05", "Accessibility change", "%",
                   kpis.get("accessibility_change_pct"),
                   "Positive change sustained in scheme areas",
                   "Accessibility model and survey", "Baseline, +3 and +5 years"),
        _indicator("EV-06", "Probability BCR > 1", "probability",
                   kpis.get("monte_carlo_p_bcr_gt_1"),
                   ">= 0.5 on updated outturn",
                   "Monte Carlo risk analysis", "At each evaluation milestone"),
        _indicator("EV-07", "Value-for-money rating", "category", kpis.get("vfm_rating"),
                   "At least the appraised category",
                   "Economic appraisal (VfM framework)", "At each evaluation milestone"),
        _indicator("EV-08", "Public accounts net position", "GBP m PV", accounts.get("total"),
                   "Within the approved funding envelope",
                   "Public accounts and outturn", "Annual"),
        _indicator("EV-09", "Carbon emissions change", "tCO2e", carbon.get("net_tonnes"),
                   "No net increase; maintain the appraised saving",
                   "Carbon appraisal (TAG A3)", "Annual"),
        _indicator("EV-10", "Cycling mode share", "share", cycle_share,
                   "Above the base-case share",
                   "Mode-share survey and cycle counts", "Baseline and +5 years"),
        _indicator("EV-11", "SDI groups with adverse scores", "groups", adverse_groups,
                   "No group below 'slight adverse' without mitigation",
                   "SDI assessment (TAG A4.2)", "Baseline, +3 and +5 years"),
        _indicator("EV-12", "Severance and equity flags", "flags",
                   len(flags) if "equity_flags" in sdi else None,
                   "All major flags mitigated or resolved",
                   "SDI / severance audit", "Baseline, +3 and +5 years"),
    ]


# ---------------------------------------------------------------------------
# Evaluation questions
# ---------------------------------------------------------------------------
_QUESTION_RULES: tuple[tuple[tuple[str, ...], str, tuple[str, ...], str], ...] = (
    (("deprived", "car-free", "car free", "equity", "household", "afford"),
     "Are benefits distributed fairly across groups and areas?",
     ("EV-11", "EV-12"), "difference_in_differences"),
    (("shift", "mode", "car", "active", "public transport"),
     "Did trips shift from car to public transport and active travel?",
     ("EV-04", "EV-10"), "before_after"),
    (("access",),
     "Did accessibility improve for the people and places the scheme targets?",
     ("EV-05", "EV-03"), "difference_in_differences"),
    (("housing", "growth", "employment", "development"),
     "Is development around the scheme higher than in control areas?",
     ("EV-03", "EV-05"), "control_area"),
    (("value for money", "bcr", "benefit", "cost"),
     "Did the scheme deliver value for money against its appraisal?",
     ("EV-01", "EV-02", "EV-06", "EV-08"), "before_after"),
)

_CORE_QUESTIONS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("Were the appraised benefits and costs realised?",
     ("EV-01", "EV-02", "EV-06", "EV-08"), "before_after"),
    ("Were benefits distributed fairly across groups and areas?",
     ("EV-11", "EV-12"), "difference_in_differences"),
    ("Did carbon emissions fall as appraised?", ("EV-09", "EV-04"), "before_after"),
)


def evaluation_questions(objectives: list[str]) -> list[dict]:
    """Evaluation questions linked to indicator ids and an evaluation method."""
    questions: list[dict] = []
    seen: set[tuple[tuple[str, ...], str]] = set()

    def add(question: str, indicators: tuple[str, ...], method: str) -> None:
        key = (indicators, method)
        if key in seen:
            return
        seen.add(key)
        questions.append({"id": f"EQ-{len(questions) + 1:02d}", "question": question,
                          "indicators": list(indicators), "method": method})

    for objective in objectives or ():
        text = str(objective).lower()
        for keywords, question, indicators, method in _QUESTION_RULES:
            if any(keyword in text for keyword in keywords):
                add(question, indicators, method)
                break
    for question, indicators, method in _CORE_QUESTIONS:
        add(question, indicators, method)
    return questions


# ---------------------------------------------------------------------------
# Evaluation design
# ---------------------------------------------------------------------------
_DESIGN_SPECS: dict[str, dict] = {
    "before_after": {
        "name": "Before-after",
        "strengths": [
            "Cheap: reuses routine monitoring data already collected for the appraisal",
            "Directly shows whether outcomes moved after opening",
        ],
        "weaknesses": [
            "No counterfactual: background trends and other policies cannot be separated",
            "Effects may be overstated when the scheme targets growing areas",
        ],
        "data_needs": [
            "Baseline and post-opening values of the scheme-area indicators",
            "Consistent definitions and price base over the evaluation period",
        ],
    },
    "quasi_experimental": {
        "name": "Quasi-experimental (difference-in-differences with control areas)",
        "strengths": [
            "A matched control area removes common trends",
            "Feasible for a single scheme without random assignment",
            "Reuses routine data plus a small survey",
        ],
        "weaknesses": [
            "Control areas may differ in unobserved ways",
            "Spillovers and re-routing dilute the comparison",
        ],
        "data_needs": [
            "The same indicators in scheme and control areas, before and after",
            "Land-use and demographic controls to match the areas",
        ],
    },
    "randomised": {
        "name": "Randomised (phased roll-out)",
        "strengths": [
            "Strongest causal attribution when delivery can be phased",
            "Balances observed and unobserved confounders across units",
        ],
        "weaknesses": [
            "Hard to justify randomising a publicly announced, funded scheme",
            "Needs many comparable delivery units and a long evaluation window",
        ],
        "data_needs": [
            "A randomised order of delivery units agreed before opening",
            "Unit-level outcome data for every phase",
            "An evaluation protocol and data-sharing agreement",
        ],
    },
}

# Evaluation scale bands in GBP m (magnitude of capex or NPV), with the
# recommended design for each.  These are design heuristics, not TAG values.
_SCALE_BANDS: tuple[tuple[float, str, str], ...] = (
    (50.0, "Small", "before_after"),
    (250.0, "Medium", "quasi_experimental"),
    (math.inf, "Large", "randomised"),
)


def _scale_band(magnitude: float) -> tuple[str, str]:
    """Band label and recommended design for a scheme scale in GBP m."""
    for limit, label, design in _SCALE_BANDS:
        if magnitude < limit:
            return label, design
    return "Large", "randomised"


def evaluation_design(result: dict, design: str = "quasi_experimental") -> dict:
    """Accepted designs with strengths, weaknesses, data needs and a scale-based recommendation."""
    if design not in _DESIGN_SPECS:
        raise ValueError(f"design must be one of {sorted(_DESIGN_SPECS)}")
    result = result if isinstance(result, dict) else {}
    kpis = result.get("kpis") or {}
    capex = _num((result.get("costs_m") or {}).get("capex_total_m"))
    if capex is None:  # the assembled result keeps costs in the KPI block
        capex = _num(kpis.get("costs_m"))
    npv = _num(kpis.get("npv_m"))
    magnitude = max(abs(capex or 0.0), abs(npv or 0.0))
    band, recommended = _scale_band(magnitude)
    if band == "Small":
        why = ("the scheme is small relative to the cost of a controlled evaluation, "
               "so a before-after design on routine data is proportionate")
    elif band == "Medium":
        why = ("the scheme is large enough to justify a controlled evaluation but is a "
               "single intervention, so difference-in-differences with matched control "
               "areas is the credible middle path")
    else:
        why = ("at this scale the evaluation budget is material and delivery is likely "
               "to be phased across corridors or stations, so a randomised phased "
               "roll-out gives the strongest causal evidence")
    return {
        "requested": design,
        "requested_name": _DESIGN_SPECS[design]["name"],
        "recommended": recommended,
        "rationale": f"Recommended {_DESIGN_SPECS[recommended]['name']}: {why}.",
        "scale": {"capex_m": capex, "npv_m": npv,
                  "magnitude_m": round(magnitude, 4), "band": band},
        "designs": {key: {"name": spec["name"], "strengths": list(spec["strengths"]),
                          "weaknesses": list(spec["weaknesses"]),
                          "data_needs": list(spec["data_needs"])}
                    for key, spec in _DESIGN_SPECS.items()},
    }


# ---------------------------------------------------------------------------
# Full evaluation plan
# ---------------------------------------------------------------------------
def _objectives_from(result: dict) -> list[str]:
    """Objectives from the strategic case, or the generic default set."""
    strategic = (result.get("cases") or {}).get("strategic") or {}
    objectives = [str(objective) for objective in strategic.get("objectives") or []
                  if str(objective).strip()]
    return objectives or list(DEFAULT_OBJECTIVES)


def evaluation_plan(result: dict, objectives: list[str] | None = None) -> dict:
    """Full TAG E1-style monitoring and evaluation plan for an appraisal result."""
    result = result if isinstance(result, dict) else {}
    objectives = ([str(objective) for objective in objectives] if objectives
                  else _objectives_from(result))
    bcr = _num((result.get("kpis") or {}).get("bcr"))
    milestones = [
        {"milestone": "Opening", "year_offset": 0,
         "focus": "Baseline locked, outputs delivered, early operational evidence",
         "reporting": "Baseline and implementation report"},
        {"milestone": "+1 year", "year_offset": 1,
         "focus": "Short-run outturn: patronage, fares, car-km and accessibility",
         "reporting": "One-year monitoring report"},
        {"milestone": "+3 years", "year_offset": 3,
         "focus": "Outcome and impact evaluation against the counterfactual",
         "reporting": "Interim evaluation report"},
        {"milestone": "+5 years", "year_offset": 5,
         "focus": "Full impact evaluation, value-for-money reconciliation and lessons learned",
         "reporting": "Final evaluation report and E1 summary"},
    ]
    success_criteria = [
        {"criterion": "Economic case realised", "indicators": ["EV-01", "EV-02", "EV-06"],
         "threshold": (f"BCR >= 1.0 and NPV >= 0 (appraised BCR {bcr:.2f})" if bcr is not None
                       else "BCR >= 1.0 and NPV >= 0")},
        {"criterion": "Accessibility improved", "indicators": ["EV-05"],
         "threshold": "Positive change in scheme areas with no adverse shift in control areas"},
        {"criterion": "Car-km and carbon reduced", "indicators": ["EV-04", "EV-09"],
         "threshold": "No increase in car vehicle-km or net emissions"},
        {"criterion": "Fair distribution", "indicators": ["EV-11", "EV-12"],
         "threshold": "No group below 'slight adverse' without mitigation"},
        {"criterion": "Funding envelope respected", "indicators": ["EV-08"],
         "threshold": "Public accounts position within the approved envelope"},
    ]
    data_collection = [
        {"dataset": "Patronage and service counts", "source": "Operator and stop count data",
         "owner": "Sponsor", "frequency": "Quarterly"},
        {"dataset": "Fares and revenue", "source": "Ticketing and operator returns",
         "owner": "Operator", "frequency": "Quarterly"},
        {"dataset": "Traffic and car-km", "source": "Automatic traffic counts",
         "owner": "Local authority", "frequency": "Annual"},
        {"dataset": "Travel and accessibility survey",
         "source": "Household or onboard survey in scheme and control areas",
         "owner": "Evaluation team", "frequency": "Baseline, +1, +3, +5 years"},
        {"dataset": "Carbon and emissions", "source": "Traffic data with TAG A3 factors",
         "owner": "Evaluation team", "frequency": "Annual"},
        {"dataset": "Distributional impacts",
         "source": "SDI screening with group-level survey",
         "owner": "Evaluation team", "frequency": "Baseline, +3, +5 years"},
    ]
    reporting = [
        {"report": "Baseline report", "when": "Opening", "audience": "Sponsor and DfT"},
        {"report": "Annual monitoring report", "when": "Every year after opening",
         "audience": "Sponsor"},
        {"report": "One-year evaluation report", "when": "+1 year",
         "audience": "Sponsor and DfT"},
        {"report": "Interim evaluation report", "when": "+3 years", "audience": "DfT assurance"},
        {"report": "Final evaluation report", "when": "+5 years", "audience": "DfT and public"},
    ]
    return {
        "objectives": objectives,
        "logic_model": logic_model(objectives),
        "indicators": monitoring_indicators(result),
        "questions": evaluation_questions(objectives),
        "design": evaluation_design(result),
        "milestones": milestones,
        "success_criteria": success_criteria,
        "data_collection": data_collection,
        "reporting": reporting,
    }
