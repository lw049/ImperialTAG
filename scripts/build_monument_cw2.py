#!/usr/bin/env python3
"""Build the Group 4 Monument Junction CW2 consultant pack and 6-slide deck.

Usage
-----
    python scripts/build_monument_cw2.py
    python scripts/build_monument_cw2.py --out-dir outputs/monument-junction

Writes ``CW2_CONSULTANT_PACK.md`` and ``Group4_Monument_Junction_6min.pptx``.
It reads the two appraisal runs (``outputs/monument-junction`` and
``outputs/monument-junction-mitigated``) plus the scenario JSON for context.
ImperialTAG is a strategic sketch model, so every number is labelled
indicative.  The deck is native python-pptx text, tables and images (editable).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from pptx.enum.text import MSO_ANCHOR, PP_ALIGN  # noqa: E402
from pptx.util import Inches  # noqa: E402

from build_deck import (  # noqa: E402
    BLUE, BLUE_TINT, CHARCOAL, CREAM, CRIMSON, DARK_GREEN, GREY_TINT, KHAKI,
    LIGHT_GREY, LOGO, MAGENTA, MX, NAVY, RED_TINT, RIGHT, SLATE, TEAL, TODAY,
    WHITE, VFM_STYLE, add_image, add_table, bullets, chip, footer, header, kpi,
    money, new_slide, pct, rect, rich, section_label, text, thousands,
)

OPTIONS = (
    ("opt1", "Option 1 (TfL)", "monument-junction",
     ROOT / "scenarios" / "monument_junction.json",
     ROOT / "outputs" / "monument-junction"),
    ("opt2", "Option 2 (mitigated)", "monument-junction-mitigated",
     ROOT / "scenarios" / "monument_junction_mitigated.json",
     ROOT / "outputs" / "monument-junction-mitigated"),
)
TEAM = ["Lucas", "Haoyang", "Jingyi", "Jiani", "Minzhen", "Xuan"]
DECK_NAME = "Group4_Monument_Junction_6min.pptx"
PACK_NAME = "CW2_CONSULTANT_PACK.md"


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def _read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_option(label: str, slug: str, scenario_path: Path, run_dir: Path) -> dict:
    """Load one option's scenario plus its ImperialTAG run artefacts."""
    scenario = _read_json(scenario_path)
    run_dir = Path(run_dir)
    state = _read_json(run_dir / "state.json")
    result = _read_json(run_dir / "result.json")
    return {
        "label": label, "slug": slug, "scenario": scenario, "state": state,
        "result": result, "run_dir": run_dir, "context": scenario.get("context", {}),
        "kpis": result["kpis"], "mc": result["monte_carlo"],
        "npv": state["appraisal"]["npv"], "vfm": state["appraisal"]["vfm"],
        "access": state["accessibility"], "appraisal": state["appraisal"],
    }


def load_options(scenario_dir: Path | None = None, run_dirs: dict | None = None) -> dict:
    scenario_dir = Path(scenario_dir or ROOT / "scenarios")
    out = {}
    for key, label, slug, scenario_path, run_dir in OPTIONS:
        out[key] = load_option(
            label, slug, scenario_dir / scenario_path.name,
            (run_dirs or {}).get(key, run_dir))
    return out


# --------------------------------------------------------------------------- #
# Shared narrative
# --------------------------------------------------------------------------- #
STAKEHOLDERS = [
    ("Commuters", "Faster, safer junction; bus reliability",
     "Supportive; sensitive to added bus delay", "Journey-time reporting"),
    ("Monument interchange pedestrians", "Shorter straight-across crossings, less crowding",
     "Strong support", "Co-design crossing stages"),
    ("Existing / latent cyclists", "Protected lanes, ASLs, early release",
     "Strong support; latent demand", "Cycle counts and conflict data"),
    ("Disabled / older users", "Tactile paving, kerbs, crossing time",
     "Support with design conditions", "Accessibility audit"),
    ("Bus passengers / operators", "Reliability on King William / Gracechurch",
     "Mixed: Option 1 delays; Option 2 priority", "SCOOT / iBus monitoring"),
    ("Fish St Hill freight", "Loading access to the hill",
     "Opposed to full closure", "Timed loading bays"),
    ("Taxis / emergency services", "Kerbside access and response times",
     "Mixed; exemptions needed", "ETMO review"),
    ("Monument tourists", "Wayfinding and crowding",
     "Supportive if access retained", "Legible signage"),
    ("City of London Corporation", "Highway authority, streetscape, traffic",
     "Approving authority", "ETMO process"),
    ("Eastern City BID", "Business access and deliveries",
     "Conditional support", "Freight forum"),
    ("TfL", "Network operations, buses, signal control",
     "Scheme sponsor", "SCOOT / iBus priority"),
    ("Air / noise / heritage interests", "Pollution, noise, Monument setting",
     "Support with monitoring", "Before-after monitoring"),
]

CASES = [
    ("Bank on Safety", "City of London, 2019-",
     "52% casualty drop; bus journeys about 5 minutes faster",
     ["Casualty reduction and bus gains can come together.",
      "Taxi access and ETMO amendments were the hard lessons.",
      "For Monument: pair safety gains with bus priority, not delay."]),
    ("Clapham / Union Rd & Battersea Bridge", "London, 2020-",
     "71% total collision drop; 76% cycle collision drop",
     ["Segregated cycle space is the driver of the cycle result.",
      "Junction treatments matter more than the link alone.",
      "For Monument: wand-separated lanes plus ASL/early release."]),
    ("Fendon Rd Dutch roundabout", "Cambridge, 2020",
     "+50% cycling, but collisions rose 6 -> 10 from entry speeds",
     ["Geometry alone can raise conflict at faster entries.",
      "Signal separation and 20 mph enforcement are vital.",
      "For Monument: keep the 20 mph limit enforced at crossings."]),
    ("Barcelona Superblocks", "Barcelona, 2016-",
     "Pedestrianisation + timed freight + perimeter transit",
     ["Timed freight windows keep servicing while reclaiming space.",
      "Transit is routed around, not through, the reclaimed cells.",
      "For Monument: Fish St Hill loading windows mirror this model."]),
]

MITIGATIONS = [
    ("SCOOT / iBus priority",
     "Pros: bus 8.2 -> 11.2 km/h, queue management, no kerbside loss.",
     "Cons: cycle-stage trade-off, signal complexity.",
     "City: TfL owns the signals; iBus is already on every bus."),
    ("Timed Fish St Hill loading",
     "Pros: surcharge 1.50 -> 0.50 GBP, freight kept 06-10 and 19-22.",
     "Cons: enforcement, conflict with peak pedestrian flows.",
     "City: aligns with Eastern City BID delivery patterns."),
    ("Modular kerbs + tactile paving",
     "Pros: inclusive access and reversible during the trial.",
     "Cons: cost, street clutter, maintenance.",
     "City: conservation area; City Street design guidance."),
    ("18-month ETMO trial",
     "Pros: statutory trial, data-led review, quick amendment.",
     "Cons: business uncertainty, political risk.",
     "City: City Corporation is the TMO authority, with TfL."),
]

DATA_SOURCES = [
    "STATS19 (36 months before)",
    "LTDS mode shares",
    "Stated-preference surveys",
    "VivaCity AI conflict sensors",
    "TfL iBus AVL",
    "Monument gate counts",
]


def _delta_pct(v1: float, v2: float) -> str:
    return f"{(v2 - v1) / abs(v1) * 100.0:+.1f}%" if v1 else "n/a"


# --------------------------------------------------------------------------- #
# Markdown pack
# --------------------------------------------------------------------------- #
def _md_table(header: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(header) + " |",
           "| " + " | ".join(":---" for _ in header) + " |"]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |")
    return "\n".join(out)


def _sdi_table(result: dict) -> str:
    sdi = result["sdi"]
    header = ["Group"] + list(sdi["impacts"])
    rows = [[g] + [f"{v:+d}" if v else "0" for v in row]
            for g, row in zip(sdi["groups"], sdi["matrix"])]
    return _md_table(header, rows)


def build_pack_markdown(o1: dict, o2: dict) -> str:
    c = o1["context"]
    k1, k2 = o1["kpis"], o2["kpis"]
    mc1, mc2 = o1["mc"], o2["mc"]
    s1 = o1["scenario"]
    zones, stations, services = s1["zones"], s1["stations"], s1["services"]
    byp = [st["id"] for st in stations if st.get("bypassed")]
    surcharge1 = next(z.get("car_surcharge_gbp") for z in zones
                      if z["id"] == "monument-core")
    surcharge2 = next(z.get("car_surcharge_gbp") for z in o2["scenario"]["zones"]
                      if z["id"] == "monument-core")
    speed1 = next(sv["speed_kmh"] for sv in services if sv["id"] == "bus-kw-gc-opt1")
    speed2 = next(sv["speed_kmh"] for sv in o2["scenario"]["services"]
                  if sv["id"] == "bus-kw-gc-opt2")
    base_speed = next(sv["speed_kmh"] for sv in services if sv["id"] == "bus-kw-gc-base")
    coll = c["collisions"]

    lines: list[str] = []
    add = lines.append
    add(f"# Monument Junction walking & cycling improvements")
    add("")
    add(f"**CW2 Consultant Pack - Group 4** · {c.get('programme', 'CIVE70120')} · "
        f"Imperial College London")
    add("")
    add(_md_table(["Field", "Detail"], [
        ["Client", c.get("client", "TfL")],
        ["Area", f"{c.get('area', 'Monument Junction')} (centre -0.0860, 51.5106; "
                 "bbox -0.0980, 51.5035 to -0.0740, 51.5165)"],
        ["Options", "Option 1 (TfL reference) and Option 2 (mitigated)"],
        ["Team", ", ".join(TEAM)],
        ["Date", TODAY],
        ["Model", "ImperialTAG strategic sketch appraisal (indicative only)"],
    ]))
    add("")
    add("> **Indicative only.** ImperialTAG is a strategic sketch model: aggregate zones, a "
        "static OD matrix and a simplified network. It ranks options and exposes "
        "sensitivities; it is not a VISSIM/SUE business case and the numbers below are "
        "indicative. The modelling strategy in Task 5 is the route to bankable evidence.")
    add("")

    add("## 1. Scheme and options")
    add("")
    add(f"Monument Junction carries a dense mix of commuters, interchange pedestrians, "
        f"cyclists, buses and freight through the City of London. Over the STATS19 window "
        f"({coll['window'].split(' (')[0]}) there were **{coll['total']} collisions** "
        f"({coll['cycle']} cycle, {coll['pedestrian']} pedestrian, {coll['serious']} serious) "
        f"- a safety-led case for reallocating space.")
    add("")
    add(_md_table(["Option", "Package", "Key operational effect"], [
        ["Option 1 (TfL)",
         "Straight-across crossings; wand-separated cycle lanes; ASLs; cycle gate with "
         "early release; Eastcheap left-turn closure; Fish St Hill pedestrianisation",
         f"Bus speed {speed1} km/h on King William / Gracechurch (base {base_speed}); "
         f"Fish St Hill car surcharge {surcharge1:.2f} GBP"],
        ["Option 2 (mitigated)",
         "Clone of Option 1 plus SCOOT/iBus priority, timed Fish St Hill loading "
         "(06:00-10:00 and 19:00-22:00), modular kerbs + tactile paving, 18-month ETMO",
         f"Bus speed {speed2} km/h; Fish St Hill car surcharge {surcharge2:.2f} GBP; "
         "reversible trial"],
    ]))
    add("")
    add(f"The network is 5 zones ({', '.join(z['id'] for z in zones)}) and 7 stations "
        f"({', '.join(st['id'] for st in stations)}); {', '.join(byp)} is bypassed in the "
        f"scheme network. The two options are the same sketch network apart from the "
        f"mitigations, so the option delta isolates their effect.")
    add("")

    add("## 2. Task 1 - Stakeholders")
    add("")
    add(_md_table(["Stakeholder", "Interest", "Likely position", "Engagement"],
                  [list(row) for row in STAKEHOLDERS]))
    add("")
    add("Distributional attention: the SDI flags severance as the one adverse impact "
        "(-3 for low-income and car-free groups), while physical activity is beneficial "
        "(+2). Straight-across crossings, tactile paving and timed loading are the "
        "severance mitigations; disabled and older users are design partners, not "
        "consultees of last resort.")
    add("")

    add("## 3. Task 2 - Needs and Manheim diagnosis (A, T, F)")
    add("")
    add(f"**Needs statement.** Cut turning and staggered-crossing conflicts, protect bus "
        f"reliability, keep off-peak servicing, and do it without displacing danger to "
        f"neighbouring streets. The horizon target is an **80% sustainable mode share by "
        f"2041**.")
    add("")
    add(_md_table(["Manheim element", "Diagnosis", "Evidence in the sketch model"], [
        ["A · Activity system",
         "5 zones, 120k daytime population, 240k jobs; City growth is exogenous "
         "(+6% population, +4% employment in the scheme case)",
         "Zones and land-use growth in the scenario"],
        ["T · Transport system",
         "Turning and staggered-crossing conflicts; bus reliability; cycle gate and "
         "early release; Fish St Hill severance",
         f"Bus {base_speed} km/h base vs {speed1} km/h Option 1 vs {speed2} km/h "
         f"Option 2; {len(services)} services"],
        ["F · Flows",
         f"{coll['total']} collisions ({coll['cycle']} cycle, {coll['pedestrian']} "
         "pedestrian, "
         f"{coll['serious']} serious); rerouting, loading displacement and bus queueing "
         "in the short run; induced cycling in the long run",
         f"Accessibility {pct(o1['access']['change_pct'], sign=True)} Option 1 vs "
         f"{pct(o2['access']['change_pct'], sign=True)} Option 2"],
    ]))
    add("")
    add("Short-term the equilibrium reroutes traffic and displaces loading; long-term "
        "protected cycling and pedestrianisation raise accessibility, which induces "
        "cycling and land-use change. The sketch model fixes A exogenously and solves F "
        "statically, so the induced-cycling channel is indicative only - the 80% target "
        "needs the Tier 2/3 evidence in Task 5.")
    add("")

    add("## 4. Task 3 - Four comparative cases")
    add("")
    for title, where, evidence, lessons in CASES:
        add(f"### {title} ({where})")
        add("")
        add(f"**Evidence:** {evidence}")
        add("")
        for lesson in lessons:
            add(f"- {lesson}")
        add("")

    add("## 5. Task 4 - Mitigations (pros, cons and City context)")
    add("")
    add(_md_table(["Mitigation", "Pros", "Cons", "City context"],
                  [[m[0], m[1].replace("Pros: ", ""), m[2].replace("Cons: ", ""),
                    m[3].replace("City: ", "")] for m in MITIGATIONS]))
    add("")
    add("**Option 1 vs Option 2 deltas from the sketch runs.**")
    add("")
    add(_md_table(["Metric", "Option 1", "Option 2", "Delta"], [
        ["Bus speed, King William / Gracechurch", f"{speed1:.1f} km/h",
         f"{speed2:.1f} km/h", f"+{speed2 - speed1:.1f} km/h"],
        ["Fish St Hill car surcharge", f"{surcharge1:.2f} GBP", f"{surcharge2:.2f} GBP",
         f"-{surcharge1 - surcharge2:.2f} GBP"],
        ["Central BCR", f"{k1['bcr']:.2f}", f"{k2['bcr']:.2f}", _delta_pct(k1["bcr"], k2["bcr"])],
        ["Monte Carlo P(BCR>1)", f"{mc1['prob_bcr_gt_1']:.0%}",
         f"{mc2['prob_bcr_gt_1']:.0%}",
         f"{(mc2['prob_bcr_gt_1'] - mc1['prob_bcr_gt_1']) * 100:+.0f} pp"],
        ["Accessibility change", pct(o1["access"]["change_pct"], sign=True),
         pct(o2["access"]["change_pct"], sign=True),
         f"{o2['access']['change_pct'] - o1['access']['change_pct']:+.2f} pp"],
    ]))
    add("")

    add("## 6. Task 5 - Modelling and data strategy (TAG M1.2)")
    add("")
    add("**Why the classic 4-stage model fails at junction scale.** Aggregate zone-centroid "
        "networks cannot see turning conflicts, staggered crossings, cycle early release or "
        "bus queueing. A fixed OD matrix cannot respond to signal priority, and the "
        "pedestrian/cyclist behaviour that produces the collisions is invisible. Five "
        "aggregate zones cannot even separate Monument from Fish St Hill.")
    add("")
    add("**3-Tier pipeline.**")
    add("")
    add(_md_table(["Tier", "Method", "What it answers"], [
        ["1 · Strategic demand",
         "Nested Logit with a [Walk + Cycle] nest, plus Frank-Wolfe SUE for City-wide "
         "rerouting",
         "Who switches, where traffic reroutes, and the induced-cycling envelope"],
        ["2 · Junction microsimulation",
         "VISSIM + Viswalk (or SUMO) with cycle early release, straight-across "
         "crossings, signal stages, bus queues and loading conflicts",
         "Capacity, queueing, bus delay and conflict exposure at second-by-second "
         "resolution"],
        ["3 · Safety and distribution",
         "Empirical Bayes before-after safety with a comparison group, near-miss "
         "analysis, and the WebTAG SDI",
         "Expected casualty change and who bears it"],
    ]))
    add("")
    add("**Data fusion.** STATS19 (36 months), LTDS, stated-preference surveys, VivaCity AI "
        "conflict sensors, TfL iBus AVL and Monument gate counts. Each source is "
        "triangulated; unvalidated LLM synthetic data is rejected because it has no "
        "provenance, no calibration and can invent collisions. LLMs may draft narrative, "
        "never evidence.")
    add("")

    add("## 7. Appraisal results (ImperialTAG sketch - indicative)")
    add("")
    add(_md_table(["Metric", "Option 1 (TfL)", "Option 2 (mitigated)"], [
        ["Central BCR", f"{k1['bcr']:.2f}", f"{k2['bcr']:.2f}"],
        ["Value for money", k1["vfm_rating"], k2["vfm_rating"]],
        ["NPV", money(k1["npv_m"]), money(k2["npv_m"])],
        ["Benefits / costs", f"{money(k1['benefits_m'])} / {money(k1['costs_m'])}",
         f"{money(k2['benefits_m'])} / {money(k2['costs_m'])}"],
        ["Monte Carlo P5 / P50 / P95",
         f"{mc1['p5']:.2f} / {mc1['p50']:.2f} / {mc1['p95']:.2f}",
         f"{mc2['p5']:.2f} / {mc2['p50']:.2f} / {mc2['p95']:.2f}"],
        ["P(BCR>1)", f"{mc1['prob_bcr_gt_1']:.0%}", f"{mc2['prob_bcr_gt_1']:.0%}"],
        ["Daily trips (scheme)", thousands(k1["trips_scheme_daily"]),
         thousands(k2["trips_scheme_daily"])],
        ["Car vkm change / day", f"{k1['car_vkm_change_daily']:+,.0f}",
         f"{k2['car_vkm_change_daily']:+,.0f}"],
        ["Accessibility change", pct(k1["accessibility_change_pct"], sign=True),
         pct(k2["accessibility_change_pct"], sign=True)],
    ]))
    add("")
    add("### AST (condensed)")
    add("")
    ub1 = o1["appraisal"]["user_benefits_m"]
    flags1 = len(o1["result"]["sdi"]["equity_flags"])
    add(f"See [`ast.md`](ast.md) and [`ast.json`](ast.json) in this folder; Option 2's are in "
        f"`../monument-junction-mitigated/`. Top-line AST impacts for Option 1: business "
        f"users {money(ub1['business'])}, commuter & leisure users "
        f"{money(ub1['commute'] + ub1['leisure'])}, accessibility "
        f"{pct(o1['access']['change_pct'], sign=True)}, {flags1} equity "
        f"flag{'s' if flags1 != 1 else ''}. The AST marks reliability, regeneration and "
        f"wider impacts as 'Not monetised' rather than over-claiming them.")
    add("")
    add("### TEE")
    add("")
    tee1, tee2 = o1["result"]["tee"]["total"], o2["result"]["tee"]["total"]
    add(_md_table(["TEE total", "Business", "Commuter", "Leisure", "Total"], [
        ["Option 1", f"{tee1['business']:,.1f}", f"{tee1['commuter']:,.1f}",
         f"{tee1['leisure']:,.1f}", f"{tee1['total']:,.1f}"],
        ["Option 2", f"{tee2['business']:,.1f}", f"{tee2['commuter']:,.1f}",
         f"{tee2['leisure']:,.1f}", f"{tee2['total']:,.1f}"],
    ]))
    add("")
    add("### SDI (7-point matrix, Option 1)")
    add("")
    add(_sdi_table(o1["result"]))
    add("")
    add("### Maps and charts")
    add("")
    add("- Option 1: [`map.png`](map.png), [`tornado.png`](tornado.png), "
        "[`monte_carlo.png`](monte_carlo.png), [`state.json`](state.json)")
    add("- Option 2: [`map.png`](../monument-junction-mitigated/map.png), "
        "[`tornado.png`](../monument-junction-mitigated/tornado.png), "
        "[`monte_carlo.png`](../monument-junction-mitigated/monte_carlo.png), "
        "[`state.json`](../monument-junction-mitigated/state.json)")
    add("")

    add("## 8. Recommendation and 6-minute running order")
    add("")
    add(f"Adopt **Option 2 (mitigated)** for an 18-month ETMO trial: it keeps the safety "
        f"package, restores bus speed to {speed2:.1f} km/h and lifts the sketch BCR from "
        f"{k1['bcr']:.2f} to {k2['bcr']:.2f} with P(BCR>1) from "
        f"{mc1['prob_bcr_gt_1']:.0%} to {mc2['prob_bcr_gt_1']:.0%}. Conditions: monitor bus "
        "journey times, loading compliance, cycle conflicts and casualty outcomes before "
        "making the order permanent.")
    add("")
    add(_md_table(["Min", "Slide", "Content", "Speaker"], [
        ["1", "1", "Title, problem and headline results", TEAM[0]],
        ["1", "2", "Stakeholders, needs and Manheim A/T/F", TEAM[1]],
        ["1", "3", "Four comparative cases", TEAM[2]],
        ["1", "4", "Options and mitigations", TEAM[3]],
        ["1", "5", "Modelling and data strategy (TAG M1.2)", TEAM[4]],
        ["1", "6", "Appraisal results and recommendation", TEAM[5]],
    ]))
    add("")
    add(f"_Generated by `scripts/build_monument_cw2.py` on {TODAY}. Sketch outputs are "
        "indicative only._")
    add("")
    return "\n".join(lines)


def build_pack(o1: dict, o2: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / PACK_NAME
    path.write_text(build_pack_markdown(o1, o2), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- #
# Deck
# --------------------------------------------------------------------------- #
def _vfm_colours(vfm: str) -> tuple[str, str]:
    return VFM_STYLE.get(vfm, (BLUE, BLUE_TINT))


def slide_title(prs, o1: dict, o2: dict):
    s = new_slide(prs, CREAM)
    if LOGO.exists():
        s.shapes.add_picture(str(LOGO), Inches(MX), Inches(0.55), width=Inches(2.6))
    text(s, MX, 1.32, 11.9, 0.25,
         "CIVE70120 · COURSEWORK 2 · GROUP 4 · 6-MINUTE PRESENTATION", size=9,
         bold=True, color=BLUE)
    text(s, MX, 1.6, 11.9, 0.85, "Monument Junction", size=42, bold=True, color=NAVY)
    text(s, MX, 2.45, 11.9, 0.4,
         "Walking & cycling improvements: Option 1 (TfL) vs Option 2 (mitigated)",
         size=16, color=CHARCOAL)
    text(s, MX, 2.85, 11.9, 0.3,
         f"City of London · Client: Transport for London · Group 4: {', '.join(TEAM)}",
         size=10, color=SLATE)

    rect(s, MX, 3.32, RIGHT - MX, 1.72, fill=WHITE, line="E2E4E8")
    rect(s, MX, 3.32, 0.09, 1.72, fill=BLUE)
    text(s, MX + 0.28, 3.44, 8.0, 0.2, "THE PROBLEM AT MONUMENT JUNCTION", size=8.5,
         bold=True, color=SLATE)
    coll = o1["context"]["collisions"]
    rich(s, MX + 0.28, 3.66, 11.3, 0.5,
         [[(f"{coll['total']} collisions", NAVY, True),
           (f" over the STATS19 window: {coll['cycle']} cycle, {coll['pedestrian']} "
            f"pedestrian, {coll['serious']} serious", CHARCOAL, False)]], size=19)
    text(s, MX + 0.28, 4.2, 11.2, 0.7,
         "A dense commuter, interchange, freight and tourist junction. The scheme "
         "reallocates space to walking and cycling; the question is whether bus "
         "reliability and servicing survive - and which option pays for itself.",
         size=10.5, color=CHARCOAL, line_spacing=1.08)

    k1, k2, mc1, mc2 = o1["kpis"], o2["kpis"], o1["mc"], o2["mc"]
    cards = [
        ("Option 1 · BCR", f"{k1['bcr']:.2f}", o1["vfm"], _vfm_colours(o1["vfm"])[0]),
        ("Option 2 · BCR", f"{k2['bcr']:.2f}", o2["vfm"], _vfm_colours(o2["vfm"])[0]),
        ("P(BCR > 1)", f"{mc1['prob_bcr_gt_1']:.0%} -> {mc2['prob_bcr_gt_1']:.0%}",
         "Monte Carlo", BLUE),
        ("Accessibility", f"{o1['access']['change_pct']:+.1f}% -> "
         f"{o2['access']['change_pct']:+.1f}%", "Hansen", TEAL),
    ]
    cw, gap = 2.87, 0.15
    for i, (label, value, note, accent) in enumerate(cards):
        x = MX + i * (cw + gap)
        rect(s, x, 5.32, cw, 0.85, fill=WHITE, line=GREY_TINT)
        rect(s, x, 5.32, 0.06, 0.85, fill=accent)
        text(s, x + 0.14, 5.4, cw - 0.2, 0.18, label.upper(), size=7.5, bold=True,
             color=SLATE)
        text(s, x + 0.14, 5.59, cw - 0.2, 0.3, value, size=17, bold=True, color=accent)
        text(s, x + 0.14, 5.93, cw - 0.2, 0.18, note, size=7.5, color=SLATE)
    text(s, MX, 6.5, 11.9, 0.25,
         "Sketch appraisals are indicative: they rank options and expose sensitivities, "
         "not final scheme benefits.", size=8.5, color=SLATE, italic=True)
    footer(s, "Group 4 · Monument Junction · Lucas", 1, total=6)
    return s


def slide_stakeholders(prs, o1: dict):
    s = new_slide(prs)
    header(s, "Stakeholders, needs and the Manheim diagnosis",
           "01 · Stakeholders & needs")
    footer(s, "Group 4 · Monument Junction · Haoyang", 2, total=6)

    rows = [["Stakeholder", "Position", "Engagement"]]
    for name, _interest, position, engagement in STAKEHOLDERS:
        rows.append([name, position, engagement])
    section_label(s, MX, 1.36, "Stakeholder map", w=6.5)
    add_table(s, rows, MX, 1.58, 6.55, col_widths=[1.75, 2.45, 2.35],
              font_size=6.8, header_size=7, row_height=0.29, header_height=0.26,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT])

    rect(s, MX, 5.85, 6.55, 0.95, fill=CREAM, line="EDE6C4")
    text(s, MX + 0.15, 5.95, 6.2, 0.18, "NEEDS STATEMENT", size=8, bold=True, color=BLUE)
    text(s, MX + 0.15, 6.16, 6.25, 0.6,
         "Cut turning / staggered-crossing conflicts, protect bus reliability, keep "
         "off-peak servicing - target 80% sustainable mode share by 2041.",
         size=8.5, color=CHARCOAL, line_spacing=1.05)

    cards = [
        ("A · Activity system", BLUE,
         "5 zones · 120k daytime population · 240k jobs. City growth +6% population / "
         "+4% employment in the scheme case."),
        ("T · Transport system", MAGENTA,
         f"7 stations, {len(o1['scenario']['services'])} services. Staggered crossings and "
         "turning conflicts; bus 11.5 km/h base vs 8.2 km/h Option 1 vs 11.2 km/h Option 2."),
        ("F · Flows", TEAL,
         f"{o1['context']['collisions']['total']} collisions "
         f"({o1['context']['collisions']['cycle']} cycle, "
         f"{o1['context']['collisions']['pedestrian']} pedestrian, "
         f"{o1['context']['collisions']['serious']} serious). Short run: rerouting, "
         "loading displacement, bus queueing. Long run: induced cycling."),
    ]
    for i, (title, accent, body) in enumerate(cards):
        y = 1.58 + i * 1.38
        rect(s, 7.5, y, 5.1, 1.26, fill=WHITE, line=GREY_TINT)
        rect(s, 7.5, y, 0.07, 1.26, fill=accent)
        text(s, 7.68, y + 0.1, 4.7, 0.22, title, size=11.5, bold=True, color=accent)
        text(s, 7.68, y + 0.38, 4.75, 0.8, body, size=8.5, color=CHARCOAL,
             line_spacing=1.06)
    rect(s, 7.5, 5.85, 5.1, 0.95, fill=WHITE, line=GREY_TINT)
    text(s, 7.65, 5.95, 4.8, 0.18, "SHORT TERM VS LONG TERM", size=8, bold=True,
         color=NAVY)
    text(s, 7.65, 6.16, 4.8, 0.6,
         "Short term: rerouting and loading displacement. Long term: protected cycling "
         "induces demand and land-use change - the 80% target is the long-run F result.",
         size=8.2, color=CHARCOAL, line_spacing=1.04)
    return s


def slide_cases(prs):
    s = new_slide(prs)
    header(s, "Four comparative cases: what actually moved the numbers",
           "02 · Comparative cases")
    footer(s, "Group 4 · Monument Junction · Jingyi", 3, total=6)

    accents = [BLUE, MAGENTA, TEAL, DARK_GREEN]
    for i, (title, where, evidence, lessons) in enumerate(CASES):
        x = MX + (i % 2) * 6.05
        y = 1.42 + (i // 2) * 2.5
        rect(s, x, y, 5.86, 2.32, fill=WHITE, line=GREY_TINT)
        rect(s, x, y, 5.86, 0.06, fill=accents[i])
        text(s, x + 0.18, y + 0.15, 5.5, 0.25, title, size=12.5, bold=True,
             color=accents[i])
        text(s, x + 0.18, y + 0.42, 5.5, 0.18, where.upper(), size=7, bold=True,
             color=SLATE)
        text(s, x + 0.18, y + 0.64, 5.5, 0.35, evidence, size=9.5, bold=True,
             color=CHARCOAL)
        bullets(s, x + 0.18, y + 1.08, 5.45, 1.1, lessons, size=7.8, gap=2,
                bullet_color=accents[i])
    rect(s, MX, 6.5, 11.91, 0.34, fill=NAVY)
    text(s, MX + 0.18, 6.55, 11.5, 0.22,
         "Common thread: separation works when it is enforced (20 mph), freight is timed, "
         "and buses are given priority rather than delay.", size=9, bold=True,
         color=WHITE)
    return s


def slide_mitigations(prs, o1: dict, o2: dict):
    s = new_slide(prs)
    header(s, "Options and mitigations: Option 1 vs Option 2", "03 · Options & mitigation")
    footer(s, "Group 4 · Monument Junction · Jiani", 4, total=6)

    speed1 = next(sv["speed_kmh"] for sv in o1["scenario"]["services"]
                  if sv["id"] == "bus-kw-gc-opt1")
    speed2 = next(sv["speed_kmh"] for sv in o2["scenario"]["services"]
                  if sv["id"] == "bus-kw-gc-opt2")
    sur1 = next(z["car_surcharge_gbp"] for z in o1["scenario"]["zones"]
                if z["id"] == "monument-core")
    sur2 = next(z["car_surcharge_gbp"] for z in o2["scenario"]["zones"]
                if z["id"] == "monument-core")
    k1, k2 = o1["kpis"], o2["kpis"]
    mc1, mc2 = o1["mc"], o2["mc"]
    rows = [
        ["Dimension", "Option 1 (TfL)", "Option 2 (mitigated)"],
        ["Bus speed · King William / Gracechurch", f"{speed1:.1f} km/h",
         f"{speed2:.1f} km/h (SCOOT/iBus)"],
        ["Fish St Hill car surcharge", f"{sur1:.2f} GBP", f"{sur2:.2f} GBP"],
        ["Fish St Hill loading", "None", "06:00-10:00, 19:00-22:00"],
        ["Kerbs / tactile paving", "Standard", "Modular + tactile"],
        ["Delivery vehicle", "Permanent TMO", "18-month ETMO"],
        ["Sketch BCR", f"{k1['bcr']:.2f} ({o1['vfm']})", f"{k2['bcr']:.2f} ({o2['vfm']})"],
        ["P(BCR > 1) · Monte Carlo", f"{mc1['prob_bcr_gt_1']:.0%}",
         f"{mc2['prob_bcr_gt_1']:.0%}"],
    ]
    section_label(s, MX, 1.36, "Option comparison", w=5.0)
    add_table(s, rows, MX, 1.58, 5.0, col_widths=[1.75, 1.5, 1.75], font_size=7.6,
              header_size=7.5, row_height=0.36, header_height=0.28,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])
    rect(s, MX, 4.95, 5.0, 1.85, fill=CREAM, line="EDE6C4")
    text(s, MX + 0.16, 5.05, 4.7, 0.18, "CITY CONTEXT", size=8, bold=True, color=BLUE)
    text(s, MX + 0.16, 5.27, 4.7, 1.4,
         "City Corporation is the highway and TMO authority; TfL controls signals and "
         "buses; Eastern City BID speaks for deliveries. Option 2 is the only package "
         "that is both reversible (ETMO) and bus-neutral in the sketch runs.",
         size=8.4, color=CHARCOAL, line_spacing=1.08)

    section_label(s, 6.0, 1.36, "Mitigation scorecard", w=6.6)
    for i, (title, pros, cons, city) in enumerate(MITIGATIONS):
        y = 1.58 + i * 1.37
        rect(s, 6.0, y, 6.62, 1.23, fill=WHITE, line=GREY_TINT)
        rect(s, 6.0, y, 0.06, 1.23, fill=[BLUE, MAGENTA, TEAL, DARK_GREEN][i])
        text(s, 6.16, y + 0.07, 6.3, 0.2, title, size=10, bold=True,
             color=[BLUE, MAGENTA, TEAL, DARK_GREEN][i])
        text(s, 6.16, y + 0.3, 6.3, 0.9,
             pros.replace("Pros: ", "PRO  ") + "\n" + cons.replace("Cons: ", "CON  ")
             + "\n" + city.replace("City: ", "CITY  "),
             size=7.6, color=CHARCOAL, line_spacing=1.02)
    return s


def slide_modelling(prs):
    s = new_slide(prs)
    header(s, "Modelling and data strategy: why a 4-stage model fails here",
           "04 · Modelling & data (TAG M1.2)")
    footer(s, "Group 4 · Monument Junction · Minzhen", 5, total=6)

    section_label(s, MX, 1.36, "Why 4-stage fails at junction scale", w=4.7)
    bullets(s, MX, 1.62, 4.65, 2.6, [
        "Zone-centroid networks miss turning conflicts and staggered crossings.",
        "Fixed OD cannot react to cycle early release or bus priority.",
        "No pedestrian/cyclist behaviour at crossings; no bus queueing.",
        "5 aggregate zones cannot separate Monument from Fish St Hill.",
    ], size=9.2, gap=6)
    rect(s, MX, 4.5, 4.65, 1.05, fill=CREAM, line="EDE6C4")
    text(s, MX + 0.14, 4.6, 4.35, 0.18, "TAG M1.2 PRINCIPLE", size=8, bold=True,
         color=BLUE)
    text(s, MX + 0.14, 4.82, 4.35, 0.62,
         "The model must be fit for the decision: proportionate to a junction option "
         "choice, transparent about what it cannot see.", size=8.3, color=CHARCOAL,
         line_spacing=1.05)

    tiers = [
        ("TIER 1 · Strategic demand", BLUE,
         "Nested Logit [Walk + Cycle nest] + Frank-Wolfe SUE City rerouting.",
         "Who switches and where traffic reroutes; induced-cycling envelope."),
        ("TIER 2 · Junction microsimulation", MAGENTA,
         "VISSIM + Viswalk / SUMO: cycle early release, straight-across crossings, "
         "signal stages, bus queues, loading conflicts.",
         "Capacity, delay and conflict exposure at second-by-second resolution."),
        ("TIER 3 · Safety & distribution", TEAL,
         "Empirical Bayes before-after safety + near-miss analysis + WebTAG SDI.",
         "Expected casualty change and who bears it."),
    ]
    for i, (title, accent, method, answer) in enumerate(tiers):
        y = 1.42 + i * 1.52
        rect(s, 5.55, y, 7.07, 1.38, fill=WHITE, line=GREY_TINT)
        rect(s, 5.55, y, 0.07, 1.38, fill=accent)
        text(s, 5.73, y + 0.09, 6.7, 0.2, title, size=10.5, bold=True, color=accent)
        text(s, 5.73, y + 0.34, 6.75, 0.55, method, size=8.4, color=CHARCOAL,
             line_spacing=1.03)
        text(s, 5.73, y + 1.05, 6.75, 0.25, answer, size=7.6, color=SLATE, italic=True)

    section_label(s, MX, 5.9, "Data fusion", w=11.9)
    cw = 1.82
    for i, source in enumerate(DATA_SOURCES):
        x = MX + i * (cw + 0.14)
        chip(s, x, 6.12, cw, 0.28, source, fg=WHITE, bg=NAVY, size=7.2)
    rect(s, MX, 6.48, 11.91, 0.36, fill=RED_TINT, line="E8C3CC")
    text(s, MX + 0.15, 6.53, 11.6, 0.26,
         "Rejected: unvalidated LLM synthetic data - no provenance, no calibration, can "
         "invent collisions. LLMs may draft narrative, never evidence.",
         size=8.2, bold=True, color=CRIMSON)
    return s


def slide_results(prs, o1: dict, o2: dict):
    s = new_slide(prs)
    header(s, "Appraisal results and recommendation", "05 · Results & recommendation")
    footer(s, "Group 4 · Monument Junction · Xuan", 6, total=6)

    add_image(s, o1["run_dir"] / "map.png", MX, 1.38, 6.25, 3.0,
              caption="map.png - Monument Junction zones, stations and scheme corridors "
                      "(Option 1 run)")
    k1, k2 = o1["kpis"], o2["kpis"]
    mc1, mc2 = o1["mc"], o2["mc"]
    rows = [
        ["Metric", "Option 1", "Option 2"],
        ["Central BCR", f"{k1['bcr']:.2f}", f"{k2['bcr']:.2f}"],
        ["Value for money", o1["vfm"], o2["vfm"]],
        ["NPV", money(k1["npv_m"]), money(k2["npv_m"])],
        ["MC P5 / P50 / P95",
         f"{mc1['p5']:.2f} / {mc1['p50']:.2f} / {mc1['p95']:.2f}",
         f"{mc2['p5']:.2f} / {mc2['p50']:.2f} / {mc2['p95']:.2f}"],
        ["P(BCR > 1)", f"{mc1['prob_bcr_gt_1']:.0%}", f"{mc2['prob_bcr_gt_1']:.0%}"],
        ["Accessibility D", pct(k1["accessibility_change_pct"], sign=True),
         pct(k2["accessibility_change_pct"], sign=True)],
    ]
    section_label(s, 7.15, 1.36, "Five-case headline (sketch)", w=5.5)
    add_table(s, rows, 7.15, 1.58, 5.45, col_widths=[1.85, 1.8, 1.8], font_size=8,
              header_size=7.5, row_height=0.31, header_height=0.28,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])
    add_image(s, o1["run_dir"] / "monte_carlo.png", 7.15, 4.15, 5.45, 1.75,
              caption="monte_carlo.png - FRA distribution, Option 1")

    rect(s, MX, 4.6, 6.25, 0.7, fill=NAVY)
    text(s, MX + 0.18, 4.68, 5.9, 0.2, "RECOMMENDATION", size=8, bold=True,
         color="BFC8FF")
    text(s, MX + 0.18, 4.87, 5.95, 0.32,
         f"Adopt Option 2 and run the 18-month ETMO trial", size=15, bold=True,
         color=WHITE)
    bullets(s, MX, 5.45, 6.25, 1.5, [
        ("Why: ", f"BCR {k1['bcr']:.2f} -> {k2['bcr']:.2f}; P(BCR>1) "
         f"{mc1['prob_bcr_gt_1']:.0%} -> {mc2['prob_bcr_gt_1']:.0%}; bus 8.2 -> 11.2 km/h."),
        ("Monitor: ", "bus journey times, loading compliance, cycle conflicts, casualties."),
        ("Caveat: ", "sketch outputs are indicative; Tier 2/3 modelling is the next gate."),
    ], size=8.3, gap=3)
    return s


def build_deck(o1: dict, o2: dict, out_dir: Path, deck_name: str = DECK_NAME) -> Path:
    from pptx import Presentation

    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide_title(prs, o1, o2)
    slide_stakeholders(prs, o1)
    slide_cases(prs)
    slide_mitigations(prs, o1, o2)
    slide_modelling(prs)
    slide_results(prs, o1, o2)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / deck_name
    prs.save(str(path))
    return path


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", default=str(ROOT / "outputs" / "monument-junction"),
                        help="destination for the pack and deck")
    parser.add_argument("--scenario-dir", default=str(ROOT / "scenarios"),
                        help="folder holding the two scenario JSON files")
    parser.add_argument("--run-dir", default=str(ROOT / "outputs" / "monument-junction"),
                        help="ImperialTAG run folder for Option 1")
    parser.add_argument("--run-dir-2",
                        default=str(ROOT / "outputs" / "monument-junction-mitigated"),
                        help="ImperialTAG run folder for Option 2")
    args = parser.parse_args(argv)
    options = load_options(
        scenario_dir=Path(args.scenario_dir),
        run_dirs={"opt1": Path(args.run_dir), "opt2": Path(args.run_dir_2)})
    out_dir = Path(args.out_dir)
    pack = build_pack(options["opt1"], options["opt2"], out_dir)
    deck = build_deck(options["opt1"], options["opt2"], out_dir)
    print(f"Wrote {pack}")
    print(f"Wrote {deck} (6 slides)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
