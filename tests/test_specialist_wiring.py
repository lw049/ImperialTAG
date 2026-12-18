"""Phase 1 wiring: junction, validation and safety blocks in the model result."""

import shutil
import subprocess
from pathlib import Path

import pytest

from imperialtag.model import run_model
from imperialtag.reporting import assemble_result
from imperialtag.teaching import lesson

JUNCTION = {
    "id": "monument",
    "lost_time_s": 5.0,
    "approaches": [
        {"id": "kw_n", "flow_vph": 650, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.08, "pedestrian_crossing_m": 12.0,
         "conflicting_with": ["kw_s", "fish_e"]},
        {"id": "kw_s", "flow_vph": 600, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.10, "pedestrian_crossing_m": 12.0,
         "conflicting_with": ["kw_n"]},
        {"id": "fish_e", "flow_vph": 300, "saturation_vph": 1600, "lanes": 1,
         "bus_share": 0.05, "pedestrian_crossing_m": 9.0,
         "conflicting_with": ["kw_n"]},
    ],
    "stages": [
        {"id": "kw", "movements": ["kw_n", "kw_s"], "min_green_s": 12},
        {"id": "fish", "movements": ["fish_e"], "min_green_s": 8},
    ],
}

VALIDATION = {
    "counts": {"modelled": [105.0, 210.0, 330.0, 90.0],
               "observed": [100.0, 200.0, 300.0, 100.0],
               "labels": ["A", "B", "C", "D"]},
    "bus_delay": {"modelled_min": {"peak": 3.2, "off_peak": 1.6}},
    "capacities": {"flows": [900.0, 1200.0, 400.0],
                   "capacities": [1000.0, 1000.0, 500.0]},
}

SAFETY = {
    "before_after": {"site_before": 10, "site_after": 6, "comparison_before": 100,
                     "comparison_after": 110, "spf_before": 10.0,
                     "overdispersion_k": 0.1},
    "casualties": [{"group": "pedestrian", "severity": 2},
                   {"group": "pedestrian", "severity": 3},
                   {"group": "cyclist", "severity": 1}],
    "exposure_by_group": {"pedestrian": 1000000.0, "cyclist": 500000.0},
}


def _scenario_with_blocks(toy_scenario):
    scenario = dict(toy_scenario)
    scenario.update({"junction": JUNCTION, "validation": VALIDATION, "safety": SAFETY})
    return scenario


def test_run_model_wires_specialist_engines(toy_scenario):
    run = run_model(_scenario_with_blocks(toy_scenario), use_osm=False)
    assert run["junction"]["timing"]["cycle_s"] > 0
    assert run["junction"]["simulation"]["approaches"]
    assert run["validation"]["counts"]["count_passing"] >= 1
    assert run["validation"]["bus_delay"]["periods"]
    assert run["validation"]["capacities"]["overloaded"] == [1]
    assert isinstance(run["safety"]["before_after"]["reduction_pct"], float)
    assert run["safety"]["casualty_risk"]["groups"]


def test_assembled_result_and_teaching_see_specialist_blocks(toy_scenario):
    result = assemble_result(run_model(_scenario_with_blocks(toy_scenario), use_osm=False))
    assert result["junction"]["id"] == "monument"
    assert result["validation"]["counts"]["passed"] is True
    assert result["safety"]["before_after"]
    areas = {row[0] for row in result["ast"]["rows"]}
    assert {"Social - Junction safety and delay", "Management - Model validation",
            "Social - Road safety (EB before/after)",
            "Social - Casualty risk by user group"} <= areas
    evidence = {topic: {item["path"]: item for item in
                        lesson(topic, "practitioner", result=result)["evidence"]}
                for topic in ("junction", "safety", "validation")}
    assert evidence["junction"]["junction"]["available"] is True
    assert evidence["safety"]["safety"]["available"] is True
    assert evidence["validation"]["validation"]["available"] is True


def test_casualty_records_feed_the_sdi_a42(toy_scenario):
    result = assemble_result(run_model(_scenario_with_blocks(toy_scenario), use_osm=False))
    risk = result["sdi"]["a42"]["casualty_risk"]
    assert risk["basis"] == "observed casualty records"
    assert result["sdi"]["a42"]["summary"]["casualty_risk_basis"] == "observed casualty records"
    # The safety block's exposure turns counts into rates.
    assert result["sdi"]["user_group_casualty_risk"]["groups"]["pedestrian"]["casualty_rate"] is not None


def test_default_run_uses_stats19_casualties_without_exposure(toy_scenario):
    result = assemble_result(run_model(toy_scenario, use_osm=False))
    risk = result["sdi"]["a42"]["casualty_risk"]
    assert risk["basis"] == "observed casualty records (no exposure)"
    assert risk["groups"]
    assert all(row["casualty_rate"] is None for row in risk["groups"].values())


def test_methods_tab_renders_specialist_cards():
    root = Path(__file__).resolve().parents[1]
    js = (root / "src" / "imperialtag" / "static" / "app.js").read_text(encoding="utf-8")
    for marker in ("curriculumJunction(result.junction)",
                   "curriculumValidation(result.validation)",
                   "curriculumSafety(result.safety)",
                   "function curriculumJunction",
                   "function curriculumValidation",
                   "function curriculumSafety",
                   "/api/junction/export",
                   'data-junction-export="sumo"',
                   'data-junction-export="vissim"',
                   "format=sumo", "format=vissim"):
        assert marker in js, marker


def test_frontend_javascript_parses():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    script = root / "src" / "imperialtag" / "static" / "app.js"
    proc = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_bad_specialist_block_is_reported_not_raised(toy_scenario):
    scenario = dict(toy_scenario)
    scenario["junction"] = {"id": "broken", "approaches": [], "stages": []}
    run = run_model(scenario, use_osm=False)
    assert "error" in run["junction"]
