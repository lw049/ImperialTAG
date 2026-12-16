"""Stage 1 DfT EAST option sifting and analytical switching values.

Two tools used in Stage 1 Options Assessment Reports:

* :func:`east_sift` scores a list of candidate options against the five EAST
  dimensions (Strategic, Economic, Managerial, Financial, Commercial), gives
  each a Red/Amber/Green rating with a written sifting rationale, and produces
  the carry-forward recommendation.
* :func:`compute_switching_values` finds the exact break-even thresholds where
  the Benefit-Cost Ratio crosses 1.0 (Low value for money) and 2.0 (High value
  for money) for four uncertainty levers, following DfT TAG Unit M4.

Everything is in real 2026 prices and is evaluated through the same
``run_model`` appraisal as the rest of the suite, so the sifting evidence and
the switching values are always consistent with the published BCR.
"""

from __future__ import annotations

import copy
import math

from .config import apply_overrides, normalise_scenario
from .model import run_model

try:  # Brent's method when scipy is available; bisection otherwise.
    from scipy.optimize import brentq as _brentq
except Exception:  # pragma: no cover - exercised only without scipy
    _brentq = None

EAST_DIMENSIONS = ("Strategic", "Economic", "Managerial", "Financial", "Commercial")
VFM_ECONOMIC_SCORE = {"Very Poor": 10.0, "Poor": 25.0, "Low": 50.0, "Medium": 65.0,
                      "High": 80.0, "Very High": 90.0}
RAG_LEVELS = ("Red", "Amber", "Green")

# DfT TAG Unit M4 switching-value targets.
BCR_LOW_VFM = 1.0
BCR_HIGH_VFM = 2.0


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def _prepare(scenario: dict) -> dict:
    """Normalise a raw or already-normalised scenario document."""
    return normalise_scenario({k: v for k, v in scenario.items() if not k.startswith("_")})


def _rag(score: float) -> str:
    if score >= 70:
        return "Green"
    if score >= 40:
        return "Amber"
    return "Red"


def _dimension(score: float, rationale: str, evidence: dict | None = None) -> dict:
    score = float(max(0.0, min(100.0, score)))
    return {"rag": _rag(score), "score": round(score, 1), "rationale": rationale,
            "evidence": evidence or {}}


# ---------------------------------------------------------------------------
# EAST option sifting
# ---------------------------------------------------------------------------
def _east_scores(run: dict) -> dict:
    sc = run["scenario"]
    ap = run["appraisal"]
    acc = run["accessibility"]
    equity = run["equity"]
    appraisal = sc["assumptions"]["appraisal"]
    bcr = float(ap["npv"]["bcr"])
    vfm = ap["vfm"]
    access = float(acc["change_pct"])
    trips_delta = float(ap["trips_change_pct"])
    optimism = float(appraisal["optimism_bias_pct"])
    construction = int(appraisal["construction_years"])
    capex = float(ap["costs_m"]["capex_total_m"])
    opex = float(appraisal["opex_m_per_year"])
    revenue = float(ap["revenue_m"])
    funding = -float(ap["public_accounts"]["total"]["total"])
    major = sum(1 for f in equity["flags"] if f["severity"] == "major")
    moderate = len(equity["flags"]) - major
    new_services = [s for s in sc["services"] if s.get("in_scheme") and not s.get("in_base")]
    policy_services = [s for s in sc["services"] if s.get("policy_target")]
    scheme_rail = [s for s in sc["services"] if s.get("in_scheme", True) and s["mode"] == "rail"]
    cases = sc.get("cases", {}) or {}

    strategic_score = (50.0 + max(-30.0, min(30.0, access * 3.0))
                       + (10.0 if policy_services else 0.0)
                       + (10.0 if trips_delta >= 0 else -10.0))
    strategic = _dimension(
        strategic_score,
        f"Hansen accessibility {access:+.2f}% on average; {len(new_services)} new and "
        f"{len(policy_services)} policy-target service(s); scheme trips {trips_delta:+.2f}%.",
        {"accessibility_change_pct": round(access, 4), "trips_change_pct": round(trips_delta, 4),
         "new_services": len(new_services), "policy_target_services": len(policy_services)})

    economic_score = VFM_ECONOMIC_SCORE.get(vfm, 50.0)
    economic = _dimension(
        economic_score,
        f"BCR {bcr:.2f} ({vfm} value for money); NPV £{ap['npv']['net_m']:,.1f}m; "
        f"user benefits £{ap['user_benefits_m']['total']:,.1f}m.",
        {"bcr": round(bcr, 4), "vfm": vfm, "npv_m": ap["npv"]["net_m"],
         "benefits_m": ap["npv"]["benefits_m"], "costs_m": ap["npv"]["costs_m"]})

    managerial_score = (85.0 - 0.8 * max(0.0, optimism - 30.0)
                        - 4.0 * max(0, construction - 3)
                        - 10.0 * major - 3.0 * moderate)
    managerial = _dimension(
        managerial_score,
        f"Optimism bias {optimism:.0f}% over {construction} construction years; "
        f"{major} major and {moderate} moderate severance/equity flags.",
        {"optimism_bias_pct": optimism, "construction_years": construction,
         "major_flags": major, "moderate_flags": moderate})

    funding_ratio = funding / max(capex, 1.0)
    if funding <= 0:
        financial_score = 90.0
    elif funding_ratio <= 1.0:
        financial_score = 70.0
    elif funding_ratio <= 2.0:
        financial_score = 50.0
    else:
        financial_score = 30.0
    financial = _dimension(
        financial_score,
        f"PV funding requirement £{funding:,.1f}m against £{capex:,.1f}m capex "
        f"(ratio {funding_ratio:.2f}); fare revenue £{revenue:,.1f}m PV; "
        f"annual opex £{opex:,.1f}m.",
        {"funding_requirement_m": round(funding, 4), "capex_total_m": round(capex, 4),
         "fare_revenue_m": round(revenue, 4), "opex_m_per_year": opex})

    commercial_score = 75.0
    commercial_score += 5.0 if cases.get("procurement") or cases.get("deliverability") else 0.0
    commercial_score -= 10.0 if scheme_rail else 0.0
    commercial_score += 5.0 if not scheme_rail else 0.0
    commercial_score -= 15.0 if capex > 500 else 0.0
    commercial_score -= 10.0 if capex > 1500 else 0.0
    commercial = _dimension(
        commercial_score,
        f"{'Rail' if scheme_rail else 'Bus'} works dominate the scheme; capital scale "
        f"£{capex:,.1f}m; "
        + ("sponsor procurement and delivery plan recorded."
           if cases.get("procurement") or cases.get("deliverability")
           else "procurement route assumed standard sponsor delivery."),
        {"scheme_rail_services": len(scheme_rail), "capex_total_m": round(capex, 4),
         "procurement_recorded": bool(cases.get("procurement") or cases.get("deliverability"))})

    return {"Strategic": strategic, "Economic": economic, "Managerial": managerial,
            "Financial": financial, "Commercial": commercial}


def _east_recommendation(rags: dict) -> str:
    if rags["Economic"] == "Red":
        return "Discard or re-scope: the economic case fails at Stage 1."
    if "Red" in rags.values():
        return "Carry forward only with mitigation: a non-economic dimension is Red."
    if rags["Economic"] == "Green":
        return "Carry forward to Stage 2 options assessment."
    return "Develop further before Stage 2: evidence is Amber."


def east_sift(scenarios: list[dict], use_osm: bool = False) -> dict:
    """Score candidate options on the five EAST dimensions for Stage 1 sifting.

    Each scenario is appraised with :func:`imperialtag.model.run_model`; the
    returned RAG ratings and rationale are derived from the appraisal evidence
    (accessibility, BCR, optimism bias, equity flags, funding requirement and
    delivery scale) so the sift is reproducible from the published numbers.
    """
    if not scenarios:
        raise ValueError("east_sift needs at least one candidate scenario")
    options = []
    for raw in scenarios:
        sc = _prepare(raw)
        run = run_model(sc, use_osm=use_osm)
        scores = _east_scores(run)
        rags = {dim: scores[dim]["rag"] for dim in EAST_DIMENSIONS}
        ap = run["appraisal"]
        options.append({
            "name": run["scenario"]["name"],
            "slug": run["scenario"]["slug"],
            "scores": scores,
            "rag": rags,
            "recommendation": _east_recommendation(rags),
            "kpis": {"bcr": ap["npv"]["bcr"], "vfm": ap["vfm"],
                     "npv_m": ap["npv"]["net_m"],
                     "accessibility_change_pct": run["accessibility"]["change_pct"],
                     "equity_flags": len(run["equity"]["flags"])},
        })

    counts = {dim: {level: sum(1 for o in options if o["rag"][dim] == level)
                    for level in RAG_LEVELS} for dim in EAST_DIMENSIONS}
    ranking = sorted(options, key=lambda o: (o["scores"]["Economic"]["score"],
                                             o["scores"]["Strategic"]["score"],
                                             o["scores"]["Managerial"]["score"]),
                     reverse=True)
    header = ["Option", *EAST_DIMENSIONS, "BCR", "Recommendation"]
    rows = [[o["name"], *[o["rag"][d] for d in EAST_DIMENSIONS],
             f"{o['kpis']['bcr']:.2f}", o["recommendation"]] for o in ranking]
    markdown = "\n".join([
        "# Stage 1 EAST option sift",
        "",
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(":---" for _ in header) + " |",
        *("| " + " | ".join(str(c) for c in row) + " |" for row in rows),
    ])
    return {
        "caption": "Stage 1 EAST (Early Assessment and Sifting Tool) option assessment",
        "dimensions": list(EAST_DIMENSIONS),
        "rag_levels": list(RAG_LEVELS),
        "options": options,
        "ranking": [o["slug"] for o in ranking],
        "rag_counts": counts,
        "recommendation": ranking[0]["recommendation"] if ranking else "",
        "markdown": markdown,
    }


# ---------------------------------------------------------------------------
# Switching values (DfT TAG Unit M4)
# ---------------------------------------------------------------------------
def _bisect(f, target: float, a: float, b: float, tol: float) -> float:
    """Bisection on f(x) - target for a bracketing interval [a, b]."""
    fa = f(a) - target
    for _ in range(200):
        if b - a <= tol:
            break
        m = 0.5 * (a + b)
        fm = f(m) - target
        if fm == 0.0:
            return m
        if fa * fm < 0:
            b = m
        else:
            a, fa = m, fm
    return 0.5 * (a + b)


def _bracket(f, target: float, lo: float, hi: float) -> tuple[float, float] | float | None:
    """Find a sign-changing bracket by doubling out from 0 in each direction."""
    f0 = f(0.0) - target
    if f0 == 0.0:
        return 0.0
    for direction, bound in ((1.0, hi), (-1.0, lo)):
        prev_x, prev_f = 0.0, f0
        step = 5.0
        x = 0.0
        while (bound - x) * direction > 1e-9:
            x = direction * min(abs(bound), abs(x) + step)
            fx = f(x) - target
            if fx == 0.0:
                return x
            if fx * prev_f < 0:
                return (prev_x, x)
            prev_x, prev_f = x, fx
            step *= 2.0
    return None


def _solve(f, target: float, lo: float, hi: float, tol: float) -> float | None:
    bracket = _bracket(f, target, lo, hi)
    if bracket is None:
        return None
    if isinstance(bracket, float):
        return bracket
    a, b = bracket
    if _brentq is not None:
        try:
            return float(_brentq(lambda x: f(x) - target, a, b, xtol=tol))
        except Exception:  # pragma: no cover - numerical edge, bisection is safe
            pass
    return _bisect(f, target, a, b, tol)


def _memo(fn):
    cache: dict[float, float] = {}

    def inner(x: float) -> float:
        key = round(float(x), 6)
        if key not in cache:
            cache[key] = float(fn(key))
        return cache[key]

    inner.cache = cache  # type: ignore[attr-defined]
    return inner


def _entry(value: float | None, target: float, f) -> dict:
    if value is None:
        return {"found": False, "value_pct": None, "bcr_at_value": None,
                "target": target}
    return {"found": True, "value_pct": round(value, 4),
            "bcr_at_value": round(float(f(value)), 6), "target": target}


def compute_switching_values(scenario: dict, use_osm: bool = False,
                             tolerance: float = 1e-4) -> dict:
    """Exact BCR break-even thresholds for four uncertainty levers.

    Levers (percentage change from the scheme case):

    * ``capex_overrun_pct`` - capital cost multiplier on capex including
      optimism bias (benefits unchanged, so the BCR is exact in closed form).
    * ``demand_shortfall_pct`` - proportional patronage/demand shortfall
      (benefits scale with demand, costs are fixed).
    * ``vot_growth_pct`` - growth in all three values of time, re-appraised
      through the model.
    * ``land_use_growth_pct`` - growth in dependent-development land use
      (corridor ``land_use_growth`` and per-zone ``o_growth_pct`` /
      ``d_growth_pct``), re-appraised through the model.

    A positive value is the adverse direction (overrun, shortfall, growth);
    a negative value is the favourable direction needed to reach the target.
    Roots are found with ``scipy.optimize.brentq`` when scipy is installed and
    by bisection otherwise.
    """
    sc = _prepare(scenario)
    run0 = run_model(sc, use_osm=use_osm)
    ap0 = run0["appraisal"]
    base_bcr = float(ap0["npv"]["bcr"])
    benefits = float(ap0["npv"]["benefits_m"])
    costs = float(ap0["npv"]["costs_m"])
    amcb = {row["category"]: float(row["value_m"]) for row in ap0["amcb"]["rows"]}
    pv_capex = -amcb["Capital costs (incl. optimism bias)"]
    pv_opex = -amcb["Operating costs"]

    def capex_bcr(x: float) -> float:
        return benefits / (pv_capex * (1.0 + x / 100.0) + pv_opex) if pv_opex + pv_capex > 0 else math.inf

    def demand_bcr(x: float) -> float:
        factor = 1.0 - x / 100.0
        if factor <= 0 or costs <= 0:
            return 0.0
        return benefits * factor / costs

    def vot_bcr(x: float) -> float:
        return float(run_model(apply_overrides(sc, {"vot_factor": 1.0 + x / 100.0}),
                               use_osm=use_osm)["appraisal"]["npv"]["bcr"])

    def land_bcr(x: float) -> float:
        factor = 1.0 + x / 100.0
        adjusted = copy.deepcopy(sc)
        growth = adjusted["assumptions"]["appraisal"].setdefault("land_use_growth", {})
        for key in ("population_pct", "employment_pct"):
            growth[key] = float(growth.get(key, 0.0)) * factor
        for zone in adjusted["zones"]:
            for key in ("o_growth_pct", "d_growth_pct"):
                if key in zone:
                    zone[key] = float(zone[key]) * factor
        return float(run_model(adjusted, use_osm=use_osm)["appraisal"]["npv"]["bcr"])

    levers = [
        ("capex_overrun_pct", "Capital cost overrun", "adverse", -95.0, 1000.0, capex_bcr,
         "Capital cost multiplier applied to capex including optimism bias; benefits held fixed."),
        ("demand_shortfall_pct", "Patronage / demand shortfall", "adverse", -200.0, 99.0, demand_bcr,
         "Proportional demand shortfall: user benefits, revenue and externalities scale with demand; costs are fixed."),
        ("vot_growth_pct", "Value-of-time growth", "two-way", -95.0, 1000.0, vot_bcr,
         "All three values of time scaled and the full model re-appraised."),
        ("land_use_growth_pct", "Dependent development land-use growth", "two-way", -95.0, 1000.0, land_bcr,
         "Corridor land_use_growth and per-zone o/d growth scaled and the full model re-appraised."),
    ]
    switching = {}
    for key, label, direction, lo, hi, fn, mechanism in levers:
        f = _memo(fn)
        to_low = _solve(f, BCR_LOW_VFM, lo, hi, tolerance)
        to_high = _solve(f, BCR_HIGH_VFM, lo, hi, tolerance)
        switching[key] = {
            "label": label, "direction": direction, "mechanism": mechanism,
            "search_range_pct": [lo, hi],
            "bcr_1": _entry(to_low, BCR_LOW_VFM, f),
            "bcr_2": _entry(to_high, BCR_HIGH_VFM, f),
            "evaluations": len(f.cache),  # type: ignore[attr-defined]
        }
    return {
        "scenario": {"name": run0["scenario"]["name"], "slug": run0["scenario"]["slug"]},
        "base_bcr": round(base_bcr, 6),
        "base_vfm": ap0["vfm"],
        "targets": {"bcr_1_low_vfm": BCR_LOW_VFM, "bcr_2_high_vfm": BCR_HIGH_VFM},
        "switching_values": switching,
        "method": {"root_finding": "scipy.optimize.brentq" if _brentq is not None else "bisection",
                   "tolerance_pct": tolerance},
        "guidance": ("DfT TAG Unit M4: a switching value is the change in an input at which the "
                     "option changes value-for-money category. Values are percentage changes from "
                     "the scheme case; positive is the adverse direction."),
    }
