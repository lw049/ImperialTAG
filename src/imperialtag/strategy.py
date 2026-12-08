"""Methodology and data strategy advisor (DfT TAG Unit M1.2).

Chooses between the three Manheim-consistent travel-demand paradigms:

* **Trip-Based** - independent trips, aggregate matrices, no tour or
  household interaction;
* **Tour-Based** - chained trips as tours anchored at home/work, still
  aggregated over people;
* **ABM** - (Activity-Based Model) synthetic population, activity schedules,
  intra-household allocation and time-of-day choice at the person level.

Five diagnostic dimensions drive the recommendation:

* spatial scope - how much spatial disaggregation the study area needs;
* tour chaining - how strongly trips are chained into tours;
* intra-household constraints - car allocation, escorting, joint activities;
* time-of-day sensitivity - schedule delay and peak-spreading behaviour;
* price and income effects - heterogeneous responses to fares and income.

The scores come from a scenario ``methodology`` block when provided (expert
judgement, 0..1); otherwise they are inferred from the network and zone
structure so every scenario still gets an explainable recommendation.
"""

from __future__ import annotations

from .assignment import departure_time_choice
from .cba import ethical_appraisal_lenses, uncertainty_log

PARADIGMS = ("Trip-Based", "Tour-Based", "ABM")

DIMENSIONS = (
    ("spatial_scope", 0.15, "Spatial scope"),
    ("tour_chaining", 0.25, "Tour chaining"),
    ("intra_household", 0.20, "Intra-household constraints"),
    ("time_of_day", 0.20, "Time-of-day sensitivity"),
    ("price_income", 0.20, "Price and income effects"),
)

PROS = {
    "Trip-Based": [
        "Transparent, auditable and fast: each trip is independent.",
        "Standard TAG M2/M3 evidence and well-understood calibration.",
        "Low data burden: an RP OD survey supports the whole model.",
    ],
    "Tour-Based": [
        "Represents chained trips (home-work-escort-shop) as one decision.",
        "Captures peak spreading and order-dependent mode choice better than a trip model.",
        "Moderate data burden: RP diary plus SP for tour-mode preferences.",
    ],
    "ABM": [
        "Synthetic population with intra-household and time-of-day constraints.",
        "Best for distributional appraisal: results are person-level, not zonal averages.",
        "Supports activity rescheduling under disruption and real-time information.",
    ],
}

CONS = {
    "Trip-Based": [
        "Ignores tour chaining, so it misstates cross-trip effects and peak spreading.",
        "Cannot represent intra-household vehicle allocation.",
        "Aggregate matrices hide the distributional impacts of a policy.",
    ],
    "Tour-Based": [
        "Still aggregates over people: no person-level equity analysis.",
        "Household constraints are reduced to tour-level averages.",
        "Needs more detailed RP/SP evidence than a trip model.",
    ],
    "ABM": [
        "Highest data burden: synthetic population, schedules and calibration are demanding.",
        "Longer run times and a harder audit trail than trip-based TAG methods.",
        "Requires strong MND/smartcard evidence to validate the synthetic population.",
    ],
}

DECISION_ABM = 0.65
DECISION_TOUR = 0.40


def _clamp01(value) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def _struct_scores(scenario: dict) -> dict[str, float]:
    """Structural heuristics used when the scenario has no methodology block."""
    zones = scenario.get("zones", []) or []
    services = scenario.get("services", []) or []
    values = (scenario.get("assumptions", {}) or {}).get("values", {}) or {}
    n_zones = len(zones)
    stops: dict[str, int] = {}
    headways, car, imd = [], [], []
    for svc in services:
        for stop in svc.get("stops", []) or []:
            stops[stop] = stops.get(stop, 0) + 1
        try:
            headways.append(float(svc.get("headway_min", 10.0)))
        except (TypeError, ValueError):
            pass
    for zone in zones:
        car.append(_clamp01(zone.get("car_ownership", 0.0)))
        try:
            imd.append(int(zone.get("imd_decile", 5)))
        except (TypeError, ValueError):
            imd.append(5)
    shared = (sum(1 for count in stops.values() if count >= 2) / len(stops)) if stops else 0.0
    business = _clamp01((values.get("purpose_shares") or {}).get("business", 0.12) / 0.30)
    car_spread = (max(car) - min(car)) if car else 0.0
    imd_spread = ((max(imd) - min(imd)) / 9.0) if imd else 0.0
    headway_spread = ((max(headways) - min(headways)) / max(headways)) if headways else 0.0
    return {
        "spatial_scope": _clamp01(n_zones / 50.0),
        "tour_chaining": _clamp01(0.25 + 0.75 * shared),
        "intra_household": _clamp01(2.0 * car_spread),
        "time_of_day": _clamp01(0.25 + 0.5 * business + 0.5 * headway_spread),
        "price_income": _clamp01(0.25 + 0.5 * imd_spread + car_spread),
    }


def methodology_scores(scenario: dict) -> dict[str, dict]:
    """Score the policy on the five dimensions, with the driver of each score."""
    hints = scenario.get("methodology") or {}
    inferred = _struct_scores(scenario)
    out: dict[str, dict] = {}
    for key, weight, label in DIMENSIONS:
        if key in hints:
            score = _clamp01(hints[key])
            rationale = "expert score from the scenario methodology block"
        else:
            score = inferred[key]
            rationale = "inferred from the scenario network and zone structure"
        out[key] = {"label": label, "score": round(score, 4), "weight": weight,
                    "rationale": rationale}
    return out


def recommend_methodology(scenario: dict) -> dict:
    """Recommend Trip-Based, Tour-Based or ABM and generate the M1.2 data plan.

    Decision rules (weighted score w, weights 15/25/20/20/20):

    * ABM if ``w >= 0.65`` or (tour chaining >= 0.6 and intra-household >= 0.5)
      or time-of-day sensitivity >= 0.75;
    * Tour-Based if ``w >= 0.40`` or tour chaining >= 0.45;
    * Trip-Based otherwise.
    """
    scores = methodology_scores(scenario)
    weighted = sum(v["score"] * v["weight"] for v in scores.values())
    tour = scores["tour_chaining"]["score"]
    intra = scores["intra_household"]["score"]
    tod = scores["time_of_day"]["score"]
    if weighted >= DECISION_ABM or (tour >= 0.6 and intra >= 0.5) or tod >= 0.75:
        paradigm = "ABM"
        rule = ("weighted score >= 0.65" if weighted >= DECISION_ABM
                else "tour chaining >= 0.6 with intra-household >= 0.5" if tour >= 0.6
                else "time-of-day sensitivity >= 0.75")
    elif weighted >= DECISION_TOUR or tour >= 0.45:
        paradigm = "Tour-Based"
        rule = ("weighted score >= 0.40" if weighted >= DECISION_TOUR
                else "tour chaining >= 0.45")
    else:
        paradigm = "Trip-Based"
        rule = "weighted score < 0.40 and tour chaining < 0.45"
    return {
        "paradigm": paradigm,
        "weighted_score": round(weighted, 4),
        "decision_rule": rule,
        "scores": scores,
        "pros": PROS[paradigm],
        "cons": CONS[paradigm],
        "data_collection_plan": data_collection_plan(scenario, paradigm, scores),
    }


def data_collection_plan(scenario: dict, paradigm: str = "Tour-Based",
                         scores: dict | None = None) -> dict:
    """DfT TAG Unit M1.2 data collection plan for the recommended paradigm."""
    scores = scores or methodology_scores(scenario)
    detail = scores["spatial_scope"]["score"]
    households = int(round(400 + 800 * detail))
    sp_interviews = int(round(300 + 500 * detail))
    abm = paradigm == "ABM"
    methods = [
        {"method": "Revealed preference (RP)", "tag_section": "M1.2 RP",
         "purpose": "Observed OD, mode and tour patterns; base matrices and ASCs",
         "sample": f"{households:,} households, 7-day travel diary"
                   + (" with GPS/phone confirmation" if abm else ""),
         "feeds": "Base demand, mode constants, tour rates", "status": "Required"},
        {"method": "Stated preference (SP)", "tag_section": "M1.2 SP",
         "purpose": "Trade-offs for time, cost, reliability and real-time information",
         "sample": f"{sp_interviews:,} interviews, 8-12 choice tasks each",
         "feeds": "Values of time, schedule-delay penalties, information elasticity",
         "status": "Required"},
        {"method": "Mobile network data (MND)", "tag_section": "M1.2 MND",
         "purpose": "Ofcom/DfT mobile-network OD, seasonal and peak profile validation",
         "sample": "12 months of device-level aggregates, privacy-preserving",
         "feeds": "Matrix validation, time-of-day profiles, growth factors",
         "status": "Recommended"},
        {"method": "Smartcard / Oyster", "tag_section": "M1.2 Smartcard",
         "purpose": "Transit trip chains, fare stage and transfer behaviour",
         "sample": "All transit transactions in the study period (3 months)",
         "feeds": "Transit OD, transfer penalties, fare elasticity",
         "status": "Required"},
        {"method": "Pervasive Wi-Fi / Bluetooth sensors", "tag_section": "M1.2 Pervasive",
         "purpose": "Pedestrian and vehicle flows at cordons, stops and interchanges",
         "sample": "Cordon and stop-level sensors, 4-8 weeks",
         "feeds": "Network validation, crowding and interchange dwell",
         "status": "Recommended"},
    ]
    synthetic = {
        "accepted": False,
        "policy": "Statutory rejection of unvalidated LLM synthetic data",
        "statement": (
            "ImperialTAG rejects unvalidated LLM-generated synthetic data as "
            "demand, preference or validation evidence. TAG Unit M1.2 requires "
            "observed, documented and auditable data whose provenance and "
            "measurement error can be inspected; a language model's output "
            "cannot demonstrate provenance or error properties."),
        "permitted_use": (
            "Synthetic data may be used only for unit-test fixtures and UI "
            "demonstrations, clearly labelled, and are never fed into an "
            "appraisal result."),
        "validation_gate": (
            "Any synthetic dataset would need full external validation against "
            "RP/SP and independent counts, plus M1.2 audit sign-off, before use."),
    }
    return {
        "unit": "DfT TAG Unit M1.2 - Data Collection",
        "paradigm": paradigm,
        "methods": methods,
        "synthetic_data": synthetic,
        "validation": {
            "checks": ["expansion factors", "non-response bias", "matrix estimation error",
                       "sample vs population profile", "trip-rate plausibility"],
            "sign_off": "M1.2 data audit before model estimation",
        },
    }


def strategy_package(run: dict) -> dict:
    """Assemble the Strategy and Data tab payload for one model run."""
    scenario = run["scenario"]
    appraisal = run.get("appraisal", {}) or {}
    values = (scenario.get("assumptions", {}) or {}).get("values", {}) or {}
    methodology = recommend_methodology(scenario)
    plan = methodology.pop("data_collection_plan")
    lenses = ethical_appraisal_lenses(
        run.get("map", {}).get("zones", []),
        net_benefit_m=(appraisal.get("npv") or {}).get("net_m"))
    log = uncertainty_log(scenario, appraisal)

    services = scenario.get("services", []) or []
    ict_services = [s for s in services
                    if s.get("ict_equipped") or s.get("wifi") or s.get("usb")]
    rti_services = [s for s in services if s.get("real_time_info")]
    rti_level = len(rti_services) / len(services) if services else 0.0
    departure = departure_time_choice(values, real_time_info=rti_level)
    scheme_model = run.get("scheme_model")
    path_size = (scheme_model.mean_path_size("commute")
                 if scheme_model is not None and hasattr(scheme_model, "mean_path_size") else {})
    extensions = {
        "departure_time": departure,
        "ict": {
            "ivt_discount": round(float(values.get("ict_ivt_discount", 1.0)), 4),
            "wait_reliability_discount": round(float(values.get("rti_wait_discount", 1.0)), 4),
            "ict_equipped_services": len(ict_services),
            "real_time_info_services": len(rti_services),
        },
        "path_size": {"beta": round(float(values.get("path_size_beta", 0.5)), 4),
                      "mean_ps_by_mode": path_size},
    }
    return {"methodology": methodology, "data_collection_plan": plan,
            "ethical_lenses": lenses, "uncertainty_log": log,
            "econometric_extensions": extensions}
