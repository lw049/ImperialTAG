"""Reporting: AST, Five Cases, tables, charts, maps and export files."""

from __future__ import annotations

import csv
import html
import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from .config import PROJECT_ROOT
from .evaluation import evaluation_plan
from .healthy_streets import appraisal_summary
from .strategy import strategy_package

# Imperial data-visualisation sequence (DESIGN_SPEC.md section 1).
IMPERIAL_PALETTE = ["#0000CD", "#C71585", "#7B68EE", "#FF4500", "#008080",
                    "#FF0000", "#006400", "#8B4513", "#000080", "#708090"]
IMPERIAL_BLUE, IMPERIAL_NAVY, IMPERIAL_CREAM = "#0000CD", "#000080", "#FBF7DC"
IMPERIAL_GREY, IMPERIAL_CHARCOAL, IMPERIAL_SLATE = "#F5F5F5", "#232333", "#708090"
# High-contrast cycle semantic colour (DESIGN_SPEC map palette).
IMPERIAL_CYCLE_GREEN = "#15803D"


# ---------------------------------------------------------------------------
# JSON helpers and formatting
# ---------------------------------------------------------------------------
def jsonable(obj):
    """Recursively convert numpy/scalar values to JSON-safe Python types."""
    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return jsonable(obj.tolist())
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        obj = float(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, Path):
        return str(obj)
    return obj


def money(value, dp: int = 1) -> str:
    if value is None:
        return "n/a"
    sign = "-" if value < 0 else ""
    return f"{sign}£{abs(value):,.{dp}f}m"


def _scale_from_value(value) -> str:
    if value is None:
        return "Neutral"
    v = abs(value)
    if v >= 1000:
        return "Large"
    if v >= 250:
        return "Moderate"
    if v >= 50:
        return "Slight"
    return "Neutral"


def _direction(value) -> str:
    if value is None or abs(value) < 0.5:
        return "Neutral"
    return "Beneficial" if value > 0 else "Adverse"


# ---------------------------------------------------------------------------
# AST
# ---------------------------------------------------------------------------
def build_ast(run: dict) -> dict:
    scenario = run["scenario"]
    ap = run["appraisal"]
    acc = run["accessibility"]
    equity = run["equity"]
    boroughs = sorted({z.get("borough", "") for z in run["map"]["zones"] if z.get("borough")})
    rows = []

    def add(area, assessment, value=None, direction=None, scale=None):
        rows.append([area, assessment,
                     money(value) if value is not None else "Not monetised",
                     direction or _direction(value), scale or _scale_from_value(value)])

    business = ap["user_benefits_m"]["business"]
    other_users = ap["user_benefits_m"]["commute"] + ap["user_benefits_m"]["leisure"]
    add("Economy - Business users", "Business user benefits from lower generalised costs, "
        "including working time.", business)
    add("Economy - Reliability", "Dedicated corridor with published headways improves "
        "journey-time reliability for users on the new links.")
    add("Economy - Regeneration", f"Supports local-plan growth across "
        f"{', '.join(boroughs[:4])}{' and others' if len(boroughs) > 4 else ''}, "
        f"with {scenario['assumptions']['appraisal']['land_use_growth']['population_pct']:.1f}% "
        "population growth in the scheme case.", None)
    add("Economy - Wider impacts", "Accessibility to employment changes by "
        f"{acc['change_pct']:+.1f}% on average (Hansen accessibility).", None)

    ext = ap["externality_m"]
    add("Environment - Greenhouse gases", "Change in carbon from car vehicle-km "
        f"({ap['car_vkm']['change_pct']:+.2f}%).", ext.get("ghg"))
    add("Environment - Air quality", "Change in vehicle emissions from car vehicle-km.",
        ext.get("air_quality"))
    add("Environment - Noise", "Road-noise exposure change from car vehicle-km.",
        ext.get("noise"))
    add("Environment - Townscape, heritage, biodiversity, water",
        "No significant adverse effects identified at the strategic level; scheme uses "
        "existing corridors with new station infrastructure.", None, "Neutral", "Neutral")
    add("Social - Commuting and other users", "Commuter and leisure user benefits.",
        other_users)
    add("Social - Accidents", "Road casualty change from car vehicle-km.",
        ext.get("accidents"))
    hs = run.get("healthy_streets")
    if hs:
        hs_summary = appraisal_summary(hs)
        hs_delta = hs_summary.get("delta_pct") or 0.0
        hs_direction = ("Beneficial" if hs_delta > 0
                        else ("Adverse" if hs_delta < 0 else "Neutral"))
        hs_scale = "Moderate" if abs(hs_delta) >= 10 else "Slight"
        add("Social - Physical activity",
            "Active access to stops and increased transit use. Healthy Streets Check "
            f"{(hs_summary.get('existing_pct') or 0.0):.0f}% -> "
            f"{(hs_summary.get('proposed_pct') or 0.0):.0f}% "
            f"({hs_delta:+.1f} pp); 'Easy to cross' "
            f"{(hs_summary.get('easy_to_cross_delta') or 0.0):+.1f} pp, 'People feel safe' "
            f"{(hs_summary.get('safety_delta') or 0.0):+.1f} pp.", None, hs_direction, hs_scale)
        flag_count = len(hs_summary.get("red_flags") or [])
        add("Social - Streetscape and junction safety",
            f"Healthy Streets junction audit: red-flag status "
            f"{hs_summary.get('red_flag_status')}"
            + (f" ({flag_count} critical metric(s))" if flag_count else "")
            + f"; walk weight factor {(hs_summary.get('walk_weight_factor') or 0.0):.2f}, "
            f"interchange penalty "
            f"{(hs_summary.get('interchange_penalty_factor') or 0.0):.2f}.",
            None, hs_direction, hs_scale)
        add("Social - Journey quality and security",
            f"Streetscape and perceived safety: 'People feel safe' "
            f"{(hs_summary.get('safety_delta') or 0.0):+.1f} pp and "
            f"'Things to see and do' improved by the junction design.",
            None, hs_direction, hs_scale)
    else:
        add("Social - Physical activity", "Active access to stops and increased transit use.",
            None)
        add("Social - Journey quality and security", "New rolling stock/buses, lighting and "
            "staffed station environments improve journey quality and security.", None)
    cyc = ap.get("cycle") or {}
    if cyc.get("enabled"):
        km = cyc.get("km") or {}
        add("Social - Active travel (cycling)",
            f"Cycle mode share {cyc.get('share_base', 0.0):.1%} -> "
            f"{cyc.get('share_scheme', 0.0):.1%}; {km.get('change_daily', 0.0):+,.0f} "
            f"cycle-km/day with {km.get('segregated_share', 0.0):.0%} on segregated "
            "infrastructure. WebTAG Unit A5.1 physical-activity benefit.",
            cyc.get("health_benefit_m"))
        add("Social - Cycling safety",
            f"Cycle casualty risk at £{cyc.get('casualty_gbp_per_km', 0.0):.2f}/km, "
            f"Healthy Streets risk factor {cyc.get('safety_factor', 1.0):.2f} and "
            f"{cyc.get('collision_context', {}).get('cycle') or 0} recorded cycle collisions "
            "in the junction context.", cyc.get("safety_benefit_m"))
    add("Social - Accessibility", f"Frequency-weighted stop access changes by "
        f"{acc['change_pct']:+.1f}%; {equity['zones_flagged']} vulnerable zones flagged by "
        "the severance audit.", None)
    add("Social - Affordability", f"Average fare paid changes by {ap['fare_change_pct']:+.1f}%.",
        None, "Beneficial" if ap["fare_change_pct"] < -0.5 else ("Adverse" if ap["fare_change_pct"] > 0.5 else "Neutral"),
        "Slight" if abs(ap["fare_change_pct"]) > 1 else "Neutral")
    add("Social - Severance", f"{equity['major']} major and "
        f"{len(equity['flags']) - equity['major']} moderate severance flags in deprived or "
        "car-free zones.", None, "Adverse" if equity["flags"] else "Neutral",
        "Moderate" if equity["major"] else ("Slight" if equity["flags"] else "Neutral"))
    add("Social - Option and non-use values", "Improved network resilience and an expanded "
        "transit option for residents without a car.", None)
    add("Public accounts - Exchequer", "Fare revenue, operating costs and capital grant.",
        ap["public_accounts"]["total"]["total"])
    sdi_scores = [s for row in ap["sdi"]["matrix"] for s in row]
    add("Distributional impacts", f"{sum(1 for s in sdi_scores if s > 0)} beneficial and "
        f"{sum(1 for s in sdi_scores if s < 0)} adverse group-impact scores on the 7-point SDI.",
        None, "Beneficial" if sum(sdi_scores) > 0 else "Adverse",
        "Moderate" if abs(sum(sdi_scores)) > 6 else "Slight")
    # CIVE70120 curriculum assessments.
    cv = ap.get("cv") or {}
    if cv:
        add("Economy - Welfare (CV)", "Exact log-sum Compensating Variation against the "
            f"Rule of a Half ({(cv.get('divergence_pct') or 0):+.1f}% divergence"
            f"{'; flagged' if cv.get('flag') else ''}).", cv.get("cv_m_pv"))
    emdss = ap.get("emdss") or {}
    if (emdss.get("mcda") or {}).get("ranking"):
        ranking = emdss["mcda"]["ranking"]
        add("Management - MCDA", f"EM-DSS {emdss['mcda'].get('mode', 'basic')} MCDA ranking: "
            f"{' > '.join(ranking)}; recommendation {emdss.get('recommendation', 'n/a')}.",
            None, "Beneficial" if ranking[0] == "Scheme" else "Neutral", "Slight")
    stakeholders = ap.get("stakeholders") or {}
    stake_summary = stakeholders.get("summary") or {}
    if stake_summary:
        add("Social - Stakeholder alignment", f"{stake_summary.get('support', 0)} support, "
            f"{stake_summary.get('neutral', 0)} neutral, {stake_summary.get('oppose', 0)} oppose; "
            f"weighted alignment {stake_summary.get('alignment_score', 0):+d}.",
            None, "Beneficial" if stake_summary.get("alignment_score", 0) > 0 else "Adverse",
            "Moderate" if abs(stake_summary.get("alignment_score", 0)) >= 10 else "Slight")

    non_converged = [purpose for purpose, block in
                     (getattr(run.get("demand"), "purposes", {}) or {}).items()
                     if not all((block.get("furness_converged") or {}).values())]
    if non_converged:
        add("Management - IPF convergence",
            f"Furness did not converge for {', '.join(non_converged)}; the OD "
            "matrices may not reproduce their trip-end marginals.",
            None, "Adverse", "Moderate")

    # Optional specialist engines (scenario junction / validation / safety blocks).
    junction = run.get("junction") or {}
    if junction and "error" not in junction:
        sim = junction.get("simulation") or {}
        bus = junction.get("bus") or {}
        crossing = junction.get("crossing") or {}
        oversaturated = bool(sim.get("oversaturated"))
        add("Social - Junction safety and delay",
            f"Signalised junction {junction.get('id', '')}: LOS "
            f"{sim.get('junction_los', 'A')}, average delay "
            f"{(sim.get('average_delay_s') or 0.0):.1f} s/veh, worst approach "
            f"{sim.get('worst_approach') or 'n/a'}, bus delay "
            f"{(bus.get('average_bus_delay_s') or 0.0):.1f} s, pedestrian max "
            f"average wait {(crossing.get('max_average_wait_s') or 0.0):.1f} s"
            f"{' (oversaturated)' if oversaturated else ''}.",
            None, "Adverse" if oversaturated else "Beneficial",
            "Moderate" if oversaturated else "Slight")
    validation = run.get("validation") or {}
    if validation and "error" not in validation:
        counts = validation.get("counts") or {}
        bus = validation.get("bus_delay") or {}
        caps = validation.get("capacities") or {}
        add("Management - Model validation",
            f"GEH: {counts.get('count_passing', 0)}/{counts.get('count', 0)} count pairs "
            f"pass (threshold {counts.get('geh_pass_threshold', 5):g}); bus-delay "
            f"benchmark {'pass' if bus.get('passed') else 'fail'}; capacity screen "
            f"{len(caps.get('overloaded') or [])} overloaded link(s).",
            None, "Neutral", "Moderate" if validation.get("passed") else "Slight")
    safety = run.get("safety") or {}
    if safety and "error" not in safety:
        eb = safety.get("before_after") or {}
        reduction = eb.get("reduction_pct")
        if reduction is not None:
            add("Social - Road safety (EB before/after)",
                f"EB before-after: {reduction:+.1f}% change in collisions (index "
                f"{(eb.get('index_of_effectiveness') or 0):.3f}, 95% CI "
                f"{(eb.get('ci95_low') or 0):.2f}-{(eb.get('ci95_high') or 0):.2f}, "
                f"p = {(eb.get('p_value') or 0):.4f}).",
                None, "Beneficial" if reduction > 0 else "Adverse",
                "Moderate" if abs(reduction) >= 20 else "Slight")
        risk = safety.get("casualty_risk") or {}
        groups = risk.get("groups") or {}
        if groups:
            worst = max(groups, key=lambda name: groups[name].get("risk_ratio") or 0.0)
            add("Social - Casualty risk by user group",
                f"{len(groups)} road-user groups; highest risk ratio {worst} "
                f"{(groups[worst].get('risk_ratio') or 0):.2f}; KSI Gini "
                f"{(risk.get('ksi_gini') or 0):.3f}.",
                None, "Adverse" if (groups[worst].get("risk_ratio") or 0) > 1 else "Neutral",
                "Moderate" if (risk.get("ksi_gini") or 0) >= 0.4 else "Slight")

    # Auto-wired observed evidence (scenario / cache / fallback).
    observed = run.get("observed_data") or {}
    observed_validation = observed.get("validation") or {}
    obs_counts = observed_validation.get("counts") or {}
    if obs_counts.get("rows"):
        add("Management - Observed counts (GEH)",
            f"{obs_counts.get('count_passing', 0)}/{obs_counts.get('count', 0)} matched "
            f"observed links pass GEH < {obs_counts.get('geh_pass_threshold', 5):g}; "
            f"{len(obs_counts.get('unmatched') or [])} unmatched link id(s) skipped.",
            None, "Neutral", "Moderate" if obs_counts.get("passed") else "Slight")
    elif obs_counts:
        add("Management - Observed counts (GEH)",
            f"Observed counts not validated: {obs_counts.get('reason', 'no matching links')}.",
            None, "Neutral", "Neutral")
    obs_bus = observed_validation.get("bus_delay") or {}
    obs_bench = obs_bus.get("benchmark") or {}
    if obs_bench.get("periods"):
        pairs = "; ".join(f"{period} {row.get('modelled', 0):.2f} vs "
                          f"{row.get('forecast', 0):.1f} min"
                          for period, row in obs_bench["periods"].items())
        add("Social - Bus delay benchmark",
            f"Bus delay ({pairs}) is {'within' if obs_bench.get('passed') else 'outside'} "
            f"the TfL Monument tolerance ({obs_bench.get('tolerance_min', 0.5):g} min); "
            f"junction supplied the peak value: {obs_bus.get('junction_supplied_peak')}.",
            None, "Beneficial" if obs_bench.get("passed") else "Adverse", "Slight")
    obs_risk = observed.get("casualty_risk") or {}
    obs_groups = obs_risk.get("groups") or {}
    if obs_groups:
        worst = max(obs_groups, key=lambda name: obs_groups[name].get("ksi_risk_ratio") or 0.0)
        overall = obs_risk.get("overall") or {}
        add("Social - Casualty risk (STATS19)",
            f"{overall.get('casualties', 0)} casualties ({overall.get('ksi', 0)} KSI) across "
            f"{len(obs_groups)} road-user groups; highest KSI risk ratio {worst} "
            f"{(obs_groups[worst].get('ksi_risk_ratio') or 0):.2f}; KSI Gini "
            f"{(obs_risk.get('ksi_gini') or 0):.3f}.",
            None, "Adverse" if (obs_groups[worst].get("ksi_risk_ratio") or 0) > 1 else "Neutral",
            "Moderate" if (obs_risk.get("ksi_gini") or 0) >= 0.4 else "Slight")

    cc = ap.get("cost_checks") or {}
    if cc:
        tag_range = cc.get("tag_range_pct") or {}
        ref = cc.get("reference_class") or {}
        add("Economy - Cost estimate (A1.2)",
            f"Optimism bias {cc.get('applied_pct', 0):.0f}% applied vs "
            f"{cc.get('recommended_pct', 0):.0f}% recommended for {cc.get('scheme_type')} "
            f"at {str(cc.get('stage', '')).upper()} (TAG range "
            f"{tag_range.get('low', 0):.0f}-{tag_range.get('high', 0):.0f}%); "
            f"{'within' if cc.get('within_tag_range') else 'outside'} the TAG range. "
            f"Reference class top risk: {ref.get('top_failure_mode', 'n/a')}.",
            None, "Neutral", "Slight")


    walk = ap.get("walking") or {}
    if walk.get("enabled"):
        walk_km = walk.get("km") or {}
        add("Social - Active travel (walking)",
            f"{walk_km.get('change_daily', 0.0):+,.0f} walk-km/day on station access legs "
            f"({walk_km.get('base_daily', 0.0):,.0f} -> {walk_km.get('scheme_daily', 0.0):,.0f} km); "
            "WebTAG Unit A5.1 physical-activity appraisal.",
            (walk.get("health_benefit_m") or 0.0) + (walk.get("safety_benefit_m") or 0.0))


    return {"caption": f"Appraisal Summary Table - {scenario['name']}",
            "columns": ["Impact area", "Assessment", "Monetised (£m PV)", "Direction", "Scale"],
            "rows": rows}


# ---------------------------------------------------------------------------
# Five Cases
# ---------------------------------------------------------------------------
def build_cases(run: dict) -> dict:
    sc = run["scenario"]
    ap = run["appraisal"]
    acc = run["accessibility"]
    boroughs = sorted({z.get("borough", "") for z in run["map"]["zones"] if z.get("borough")})
    bcr = ap["npv"]["bcr"]
    vfm = ap["vfm"]
    growth = sc["assumptions"]["appraisal"]["land_use_growth"]
    new_services = [s for s in sc["services"] if s.get("in_scheme") and not s.get("in_base")]
    new_stops = [s["name"] for s in run["map"]["stations"] if s["scheme"] and not s["base"]]
    service_labels = []
    for svc in new_services:
        label = svc["name"]
        if label.lower() == sc["name"].lower():
            label = f"new {svc['mode']} service"
        if label.lower() in (x.lower() for x in service_labels):
            continue
        service_labels.append(label)
    option_text = sc["name"] + ((" - " + ", ".join(service_labels)) if service_labels else "")
    capex = ap["costs_m"]["capex_total_m"]
    opex = sc["assumptions"]["appraisal"]["opex_m_per_year"]
    revenue = ap["revenue_m"]
    overrides = sc.get("cases", {})

    strategic = {
        "problem": sc.get("description", f"{sc['name']} addresses constrained transport capacity."),
        "objectives": [
            f"Improve public transport accessibility across {', '.join(boroughs[:5]) or 'the study area'}.",
            "Support adopted local-plan housing and employment growth.",
            "Shift trips from car to public transport and reduce car vehicle-km.",
            "Improve access for deprived and car-free households.",
        ],
        "options": [
            "Do minimum: existing rail, bus and highway network with committed services.",
            f"Do something: {option_text}.",
        ],
        "summary": (f"The scheme adds {len(new_services)} new service(s) and {len(new_stops)} newly "
                    f"served stop(s), raising Hansen accessibility by {acc['change_pct']:.1f}%."),
    }
    economic = {
        "bcr": bcr, "npv_m": ap["npv"]["net_m"], "vfm_rating": vfm,
        "summary": (f"Present value benefits are {money(ap['npv']['benefits_m'])} against "
                    f"{money(ap['npv']['costs_m'])} of costs, giving a Benefit-Cost Ratio of "
                    f"{bcr:.2f} ({vfm} value for money)."),
    }
    commercial = {
        "procurement": overrides.get("procurement") or (
            "Delivered by the sponsoring transport authority with a design-and-build contractor, "
            "under the Department for Transport's transport capital programme and funding agreement."),
        "deliverability": overrides.get("deliverability") or (
            "Construction is assumed over "
            f"{sc['assumptions']['appraisal']['construction_years']} years. The scheme uses "
            "existing alignments where possible, limiting land acquisition and utility risk."),
        "summary": "Procurement route and delivery plan are assumed to be deliverable within the appraisal period.",
    }
    risk = ap.get("risk_register") or {}
    financial = {
        "capex_m": capex, "opex_m": opex, "fare_revenue_m": revenue,
        "summary": (f"Capital cost is {money(capex)} including optimism bias and the "
                    f"quantified cost-risk register; annual operating cost is "
                    f"{money(opex)}. Discounted fare revenue is {money(revenue)}. "
                    + (f"The discounted net public funding requirement is "
                       f"{money(-ap['public_accounts']['total']['total'])}."
                       if ap['public_accounts']['total']['total'] <= 0 else
                       f"The discounted net public surplus is "
                       f"{money(ap['public_accounts']['total']['total'])}.")),
    }
    management = {
        "governance": overrides.get("governance") or (
            "Programme board with the sponsor, the Department for Transport and the "
            "local authorities; quarterly assurance reviews through the transport "
            "business case gate process."),
        "risks": [
            f"Capital cost uncertainty: Monte Carlo P95 BCR is {ap['monte_carlo']['p95']:.2f}.",
            f"Demand risk: 5th percentile BCR is {ap['monte_carlo']['p5']:.2f}.",
            f"Equity risk: {run['equity']['zones_flagged']} vulnerable zones flagged in the severance audit.",
            "Delivery risk from construction inflation and utility diversion.",
        ] + ([f"Cost-risk register: P80 exposure {money(risk['p80_m'])} "
              f"(expected {money(risk['expected_m'])}); largest risk "
              f"'{max(risk['items'], key=lambda item: item['expected_m'])['name']}'."]
             if risk.get("items") else []),
        "summary": "Risks are managed through the Green Book five-case assurance process.",
    }
    if overrides:
        for case_name, payload in overrides.items():
            target = {"strategic": strategic, "economic": economic, "commercial": commercial,
                      "financial": financial, "management": management}.get(case_name)
            if target and isinstance(payload, dict):
                target.update(payload)
    # CIVE70120: map the curriculum assessments into the Five Cases.
    for case_name, items in (ap.get("five_cases") or {}).items():
        target = {"strategic": strategic, "economic": economic, "commercial": commercial,
                  "financial": financial, "management": management}.get(case_name)
        if target is not None and items:
            target["curriculum"] = items
    stakeholders = ap.get("stakeholders") or {}
    stake_summary = stakeholders.get("summary") or {}
    if stake_summary and isinstance(management.get("risks"), list):
        management["risks"].append(
            f"Stakeholder risk: {stake_summary.get('oppose', 0)} opposing group(s); priority "
            f"{', '.join(stake_summary.get('priority', [])) or 'none'}.")
    return {"strategic": strategic, "economic": economic, "commercial": commercial,
            "financial": financial, "management": management}


# ---------------------------------------------------------------------------
# Assemble the API/UI result
# ---------------------------------------------------------------------------
def assemble_result(run: dict) -> dict:
    sc = run["scenario"]
    ap = run["appraisal"]
    demand = run["demand"]
    acc = run["accessibility"]
    result = {
        "meta": {
            "name": sc["name"], "slug": sc["slug"],
            "description": sc.get("description", ""),
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "price_base": ap["price_base"], "horizon_years": ap["horizon_years"],
            "discount": ap.get("discount", {}),
            "scenario_path": sc.get("_path", ""),
        },
        "kpis": {
            "bcr": ap["npv"]["bcr"], "npv_m": ap["npv"]["net_m"],
            "benefits_m": ap["npv"]["benefits_m"], "costs_m": ap["npv"]["costs_m"],
            "user_benefits_m": ap["user_benefits_m"]["total"],
            "trips_scheme_daily": demand.totals["trips_scheme_daily"],
            "car_vkm_change_daily": ap["car_vkm"]["change_daily"],
            "cycle_share_scheme": (demand.mode_share_scheme or {}).get("cycle", 0.0),
            "cycle_km_change_daily": ((ap.get("cycle") or {}).get("km") or {}).get("change_daily", 0.0),
            "accessibility_change_pct": acc["change_pct"],
            "vfm_rating": ap["vfm"],
            "monte_carlo_p_bcr_gt_1": ap["monte_carlo"]["prob_bcr_gt_1"],
            "monte_carlo_p_bcr_gt_2": ap["monte_carlo"].get("prob_bcr_gt_2"),
        },
        "cases": build_cases(run),
        "ast": build_ast(run),
        "tee": ap["tee"],
        "public_accounts": ap["public_accounts"],
        "amcb": ap["amcb"],
        "sdi": ap["sdi"],
        "vfm": ap.get("vfm_detail"),
        "carbon": ap.get("carbon"),
        "risk_register": ap.get("risk_register"),
        "cost_checks": ap.get("cost_checks"),
        "advanced": ap.get("advanced", {}),
        "tornado": ap["tornado"],
        "monte_carlo": ap["monte_carlo"],
        "emdss": ap.get("emdss"),
        "cv": ap.get("cv"),
        "future_mobility": ap.get("future_mobility"),
        "stakeholders": ap.get("stakeholders"),
        "healthy_streets": run.get("healthy_streets"),
        "crowding": run.get("crowding"),
        "observed_data": run.get("observed_data"),
        "junction": run.get("junction"),
        "junctions": run.get("junctions"),
        "junction_comparison": run.get("junction_comparison"),
        "validation": run.get("validation"),
        "safety": run.get("safety"),
        "cycle": ap.get("cycle"),
        "assignment": run.get("assignment"),
        "curriculum": run.get("curriculum"),
        "map": run["map"],
        "strategy": strategy_package(run),
        "tables": {
            "mode_share": {"base": demand.mode_share_base, "scheme": demand.mode_share_scheme},
            "demand": demand.totals,
            "accessibility": {"base_mean": acc["hansen_base_mean"],
                              "scheme_mean": acc["hansen_scheme_mean"],
                              "change_pct": acc["change_pct"],
                              "walk_network": acc["walk_network_source"],
                              "method": acc.get("method", "hansen"),
                              "method_results": acc.get("method_results")},
            "annual": ap["annual"],
            "externalities": ap["externality_m"],
            "equity": run["equity"],
        },
    }
    result["evaluation"] = evaluation_plan(result)
    result["report_markdown"] = render_report_markdown(result, run)
    return jsonable(result)


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------
def _vfm_markdown(vfm: dict | None) -> str:
    """The 2024 VfM levels and single-BCR presentation for the report."""
    if not vfm:
        return "_Not available._"

    def fmt(value) -> str:
        return "-" if value is None else f"{value:.2f}"

    return "\n".join([
        f"The 2024 DfT framework reports three BCR levels: **Initial "
        f"{fmt(vfm.get('initial_bcr'))}**, **Adjusted {fmt(vfm.get('adjusted_bcr'))}**, "
        f"**Indicative {fmt(vfm.get('indicative_bcr'))}**. The final category is "
        f"**{vfm.get('category')}**, taken from the {vfm.get('level_used')} level.",
        "",
        f"Single monetised BCR presentation: **"
        f"{fmt((vfm.get('presentation') or {}).get('single_bcr'))}**. "
        f"{(vfm.get('presentation') or {}).get('note', '')}",
    ])


def _sdi_groups_markdown(result: dict) -> list[str]:
    """Group-level SDI inputs and headline disproportion flags."""
    report = (result.get("sdi") or {}).get("group_report")
    if not report:
        return []
    rows = [[group, f"{float(row.get('share', 0)) * 100:.1f}%",
             f"{float(row.get('mean_imd_decile', 0)):.1f}",
             f"{float(row.get('car_ownership', 0)):.2f}",
             f"{float(row.get('deprivation_weight', 0)):.2f}"]
            for group, row in (report.get("profiles") or {}).items()]
    summary = report.get("summary") or {}
    return ["", "### Group-level inputs (TAG A4.2)", "",
            _md_table(rows, ["Group", "Population share", "Mean IMD decile",
                             "Car ownership", "Deprivation weight"]),
            "",
            f"Impacts with a disproportionate effect: "
            f"{', '.join(summary.get('impacts_flagged', [])) or 'none'}. "
            f"Groups most affected: "
            f"{', '.join(summary.get('groups_most_affected', [])) or 'none'}."]


def _place_based_markdown(result: dict) -> list[str]:
    """Place-based table and concentration summary (TAG A4.3)."""
    block = (result.get("advanced") or {}).get("place_based")
    if not block or not block.get("places"):
        return []
    rows = [[place.get("name"), f"{float(place.get('population', 0)):,.0f}",
             f"{float(place.get('benefit_m', 0)):.2f}",
             f"{float(place.get('benefit_per_capita_gbp', 0)):.1f}",
             f"{float(place.get('accessibility_delta', 0)):+.2f}",
             f"{float(place.get('regeneration_score', 0)):.1f}"]
            for place in block["places"]]
    summary = block.get("summary") or {}
    return ["", "## Place-based analysis (TAG A4.3)", "",
            _md_table(rows, ["Place", "Population", "Benefit £m", "£ per capita",
                             "Accessibility Δ%", "Regeneration score"]),
            "",
            f"Gini of per-capita benefits: "
            f"{float(summary.get('gini_per_capita_benefit', 0)):.3f}. "
            f"Most benefiting place: {summary.get('most_benefiting_place')}; least: "
            f"{summary.get('least_benefiting_place')}."]


def _carbon_markdown(result: dict) -> list[str]:
    """Carbon Summary Table: emissions change by period and the value scenarios."""
    carbon = result.get("carbon") or {}
    if not carbon.get("enabled"):
        return []
    pv = carbon.get("pv_m") or {}
    periods = carbon.get("by_period_tonnes") or {}
    rows = [[label, f"{float(value):,.1f}"] for label, value in periods.items()]
    metrics = [
        ["Net CO2e change (t)", f"{float(carbon.get('net_tonnes', 0)):,.1f}",
         "negative = net saving"],
        ["PV central (£m)", f"{float(pv.get('central', 0)):,.2f}", "positive = benefit"],
        ["PV low / high (£m)",
         f"{float(pv.get('low', 0)):,.2f} / {float(pv.get('high', 0)):,.2f}",
         "A3.4.1 value range"],
        ["Weighted average carbon cost (£/t)",
         f"{float(carbon.get('wacc_gbp_per_tonne') or 0):,.2f}", "PV / tonnes"],
        ["Non-carbon NPV (£m)",
         f"{float(carbon.get('non_carbon_npv_m') or 0):,.2f}", "NPV less carbon"],
        ["Price base", str(carbon.get("price_base")), "A3.4.1 rebased"],
        ["Car emissions (kg CO2e/vkm)",
         f"{float(carbon.get('emissions_kg_per_vkm', 0)):.3f}", "tailpipe"],
    ]
    return ["", "## Carbon Summary Table (TAG A3)", "",
            _md_table(rows, ["Carbon-budget period", "CO2e change (t)"]),
            "",
            _md_table(metrics, ["Metric", "Value", "Note"]),
            "",
            "Car tailpipe emissions only (non-traded); factor-cost values."]


def _risk_register_markdown(result: dict) -> list[str]:
    """Quantified cost-risk register and its P80/P90 exposure (TAG A1.2)."""
    block = result.get("risk_register") or {}
    if not block.get("items"):
        return []
    rows = [[item.get("name"), f"{float(item.get('probability', 0)) * 100:.0f}%",
             f"{float(item.get('impact_m', 0)):+.2f}",
             f"{float(item.get('expected_m', 0)):+.2f}"]
            for item in block["items"]]
    return ["", "## Cost risk register (TAG A1.2)", "",
            _md_table(rows, ["Risk", "Probability", "Impact £m", "Expected £m"]),
            "",
            f"Expected value {money(block.get('expected_m', 0))}, standard deviation "
            f"{money(block.get('std_m', 0))}, P80 {money(block.get('p80_m', 0))}, "
            f"P90 {money(block.get('p90_m', 0))} (normal approximation of the sum "
            f"of independent risks; a full FRA is in the Monte Carlo)."]


def _cost_checks_markdown(result: dict) -> list[str]:
    """TAG A1.2 Table 7 optimism-bias check and reference-class controls."""
    block = result.get("cost_checks") or {}
    if not block:
        return []
    ref = block.get("reference_class") or {}
    tag_range = block.get("tag_range_pct") or {}
    controls = block.get("recommended_controls") or []
    return ["", "## Cost estimate check (TAG A1.2)", "",
            f"Optimism-bias uplift applied: **{float(block.get('applied_pct', 0)):.0f}%**; "
            f"TAG A1.2 Table 7 recommends **{float(block.get('recommended_pct', 0)):.0f}%** "
            f"for {block.get('scheme_type')} at {str(block.get('stage', '')).upper()} "
            f"(scheme range {float(tag_range.get('low', 0)):.0f}-"
            f"{float(tag_range.get('high', 0)):.0f}%). Within the TAG range: "
            f"**{'yes' if block.get('within_tag_range') else 'no'}**.",
            "",
            f"Flyvbjerg reference class `{ref.get('transport_mode')}`: top failure mode "
            f"`{ref.get('top_failure_mode')}`, overall risk {ref.get('overall_risk')}.",
            "",
            "Recommended validation controls:",
            *[f"- {control}" for control in controls]]


def _evaluation_markdown(result: dict) -> list[str]:
    """TAG E1 evaluation plan: indicators, recommended design and reports."""
    plan = result.get("evaluation") or {}
    if not plan:
        return []
    design = plan.get("design") or {}

    def cell(value) -> str:
        return "" if value is None else str(value)

    rows = [[cell(row.get("id")), cell(row.get("indicator")), cell(row.get("unit")),
             cell(row.get("baseline")), cell(row.get("target")), cell(row.get("frequency"))]
            for row in plan.get("indicators") or []]
    milestones = ", ".join(f"{m.get('report')} ({m.get('when')})"
                           for m in plan.get("milestones") or [])
    return ["", "## Monitoring and evaluation (TAG E1)", "",
            f"Recommended design: **{design.get('recommended')}**. "
            f"{design.get('rationale', '')}",
            "",
            _md_table(rows, ["ID", "Indicator", "Unit", "Baseline", "Target", "Frequency"]),
            "",
            f"Reports: {milestones}."]


def _discount_phrase(meta: dict | None) -> str:
    """Human phrase for the discount segments, e.g. '3% for years 1-30 and 2.5% for years 31-60'."""
    segments = ((meta or {}).get("discount") or {}).get("segments") or []
    if not segments:
        return "the scenario's discount schedule"
    parts, start = [], 1
    for end, rate in segments:
        parts.append(f"{rate * 100:g}% for years {start}-{int(end)}")
        start = int(end) + 1
    return " and ".join(parts)


def _md_table(rows: list[list], header: list[str]) -> str:
    out = ["| " + " | ".join(header) + " |",
           "| " + " | ".join(":---" for _ in header) + " |"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in r) + " |")
    return "\n".join(out)


def _curriculum_markdown(result: dict) -> list[str]:
    """CIVE70120 curriculum section: methods, assignment, CV, MCDA, futures,
    stakeholders and the DfT Five Cases mapping."""
    lines = ["", "## Methods", ""]
    cur = result.get("curriculum") or {}
    tables = result.get("tables") or {}
    method = cur.get("accessibility_method") or (tables.get("accessibility") or {}).get(
        "method") or "hansen"
    acc = cur.get("accessibility") or {}
    if acc and not acc.get("error"):
        lines.append(f"**Accessibility method:** {method} - base {acc.get('base_mean')}, "
                     f"scheme {acc.get('scheme_mean')}, change "
                     f"{(acc.get('change_pct') or 0):+.2f}% (Hansen remains the headline KPI).")
    else:
        lines.append(f"**Accessibility method:** {method} (Hansen headline KPI). "
                     + (f"Method note: {acc.get('error')}" if acc.get("error") else ""))
    det = cur.get("deterrence") or {}
    if det:
        lines.append(f"**Gravity deterrence:** {det.get('kind')} "
                     f"(destination beta {det.get('beta')}).")
    category = cur.get("category_analysis") or {}
    if category:
        lines += ["", "**Category analysis:** " + "; ".join(
            f"{p}: telework {d.get('telework_share', 0):.0%}, "
            f"{d.get('virtual_trips', 0):,.0f} virtual trips"
            for p, d in category.items() if d)]
    abm = cur.get("abm_demand") or {}
    if abm and not abm.get("error"):
        agreement = abm.get("gravity_agreement") or {}
        lines += ["", f"**Agent-based demand engine:** {abm.get('households', 0):,} households, "
                      f"{abm.get('tours', 0):,} commute tours; agreement with the gravity "
                      f"demand r = {agreement.get('correlation', 0):.3f} "
                      f"(total ratio {agreement.get('total_ratio', 0):.3f})."]

    future = result.get("future_mobility") or {}
    if future:
        lines += ["", f"### Future mobility - {future.get('perspective', 'Predict & Provide')}", "",
                  _md_table([[f] + [future["matrix"][f].get(dim, "") for dim in future["dimensions"]]
                             for f in future["futures"]],
                            ["Future"] + list(future["dimensions"])),
                  "", f"Selected future for this appraisal: **{future.get('selected')}**."]

    assignment = result.get("assignment") or {}
    if assignment.get("ue") and assignment.get("so"):
        ue, so = assignment["ue"], assignment["so"]
        poa = assignment.get("price_of_anarchy") or {}
        lines += ["", "### Assignment (WP1 / WP2)", "",
                  _md_table([
                      ["WP1 User Equilibrium", f"{(ue.get('total_time') or 0):,.1f}",
                       f"{(ue.get('gap') or 0):.2e}", str(ue.get("iterations")),
                       str(ue.get("converged"))],
                      ["WP2 System Optimal", f"{(so.get('total_time') or 0):,.1f}",
                       f"{(so.get('gap') or 0):.2e}", str(so.get("iterations")),
                       str(so.get("converged"))],
                  ], ["Objective", "Total time (veh-min)", "Gap", "Iterations", "Converged"]),
                  "", f"Price of Anarchy: **{(poa.get('poa') or 0):.4f}** "
                      f"(efficiency loss {(poa.get('efficiency_loss_pct') or 0):.2f}%)."
                      + (" Not converged within the iteration cap: "
                         + ", ".join(name for name, res in (("WP1", ue), ("WP2", so))
                                     if not res.get("converged")) + "."
                         if not (ue.get("converged") and so.get("converged")) else "")]
    elif assignment.get("error"):
        lines += ["", f"**Assignment:** unavailable - {assignment['error']}"]

    cv = result.get("cv") or {}
    if cv:
        decl = cv.get("declining_elasticity") or {}
        lines += ["", "### Welfare: exact log-sum CV vs Rule of a Half", "",
                  _md_table([[p, f"{(v.get('cv') or 0):,.1f}",
                              f"{(v.get('rule_of_half') or 0):,.1f}",
                              f"{(v.get('divergence_pct') or 0):+.1f}%",
                              "yes" if v.get("flag") else "no"]
                             for p, v in (cv.get("by_purpose") or {}).items()],
                            ["Purpose", "CV", "Rule of Half", "Divergence", "Flag"]),
                  "", f"Total CV {(cv.get('cv_m_pv') or 0):,.1f} GBP m PV vs Rule of Half "
                      f"{(cv.get('rule_of_half_m_pv') or 0):,.1f} GBP m PV "
                      f"({(cv.get('divergence_pct') or 0):+.1f}%). Declining elasticity: "
                      f"{'on' if decl.get('enabled') else 'off'}."]

    emdss = result.get("emdss") or {}
    mcda = emdss.get("mcda") or {}
    if mcda:
        basic, expert = mcda.get("basic") or {}, mcda.get("expert") or {}
        lines += ["", f"### MCDA ({mcda.get('mode')} mode selected)", ""]
        if basic.get("scores"):
            lines += [_md_table([[a, f"{s:.4f}"] for a, s in basic["scores"].items()],
                                ["Alternative", "SMARTER score"]), ""]
        if expert.get("scores"):
            lines += [_md_table([[a, f"{s:.4f}"] for a, s in expert["scores"].items()],
                                ["Alternative", "AHP eigenvector score"]), ""]
        cons = expert.get("consistency") or {}
        if cons:
            lines.append(f"AHP consistency ratio: {(cons.get('consistency_ratio') or 0):.4f} "
                         f"({'acceptable' if cons.get('consistent') else 'inconsistent'}).")
    fra = emdss.get("fra") or {}
    if fra:
        lines += ["", "### FRA Monte Carlo CDF", "",
                  f"P(BCR>1) = **{(fra.get('prob_bcr_gt_1') or 0) * 100:.1f}%**, "
                  f"P(BCR>2) = **{(fra.get('prob_bcr_gt_2') or 0) * 100:.1f}%**, "
                  f"P5/P50/P95 = {fra.get('p5')} / {fra.get('p50')} / {fra.get('p95')}."]

    stakeholders = result.get("stakeholders") or {}
    if stakeholders:
        summary = stakeholders.get("summary") or {}
        lines += ["", "### Stakeholder alignment and mitigation", "",
                  _md_table([[r["stakeholder"], r["position_label"], r["alignment"],
                              r["mitigation"], r["five_case"], r["ast_area"]]
                             for r in stakeholders.get("rows", [])],
                            ["Stakeholder", "Position", "Alignment", "Mitigation",
                             "Five case", "AST area"]),
                  "", f"{summary.get('support', 0)} support, {summary.get('neutral', 0)} neutral, "
                      f"{summary.get('oppose', 0)} oppose; alignment score "
                      f"{summary.get('alignment_score', 0):+d}. Priority: "
                      f"{', '.join(summary.get('priority', [])) or 'none'}."]

    cases = result.get("cases") or {}
    mapping = []
    for case_name in ("strategic", "economic", "commercial", "financial", "management"):
        case = cases.get(case_name) or {}
        for item in case.get("curriculum") or []:
            mapping.append([case_name.title(), item.get("assessment", ""), item.get("evidence", "")])
    if mapping:
        lines += ["", "### DfT Five Cases mapping", "",
                  _md_table(mapping, ["Case", "Assessment", "Evidence"])]
    return lines


def _healthy_streets_markdown(result: dict) -> list[str]:
    """TfL Healthy Streets junction audit: 10 Indicators, overall uplift and flags."""
    hs = result.get("healthy_streets")
    if not hs:
        return []
    s = appraisal_summary(hs)
    overall = hs.get("overall") or {}
    lines = ["", "## Healthy Streets & junction audit", "",
             f"TfL Healthy Streets Check for Designers"
             f"{' - ' + hs['source_note'] if hs.get('source_note') else ''}. "
             f"The junction moves from {s.get('existing_pct') or 0.0:.1f}% to "
             f"{s.get('proposed_pct') or 0.0:.1f}% overall "
             f"({s.get('delta_pct') or 0.0:+.1f} pp). Red-flag status: "
             f"**{s.get('red_flag_status')}**; the audit reduces walking weight by "
             f"a factor of {s.get('walk_weight_factor') or 0.0:.2f} and the interchange "
             f"penalty by {s.get('interchange_penalty_factor') or 0.0:.2f}.", "",
             _md_table([[r["name"], f"{r['existing_pct']:.1f}", f"{r['proposed_pct']:.1f}",
                         f"{r['delta_pct']:+.1f}", r["max"]]
                        for r in hs.get("indicators") or []],
                       ["Indicator", "Base %", "Proposed %", "Delta pp", "Max"]),
             "", f"Overall: **{overall.get('existing_pct', 0.0):.1f}%** base -> "
                 f"**{overall.get('proposed_pct', 0.0):.1f}%** proposed "
                 f"({overall.get('delta_pct', 0.0):+.1f} pp uplift)."]
    flags = s.get("red_flags") or []
    if flags:
        lines += ["", "**Red flags**", "",
                  *[f"- {f.get('message') or f.get('name') or f.get('metric')}"
                    for f in flags]]
    published = hs.get("published_overall") or {}
    if published:
        lines += ["", f"Published overall: {published.get('existing')}% -> "
                      f"{published.get('proposed')}% "
                      f"({published.get('change_pp'):+} pp)."]
    return lines


def _safety_markdown(result: dict) -> list[str]:
    """Safety analysis: EB before/after, near misses, casualties and STATS19."""
    block = result.get("safety") or {}
    if not block:
        return []
    lines = ["", "## Safety analysis (TAG A4.1)", ""]
    ba = block.get("before_after")
    if ba:
        lines += [f"Empirical-Bayes before/after: **{ba['reduction_pct']:+.1f}%** collision "
                  f"change, index of effectiveness {ba['index_of_effectiveness']:.3f} "
                  f"(95% CI {ba['ci95_low']:.3f}-{ba['ci95_high']:.3f}), Poisson "
                  f"p = {ba['p_value']:.3f}. Observational, not causal proof.", ""]
    nm = block.get("near_misses")
    if nm:
        lines += [f"Near misses: **{nm['near_misses']}** against **{nm['collisions']}** "
                  f"collisions"
                  + (f" (ratio {nm['near_miss_per_collision']:.2f})"
                     if nm.get("near_miss_per_collision") else "")
                  + f"; pyramid {nm['severity_pyramid']}.", ""]
    nm_ba = block.get("near_miss_before_after")
    if nm_ba:
        lines += [f"Near-miss rate ratio {nm_ba['rate_ratio']:.3f} "
                  f"({nm_ba['change_pct']:+.1f}%, p = {nm_ba['p_value']:.3f}).", ""]
    cr = block.get("casualty_risk")
    if cr:
        overall = cr.get("overall") or {}
        lines += [f"Casualties: {overall.get('casualties')} ({overall.get('ksi')} KSI); "
                  f"KSI Gini across groups {cr.get('ksi_gini', 0):.3f}."]
        rows = [[group, str(row.get("casualties")), str(row.get("ksi")),
                 f"{float(row.get('risk_ratio') or 0):.2f}",
                 f"{float(row.get('ksi_share') or 0) * 100:.1f}%"]
                for group, row in (cr.get("groups") or {}).items()]
        lines += ["", _md_table(rows, ["Group", "Casualties", "KSI", "Risk ratio",
                                       "KSI share"])]
    stats19 = block.get("stats19")
    if stats19:
        lines += ["", f"STATS19 collision {stats19.get('date')}: "
                      f"{stats19.get('severity')} severity, {stats19.get('n_vehicles')} "
                      f"vehicle(s), {stats19.get('n_casualties')} casualt(ies), "
                      f"{stats19.get('ksi_casualties')} KSI."]
    return lines


def _cycle_markdown(result: dict) -> list[str]:
    """WebTAG A5.1 cycling appraisal: shares, cycle-km, health, safety and externality."""
    cyc = result.get("cycle") or {}
    if not cyc.get("enabled"):
        return []
    km = cyc.get("km") or {}
    ext = cyc.get("zero_tailpipe_externality_m") or {}
    return ["", "## Cycling appraisal (WebTAG A5.1)", "",
            _md_table([
                ["Cycle mode share (base -> scheme)",
                 f"{cyc.get('share_base', 0.0):.1%} -> {cyc.get('share_scheme', 0.0):.1%}"],
                ["Cycle-km per day (base / scheme / change)",
                 f"{km.get('base_daily', 0):,.0f} / {km.get('scheme_daily', 0):,.0f} / "
                 f"{km.get('change_daily', 0):+,.0f}"],
                ["Segregated share of scheme cycle-km", f"{km.get('segregated_share', 0.0):.1%}"],
                ["Physical-activity health benefit (£m PV)", f"{cyc.get('health_benefit_m', 0.0):,.3f}"],
                ["Casualty safety benefit (£m PV)", f"{cyc.get('safety_benefit_m', 0.0):,.3f}"],
                ["Zero-tailpipe externality savings (£m PV)", f"{ext.get('total', 0.0):,.3f}"],
            ], ["A5.1 line item", "Value"]),
            "", "Health and safety enter the BCR/NPV; the externality savings are the "
                "cycle-attributed share of the car-km externality already in the AMCB."]


def render_report_markdown(result: dict, run: dict) -> str:
    meta, k, ap = result["meta"], result["kpis"], run["appraisal"]
    sc = run["scenario"]
    lines = [
        f"# {meta['name']} - Appraisal Report",
        "",
        f"**ImperialTAG / WebTAG Five Cases appraisal**  ",
        f"Imperial College London  ",
        f"Generated {meta['generated_at']} · Price base {meta['price_base']} · "
        f"{meta['horizon_years']}-year appraisal period",
        "",
        "## Executive summary",
        "",
        f"{sc.get('description', '')}",
        "",
        f"- **Benefit-Cost Ratio:** {k['bcr']:.2f} ({k['vfm_rating']} value for money)",
        f"- **Net present value:** {money(k['npv_m'])}",
        f"- **Present value benefits / costs:** {money(k['benefits_m'])} / {money(k['costs_m'])}",
        f"- **User benefits:** {money(k['user_benefits_m'])}",
        f"- **Daily trips in the scheme case:** {k['trips_scheme_daily']:,.0f}",
        f"- **Daily car vehicle-km change:** {k['car_vkm_change_daily']:+,.0f}",
        f"- **Average accessibility change:** {k['accessibility_change_pct']:+.2f}%",
        f"- **Probability BCR > 1 (Monte Carlo):** {k['monte_carlo_p_bcr_gt_1'] * 100:.1f}%",
        "",
        "## Value for Money",
        "",
        _vfm_markdown(result.get("vfm")),
        "",
        "## Five Cases",
        "",
        "### Strategic case",
        f"{result['cases']['strategic']['summary']}",
        "",
        f"**Problem.** {result['cases']['strategic']['problem']}",
        "",
        "**Objectives.**",
        *[f"- {o}" for o in result['cases']['strategic']['objectives']],
        "",
        "**Options.**",
        *[f"- {o}" for o in result['cases']['strategic']['options']],
        "",
        "### Economic case",
        f"{result['cases']['economic']['summary']}",
        "",
        "### Commercial case",
        f"{result['cases']['commercial']['summary']}",
        "",
        "### Financial case",
        f"{result['cases']['financial']['summary']}",
        "",
        "### Management case",
        f"{result['cases']['management']['summary']}",
        "",
        "**Risks.**",
        *[f"- {r}" for r in result['cases']['management']['risks']],
        "",
        "## Appraisal Summary Table",
        "",
        _md_table(result["ast"]["rows"], result["ast"]["columns"]),
        "",
        "## Transport Economic Efficiency",
        "",
        _md_table([[r["line_item"], money(r["business"]), money(r["commuter"]),
                    money(r["leisure"]), money(r["total"])] for r in result["tee"]["rows"]]
                  + [["**Total**", money(result['tee']['total']['business']),
                      money(result['tee']['total']['commuter']),
                      money(result['tee']['total']['leisure']),
                      money(result['tee']['total']['total'])]],
                  result["tee"]["columns"]),
        "",
        "## Public Accounts",
        "",
        _md_table([[r["account"], money(r["capex"]), money(r["opex"]),
                    money(r["fare_revenue"]), money(r["grant"]), money(r["total"])]
                   for r in result["public_accounts"]["rows"]],
                  result["public_accounts"]["columns"]),
        "",
        "## Analysis of Monetised Costs and Benefits (AMCB)",
        "",
        _md_table([[r["category"], r["type"], money(r["value_m"])] for r in result["amcb"]["rows"]],
                  ["Category", "Type", "Value (£m PV)"]),
        "",
        f"**PV benefits:** {money(result['amcb']['benefits_m'])} · "
        f"**PV costs:** {money(result['amcb']['costs_m'])} · "
        f"**NPV:** {money(result['amcb']['npv_m'])} · **BCR:** {result['amcb']['bcr']}",
        *_risk_register_markdown(result),
        *_cost_checks_markdown(result),
        "",
        "## Social and Distributional Impacts (7-point matrix)",
        "",
        _md_table([[g] + [f"{s:+d}" for s in row]
                   for g, row in zip(result["sdi"]["groups"], result["sdi"]["matrix"])],
                  ["Group"] + result["sdi"]["impacts"]),
        "",
        "Scale: -3 large adverse ... 0 neutral ... +3 large beneficial.",
    ]
    lines += _sdi_groups_markdown(result)
    lines += _place_based_markdown(result)
    lines += _carbon_markdown(result)
    lines += _evaluation_markdown(result)
    flags = result["sdi"].get("equity_flags", [])
    if flags:
        lines += ["", "### Severance flags", "",
                  _md_table([[f["zone"], f["name"], f["severity"], f"{f['change_pct']:+.1f}%",
                              f["reason"]] for f in flags],
                            ["Zone", "Name", "Severity", "Access change", "Reason"])]
    lines += _healthy_streets_markdown(result)
    lines += _safety_markdown(result)
    lines += _cycle_markdown(result)
    lines += _curriculum_markdown(result)
    lines += [
        "",
        "## Sensitivity",
        "",
        _md_table([[t["parameter"], t["range"], f"{t['low_bcr']:.3f}", f"{t['high_bcr']:.3f}",
                    f"{t['swing']:.3f}"] for t in result["tornado"]],
                  ["Parameter", "Range", "Low BCR", "High BCR", "Swing"]),
        "",
        f"Monte Carlo ({result['monte_carlo']['draws']} draws, seed "
        f"{result['monte_carlo']['seed']}): mean BCR {result['monte_carlo']['mean_bcr']:.3f}, "
        f"P5 {result['monte_carlo']['p5']:.3f}, P50 {result['monte_carlo']['p50']:.3f}, "
        f"P95 {result['monte_carlo']['p95']:.3f}, "
        f"P(BCR>1) = {result['monte_carlo']['prob_bcr_gt_1'] * 100:.1f}%.",
        "",
        "## Method",
        "",
        "Demand is generated with a doubly constrained gravity model and a "
        "multi-mode logit (rail, bus, car and cycle) calibrated to the scenario's "
        "mode targets. "
        "Scheme impacts use the WebTAG M2.1 incremental logit. User benefits use "
        "the Rule of a Half on the change in generalised cost. Values of time are "
        "Business £35/h, Commute £7/h and Leisure £7/h. Benefits and costs are "
        f"discounted at {_discount_phrase(result.get('meta'))}, per the HM "
        "Treasury Green Book. Externalities cover greenhouse gases, air quality, "
        "noise, congestion and accidents.",
        "",
        "## Data and limitations",
        "",
        "The appraisal is strategic and uses the cached UK evidence base "
        "(local authority, MSOA and LSOA boundaries; Census-calibrated population and "
        "employment; IMD; NaPTAN stops; OSM-derived network graphs where "
        "available). Where a live source was unavailable the cache manifest "
        "records a deterministic calibrated fallback. Land-use growth "
        "externalities are attributed separately from the scheme's mode-shift "
        "effect. Results should be used for comparative policy appraisal, not "
        "for scheme business-case sign-off.",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Minimal Markdown -> HTML (headings, lists, tables, bold, paragraphs)
# ---------------------------------------------------------------------------
def _inline_md(text: str) -> str:
    out = html.escape(text)
    out = out.replace("**", "\x00")
    parts = out.split("\x00")
    out = "".join(p if i % 2 == 0 else f"<strong>{p}</strong>" for i, p in enumerate(parts))
    return out


def markdown_to_html(md: str) -> str:
    lines = md.splitlines()
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("### "):
            out.append(f"<h3>{_inline_md(line[4:])}</h3>")
        elif line.startswith("## "):
            out.append(f"<h2>{_inline_md(line[3:])}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{_inline_md(line[2:])}</h1>")
        elif line.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{_inline_md(lines[i][2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
            continue
        elif line.startswith("| "):
            table = []
            while i < len(lines) and lines[i].startswith("|"):
                table.append(lines[i])
                i += 1
            out.append(_html_table(table))
            continue
        else:
            out.append(f"<p>{_inline_md(line)}</p>")
        i += 1
    return "\n".join(out)


def _html_table(rows: list[str]) -> str:
    def cells(row):
        return [c.strip().replace("\\|", "|")
                for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]
    header = cells(rows[0])
    body = [cells(r) for r in rows[2:]] if len(rows) > 1 else []
    thead = "".join(f"<th>{_inline_md(c)}</th>" for c in header)
    tbody = "".join("<tr>" + "".join(f"<td>{_inline_md(c)}</td>" for c in r) + "</tr>" for r in body)
    return f"<table><thead><tr>{thead}</tr></thead><tbody>{tbody}</tbody></table>"


REPORT_CSS = """
:root { --blue:#0000CD; --navy:#000080; --cream:#FBF7DC; --grey:#F5F5F5;
        --charcoal:#232333; --slate:#708090; }
* { box-sizing:border-box; }
body { margin:0; padding:48px 24px; background:#fff; color:var(--charcoal);
       font-family:'Imperial Sans Text', Arial, Helvetica, sans-serif; line-height:1.5; }
main { max-width:980px; margin:0 auto; }
h1 { font-family:'Imperial Sans Display', Arial, sans-serif; font-size:2.4rem;
     line-height:1.15; color:var(--navy); border-bottom:4px solid var(--blue);
     padding-bottom:16px; margin-bottom:32px; }
h2 { font-family:'Imperial Sans Display', Arial, sans-serif; font-size:1.5rem;
     color:var(--blue); margin-top:40px; border-bottom:1px solid var(--grey);
     padding-bottom:8px; }
h3 { font-size:1.15rem; color:var(--navy); margin-top:28px; }
p, li { font-size:0.95rem; }
ul { padding-left:20px; } li::marker { color:var(--blue); }
table { width:100%; border-collapse:collapse; margin:16px 0 24px;
        font-size:0.82rem; font-variant-numeric:tabular-nums; }
thead th { background:var(--navy); color:#fff; text-align:left; padding:8px 10px;
           font-weight:600; letter-spacing:0.03em; }
tbody td { padding:7px 10px; border-bottom:1px solid rgba(112,128,144,0.25); }
tbody tr:nth-child(even) { background:var(--grey); }
strong { color:var(--navy); }
@media print { body { padding:0; } h1 { font-size:2rem; } }
"""


def report_html(result: dict) -> str:
    body = markdown_to_html(result["report_markdown"])
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{html.escape(result['meta']['name'])} - ImperialTAG report</title>"
            f"<style>{REPORT_CSS}</style></head><body><main>{body}</main></body></html>")


# ---------------------------------------------------------------------------
# Charts (matplotlib, Imperial theme)
# ---------------------------------------------------------------------------
def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Imperial Sans Text", "Arial", "Helvetica", "DejaVu Sans"],
        "text.color": IMPERIAL_CHARCOAL, "axes.labelcolor": IMPERIAL_CHARCOAL,
        "axes.edgecolor": IMPERIAL_SLATE, "axes.linewidth": 0.8,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#E6E6E6",
        "grid.linewidth": 0.8, "figure.facecolor": "white", "axes.facecolor": "white",
    })
    return plt


def chart_tornado(tornado_rows: list[dict], base_bcr: float, out_stem: Path) -> list[Path]:
    plt = _mpl()
    rows = list(reversed(tornado_rows))
    fig, ax = plt.subplots(figsize=(9, 0.55 * len(rows) + 1.6), dpi=200)
    for i, r in enumerate(rows):
        lo, hi = r["low_bcr"], r["high_bcr"]
        left, right = min(lo, hi), max(lo, hi)
        ax.barh(i, base_bcr - left, left=left, color=IMPERIAL_PALETTE[3], height=0.6)
        ax.barh(i, right - base_bcr, left=base_bcr, color=IMPERIAL_BLUE, height=0.6)
        ax.text(left, i, f" {left:.2f}", va="center", ha="right", fontsize=8, color=IMPERIAL_CHARCOAL)
        ax.text(right, i, f"{right:.2f} ", va="center", ha="left", fontsize=8, color=IMPERIAL_CHARCOAL)
    ax.axvline(base_bcr, color=IMPERIAL_NAVY, linewidth=1.4, linestyle="--")
    ax.axvline(1.0, color=IMPERIAL_SLATE, linewidth=1.0)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r["parameter"] for r in rows], fontsize=9)
    ax.set_xlabel("Benefit-Cost Ratio", fontsize=10)
    ax.set_title(f"Tornado sensitivity - base BCR {base_bcr:.2f}",
                 fontsize=12, fontweight="semibold", color=IMPERIAL_NAVY, loc="left")
    ax.grid(axis="x", color="#E6E6E6")
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    paths = []
    for ext in ("png", "svg"):
        p = out_stem.with_suffix(f".{ext}")
        fig.savefig(p, bbox_inches="tight")
        if ext == "svg":
            _strip_svg_metadata(p)
        paths.append(p)
    plt.close(fig)
    return paths


def chart_monte_carlo(mc: dict, out_stem: Path) -> list[Path]:
    plt = _mpl()
    fig, ax = plt.subplots(figsize=(9, 4.6), dpi=200)
    bins = np.array(mc["histogram"]["bins"])
    counts = np.array(mc["histogram"]["counts"])
    centers = (bins[:-1] + bins[1:]) / 2
    ax.bar(centers, counts, width=(bins[1] - bins[0]) * 0.92, color=IMPERIAL_BLUE, alpha=0.6)
    for key, style, color in (("p5", ":", IMPERIAL_NAVY), ("p50", "--", IMPERIAL_NAVY),
                             ("p95", ":", IMPERIAL_NAVY)):
        ax.axvline(mc[key], color=color, linestyle=style, linewidth=1.2,
                   label=f"{key.upper()} {mc[key]:.2f}")
    ax.axvline(mc["mean_bcr"], color=IMPERIAL_PALETTE[1], linewidth=1.6,
               label=f"Mean {mc['mean_bcr']:.2f}")
    ax.axvline(1.0, color=IMPERIAL_SLATE, linewidth=1.0, label="BCR = 1")
    ax.set_xlabel("Benefit-Cost Ratio", fontsize=10)
    ax.set_ylabel("Draws", fontsize=10)
    ax.set_title(f"Monte Carlo distribution - {mc['draws']:,} draws, "
                 f"P(BCR>1) = {mc['prob_bcr_gt_1'] * 100:.0f}%",
                 fontsize=12, fontweight="semibold", color=IMPERIAL_NAVY, loc="left")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    paths = []
    for ext in ("png", "svg"):
        p = out_stem.with_suffix(f".{ext}")
        fig.savefig(p, bbox_inches="tight")
        if ext == "svg":
            _strip_svg_metadata(p)
        paths.append(p)
    plt.close(fig)
    return paths


def _polygon_rings(geometry: dict):
    if not geometry:
        return []
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"][0]]
    if geometry["type"] == "MultiPolygon":
        return [poly[0] for poly in geometry["coordinates"]]
    return []


def _strip_svg_metadata(path: Path) -> None:
    """Remove the RDF metadata block so exported SVG has no external URLs."""
    text = path.read_text(encoding="utf-8", errors="replace")
    text = re.sub(r"<metadata>.*?</metadata>", "", text, flags=re.S)
    path.write_text(text, encoding="utf-8")


def chart_map(result: dict, run: dict, out_stem: Path) -> list[Path]:
    """Choropleth of zone benefits by borough over a cached XYZ basemap."""
    plt = _mpl()
    from matplotlib.patches import Polygon as MplPolygon
    from matplotlib.collections import PatchCollection
    import matplotlib.colors as mcolors

    from .data_pipeline import (choose_tile_zoom, load_dataset, mercator_y,
                                tile_lonlat, tile_path, tiles_for_bbox)

    zones = result["map"]["zones"]
    stations = result["map"]["stations"]
    corridors = result["map"]["corridors"]
    coords = {s["id"]: (s["lon"], s["lat"]) for s in stations}
    by_borough: dict[str, float] = {}
    for z in zones:
        b = z.get("borough") or z["name"]
        by_borough[b] = by_borough.get(b, 0.0) + z["benefit_m"]

    boroughs = None
    try:
        boroughs = load_dataset("boroughs")
    except Exception:
        boroughs = None

    fig, ax = plt.subplots(figsize=(10, 7), dpi=200)
    xs = [float(z["lon"]) for z in zones] + [float(s["lon"]) for s in stations]
    ys = [float(z["lat"]) for z in zones] + [float(s["lat"]) for s in stations]
    bbox = (min(xs), min(ys), max(xs), max(ys))

    # Basemap tiles underneath everything (skipped silently if not cached).
    try:
        zoom = choose_tile_zoom(bbox, max_tiles=48)
        for x, y in tiles_for_bbox(bbox, zoom):
            path = tile_path(zoom, x, y)
            if not path.exists():
                continue
            img = plt.imread(path)
            lon0, lat0, lon1, lat1 = tile_lonlat(zoom, x, y)
            ax.imshow(img, extent=(lon0, lon1, mercator_y(lat0), mercator_y(lat1)),
                      origin="upper", interpolation="bilinear", zorder=0)
    except Exception:
        pass

    values = list(by_borough.values()) or [0.0]
    lo, hi = min(values), max(values)
    if lo < 0.0 < hi:  # keep zero centred when benefits and losses mix
        hi = max(abs(lo), hi)
        lo = -hi
    norm = mcolors.Normalize(vmin=lo, vmax=hi if hi > lo else lo + 1e-6)
    cmap = mcolors.LinearSegmentedColormap.from_list(
        "imperial_seq", [IMPERIAL_GREY, "#7B68EE", IMPERIAL_BLUE])
    drew_poly = False
    if boroughs:
        patches, colors = [], []
        for feat in boroughs.get("features", []):
            name = (feat.get("properties") or {}).get("name", "")
            if name not in by_borough:
                continue
            for ring in _polygon_rings(feat.get("geometry")):
                patches.append(MplPolygon([(lon, mercator_y(lat)) for lon, lat in ring],
                                          closed=True))
                colors.append(by_borough[name])
        if patches:
            pc = PatchCollection(patches, cmap=cmap, norm=norm, edgecolor="white",
                                 linewidth=0.4, alpha=0.55, zorder=2)
            pc.set_array(np.array(colors))
            ax.add_collection(pc)
            fig.colorbar(pc, ax=ax, shrink=0.55, label="Zone user benefit (£m PV)")
            drew_poly = True
    if not drew_poly:
        ax.scatter([z["lon"] for z in zones], [mercator_y(z["lat"]) for z in zones],
                   c=[z["benefit_m"] for z in zones],
                   s=[max(20, z["population"] / 1500) for z in zones], cmap=cmap,
                   norm=norm, edgecolor=IMPERIAL_NAVY, linewidth=0.6, alpha=0.75, zorder=2)
        fig.colorbar(ax.collections[-1], ax=ax, shrink=0.55, label="Zone user benefit (£m PV)")

    for corridor in corridors:
        if not corridor["in_scheme"]:
            continue
        color = {"rail": IMPERIAL_BLUE, "bus": IMPERIAL_PALETTE[1],
                 "cycle": IMPERIAL_CYCLE_GREEN}.get(corridor["mode"], IMPERIAL_SLATE)
        pts = [coords[s] for s in corridor["path"] if s in coords]
        if len(pts) > 1:
            ax.plot([p[0] for p in pts], [mercator_y(p[1]) for p in pts], color=color,
                    linewidth=2.6 if corridor["mode"] == "rail" else 1.8, alpha=0.95,
                    zorder=5, label=corridor["service"])
    for st in stations:
        color = IMPERIAL_BLUE if "rail" in st["modes"] else IMPERIAL_PALETTE[1]
        ax.scatter([st["lon"]], [mercator_y(st["lat"])], s=22, facecolor="white",
                   edgecolor=color, linewidth=1.4, zorder=6)
    # Frame the study area in Web Mercator space.
    ymerc = [mercator_y(v) for v in ys]
    padx = max(0.015, (max(xs) - min(xs)) * 0.04)
    pady = max(mercator_y(max(ys) + 0.01) - mercator_y(max(ys)),
               (max(ymerc) - min(ymerc)) * 0.04)
    ax.set_xlim(min(xs) - padx, max(xs) + padx)
    ax.set_ylim(min(ymerc) - pady, max(ymerc) + pady)
    ax.set_aspect("equal")
    ax.set_xlabel("Longitude", fontsize=9)
    ax.set_ylabel("Latitude (Web Mercator)", fontsize=9)
    ax.grid(color="#E6E6E6", linewidth=0.5)
    ax.set_title(f"Accessibility and user benefit - {result['meta']['name']}",
                 fontsize=12, fontweight="semibold", color=IMPERIAL_NAVY, loc="left")
    handles, labels = ax.get_legend_handles_labels()
    seen, h2, l2 = set(), [], []
    for h, lab in zip(handles, labels):
        if lab not in seen:
            seen.add(lab); h2.append(h); l2.append(lab)
    if l2:
        ax.legend(h2, l2, loc="upper left", fontsize=7, frameon=True)
    fig.tight_layout()
    paths = []
    for ext in ("png", "svg"):
        p = out_stem.with_suffix(f".{ext}")
        fig.savefig(p, bbox_inches="tight")
        if ext == "svg":
            _strip_svg_metadata(p)
        paths.append(p)
    plt.close(fig)
    return paths


# ---------------------------------------------------------------------------
# Output files
# ---------------------------------------------------------------------------
def _write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fieldnames = fieldnames or list(rows[0].keys())
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _write_text(path: Path, text: str) -> None:
    """Write via a temp file + replace so a concurrent reader never sees half a file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_outputs(run: dict, result: dict, out_dir: str | Path) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ap = run["appraisal"]

    (out / "state.json").write_text(json.dumps(jsonable({
        "schema": "imperialtag.state/1",
        "scenario": {"name": run["scenario"]["name"], "slug": run["scenario"]["slug"],
                     "path": run["scenario"].get("_path", ""),
                     "assumptions": run["scenario"]["assumptions"]},
        "network": {"zones": run["map"]["zones"], "stations": run["map"]["stations"],
                    "services": run["scenario"]["services"]},
        "demand": run["demand"].summary(),
        "accessibility": run["accessibility"], "equity": run["equity"],
        "appraisal": ap,
        "healthy_streets": run.get("healthy_streets"),
    }), indent=2), encoding="utf-8")
    (out / "appraisal.json").write_text(json.dumps(jsonable(ap), indent=2), encoding="utf-8")
    _write_text(out / "result.json", json.dumps(result, indent=2))
    (out / "ast.json").write_text(json.dumps(result["ast"], indent=2), encoding="utf-8")
    (out / "ast.md").write_text(_md_table(result["ast"]["rows"], result["ast"]["columns"]) + "\n",
                               encoding="utf-8")
    _write_csv(out / "tee.csv", result["tee"]["rows"])
    _write_csv(out / "public_accounts.csv", result["public_accounts"]["rows"])
    _write_csv(out / "amcb.csv", result["amcb"]["rows"])
    _write_csv(out / "sdi.csv",
               [dict(group=g, **{imp: s for imp, s in zip(result["sdi"]["impacts"], row)})
                for g, row in zip(result["sdi"]["groups"], result["sdi"]["matrix"])])
    _write_csv(out / "sensitivity.csv", result["tornado"])
    _write_csv(out / "annual.csv", ap["annual"])
    _write_csv(out / "monte_carlo_summary.csv", [{
        "draws": result["monte_carlo"]["draws"], "mean_bcr": result["monte_carlo"]["mean_bcr"],
        "p5": result["monte_carlo"]["p5"], "p50": result["monte_carlo"]["p50"],
        "p95": result["monte_carlo"]["p95"],
        "prob_bcr_gt_1": result["monte_carlo"]["prob_bcr_gt_1"]}])
    (out / "report.md").write_text(result["report_markdown"], encoding="utf-8")
    (out / "report.html").write_text(report_html(result), encoding="utf-8")

    files = ["state.json", "appraisal.json", "result.json", "ast.json", "ast.md",
             "tee.csv", "public_accounts.csv", "amcb.csv", "sdi.csv", "sensitivity.csv",
             "annual.csv", "monte_carlo_summary.csv", "report.md", "report.html"]
    chart_files = []
    try:
        chart_files += chart_tornado(ap["tornado"], ap["npv"]["bcr"], out / "tornado")
        chart_files += chart_monte_carlo(ap["monte_carlo"], out / "monte_carlo")
        chart_files += chart_map(result, run, out / "map")
    except Exception as exc:  # charts must never lose the numerical outputs
        (out / "chart_error.txt").write_text(f"{type(exc).__name__}: {exc}\n", encoding="utf-8")
        files.append("chart_error.txt")
    files += [p.name for p in chart_files]
    return {"out_dir": str(out), "files": files}
