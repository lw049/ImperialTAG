"""Healthy Streets junction engine: workbook parity, schema and appraisal wiring.

The golden vectors below were produced by driving the TfL workbook
``healthy-streets-check-for-designers.xlsx`` through GridCraft
(``gridcraft-cli``): the protected scoring sheet was unprotected on a throwaway
copy, the 31 metric scores were written, and GridCraft recalculated the
Indicator and overall percentages. The engine must reproduce those exact raw
sums. A live workbook check runs too when the workbook, GridCraft CLI and
openpyxl are available; it is skipped otherwise.
"""

import csv
import json
import re
import shutil
import subprocess

import pytest

from imperialtag.config import ScenarioError, load_scenario, normalise_scenario
from imperialtag.healthy_streets import (
    INDICATOR_MAX,
    INDICATOR_METRICS,
    INDICATORS,
    METRICS,
    TOTAL_MAX,
    ZERO_METRICS,
    evaluate_healthy_streets,
    junction_uplift,
    validate_healthy_streets,
)

WORKBOOK = ("C:/Users/Lucas/OneDrive - Imperial College London/Courses/Transport "
            "Planning and Policy/Coursework/Hackathon/TfL Background/"
            "healthy-streets-check-for-designers.xlsx")

MONUMENT = "monument_junction"
MONUMENT_MITIGATED = "monument_junction_mitigated"

# GridCraft-recalculated workbook outputs (raw Indicator scores, existing/proposed).
GOLDEN = {
    "a": {
        "existing": [52, 16, 4, 7, 10, 52, 31, 7, 50, 8],
        "proposed": [67, 20, 4, 10, 13, 67, 41, 9, 65, 10],
        "zero": (3, 1),
    },
    "b": {
        # bus prompt N/N, metric 20 proposed N/A, metric 14 proposed 0.
        "existing": [45, 16, 2, 9, 8, 45, 31, 7, 43, 8],
        "proposed": [43, 16, 2, 9, 8, 43, 29, 7, 41, 8],
        "zero": (3, 4),
    },
}
ZERO_CAPABLE = {1, 2, 3, 8, 12, 14, 15, 16, 17, 18}


def _vector(mode):
    """The metric score vectors written into the workbook."""
    existing, proposed = {}, {}
    for metric in range(1, 32):
        if mode == "a":
            base = (metric * 7) % 4
            if base == 0 and metric not in ZERO_CAPABLE:
                base = 1
            prop = min(3, base + (1 if metric % 3 else 0))
        else:
            base = (metric * 5) % 4
            if base == 0 and metric not in ZERO_CAPABLE:
                base = 1
            prop = base
            if metric == 20:
                prop = "N/A"
            if metric == 14:
                prop = 0
        existing[metric] = base
        proposed[metric] = prop
    bus = mode == "a"
    return {
        "metrics": {"existing": existing, "proposed": proposed},
        "bus_served": {"existing": bus, "proposed": bus},
        "station_accessible": {"existing": True, "proposed": True},
    }


# ---------------------------------------------------------------------------
# Workbook constants
# ---------------------------------------------------------------------------
def test_workbook_constants():
    assert len(INDICATORS) == 10
    assert INDICATORS[0] == "Pedestrians from all walks of life"
    assert INDICATORS[6] == "People feel safe"
    assert INDICATORS[9] == "Clean air"
    assert len(METRICS) == 31
    assert INDICATOR_MAX == (93, 27, 6, 15, 15, 93, 57, 12, 90, 12)
    assert TOTAL_MAX == 420
    assert ZERO_METRICS == frozenset({1, 2, 3, 8, 12, 14, 15, 16, 17, 18})


def test_indicator_contribution_counts_match_workbook():
    counts = [len(metrics) for metrics in INDICATOR_METRICS]
    assert counts == [31, 9, 2, 5, 5, 31, 19, 4, 30, 4]
    assert tuple(INDICATOR_MAX) == tuple(3 * c for c in counts)


def test_ui_constants_match_the_engine(project_root):
    """The no-build SPA duplicates the Indicator names/maxima in app.js."""
    js = (project_root / "src" / "imperialtag" / "static" / "app.js").read_text(
        encoding="utf-8")
    block = js.split("const HS_INDICATORS = [", 1)[1].split("];", 1)[0]
    entries = re.findall(r"name: '([^']+)', max: (\d+)", block)
    assert [name for name, _ in entries] == list(INDICATORS)
    assert [int(maximum) for _, maximum in entries] == list(INDICATOR_MAX)


# ---------------------------------------------------------------------------
# Engine parity with the workbook
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["a", "b"])
def test_engine_matches_workbook_vector(mode):
    result = evaluate_healthy_streets(_vector(mode))
    expected = GOLDEN[mode]
    assert [row["existing_raw"] for row in result["indicators"]] == expected["existing"]
    assert [row["proposed_raw"] for row in result["indicators"]] == expected["proposed"]
    assert (result["zero_scores"]["existing"],
            result["zero_scores"]["proposed"]) == expected["zero"]
    # Percentages are raw/max - the same ratio the workbook displays.
    for row in result["indicators"]:
        assert row["existing_pct"] == pytest.approx(
            row["existing_raw"] / row["max"] * 100, abs=1e-6)
    overall = result["overall"]
    assert overall["existing_pct"] == pytest.approx(
        sum(expected["existing"]) / 420 * 100, abs=1e-6)
    assert overall["proposed_pct"] == pytest.approx(
        sum(expected["proposed"]) / 420 * 100, abs=1e-6)


def test_proposed_na_inherits_existing_and_bus_prompt_zeroes():
    result = evaluate_healthy_streets(_vector("b"))
    metrics = {row["metric"]: row for row in result["metrics"]}
    # metric 20 is N/A in the proposal, so it keeps the existing adjusted score.
    assert metrics[20]["proposed_score"] is None
    assert metrics[20]["proposed_adjusted"] == metrics[20]["existing_adjusted"]
    # bus prompt N zeroes the adjusted score but not the Indicator maximum.
    assert metrics[25]["proposed_adjusted"] == 0
    assert result["indicators"][0]["max"] == 93


def test_red_flags_follow_zero_capable_metrics():
    scores = {m: 3 for m in range(1, 32)}
    scores[14] = 0
    result = evaluate_healthy_streets({
        "metrics": {"existing": scores, "proposed": scores},
        "bus_served": True, "station_accessible": True})
    flagged = {flag["metric"] for flag in result["red_flags"]}
    assert flagged == {14}
    assert result["red_flag_status"] == "flags"
    assert result["zero_scores"] == {"existing": 1, "proposed": 1}
    assert result["indicators"][6]["existing_pct"] == pytest.approx(
        (3 * 18) / 57 * 100, abs=1e-6)

    clear = evaluate_healthy_streets({
        "metrics": {"existing": {m: 3 for m in range(1, 32)},
                    "proposed": {m: 3 for m in range(1, 32)}}})
    assert clear["red_flags"] == []
    assert clear["red_flag_status"] == "clear"


def test_invalid_inputs_are_rejected():
    with pytest.raises(ValueError):
        evaluate_healthy_streets({})
    with pytest.raises(ValueError):
        evaluate_healthy_streets({"metrics": {"existing": [1] * 30, "proposed": [1] * 31}})
    with pytest.raises(ValueError):
        evaluate_healthy_streets({"metrics": {"existing": [4] * 31, "proposed": [1] * 31}})
    with pytest.raises(ValueError):
        evaluate_healthy_streets({"indicators": {"existing": [1] * 9,
                                                 "proposed": [1] * 10}})


def test_indicator_percentage_input_round_trips():
    scores = [50.0] * 10
    result = evaluate_healthy_streets({
        "indicators": {"units": "pct", "existing": scores, "proposed": scores}})
    assert result["overall"]["existing_pct"] == pytest.approx(50.0, abs=1e-6)
    for row in result["indicators"]:
        assert row["existing_raw"] == pytest.approx(row["max"] * 0.5, abs=1e-9)


# ---------------------------------------------------------------------------
# Live workbook check (skipped when the TfL workbook is unavailable)
# ---------------------------------------------------------------------------
def _workbook_available():
    try:
        import openpyxl  # noqa: F401
    except Exception:
        return False
    return bool(shutil.which("gridcraft-cli")) and __import__("pathlib").Path(
        WORKBOOK).is_file()


@pytest.mark.skipif(not _workbook_available(),
                    reason="TfL workbook, GridCraft CLI or openpyxl not available")
def test_python_scorer_matches_the_live_workbook(tmp_path):
    import openpyxl

    book = tmp_path / "hs.xlsx"
    # The OneDrive original can be locked to Python; GridCraft reads it, so
    # convert a fresh copy first.
    subprocess.run(["gridcraft-cli", "convert", WORKBOOK, str(book)],
                   check=True, timeout=600)
    wb = openpyxl.load_workbook(book)
    for ws in wb.worksheets:
        ws.protection.sheet = False
    wb.save(book)

    rows = list(range(6, 30)) + list(range(33, 37)) + list(range(40, 43))
    vector = _vector("a")
    lines = []
    for metric, row in enumerate(rows, start=1):
        for layout, col in (("existing", "I"), ("proposed", "J")):
            lines.append(json.dumps({"command": "cell.set", "params": {
                "cell": f"{col}{row}", "input": vector["metrics"][layout][metric]}}))
    for cell, value in (("I31", "Y"), ("J31", "Y"), ("I38", "Y"), ("J38", "Y")):
        lines.append(json.dumps({"command": "cell.set",
                                 "params": {"cell": cell, "input": value}}))
    script = tmp_path / "steps.jsonl"
    script.write_text("\n".join(lines), encoding="utf-8")
    out = tmp_path / "out.xlsx"
    subprocess.run(["gridcraft-cli", "run", "--in", str(book), "--script", str(script),
                    "--out", str(out), "--quiet"], check=True, timeout=600)
    raw = subprocess.run(["gridcraft-cli", "cat", str(out), "--sheet",
                          "Healthy Streets Check", "--range", "G48:P58", "--csv"],
                         check=True, capture_output=True, text=True, timeout=600).stdout
    table = list(csv.reader(raw.splitlines()))
    expected = GOLDEN["a"]
    for index, row in enumerate(table[:10]):
        # Columns G..P: name, -, existing %, proposed %, -, -, existing raw,
        # proposed raw, max existing, max proposed.
        assert float(row[6]) == pytest.approx(expected["existing"][index], abs=1e-6)
        assert float(row[7]) == pytest.approx(expected["proposed"][index], abs=1e-6)
        assert float(row[2]) == pytest.approx(
            expected["existing"][index] / INDICATOR_MAX[index] * 100, abs=0.5)
        assert float(row[3]) == pytest.approx(
            expected["proposed"][index] / INDICATOR_MAX[index] * 100, abs=0.5)


# ---------------------------------------------------------------------------
# Scenario schema and Monument Junction calibration
# ---------------------------------------------------------------------------
def test_schema_accepts_optional_block_and_keeps_legacy_scenarios(project_root, toy_scenario):
    legacy = normalise_scenario(toy_scenario)
    assert "healthy_streets" not in legacy

    block = {"indicators": {"units": "raw",
                            "existing": [maximum // 2 for maximum in INDICATOR_MAX],
                            "proposed": list(INDICATOR_MAX)}}
    scenario = normalise_scenario({**toy_scenario, "healthy_streets": block})
    assert scenario["healthy_streets"] == block

    with pytest.raises(ScenarioError):
        normalise_scenario({**toy_scenario, "healthy_streets": {
            "metrics": {"existing": [9] * 31, "proposed": [1] * 31}}})
    assert validate_healthy_streets({"indicators": {"existing": [0] * 10,
                                                   "proposed": [0] * 9}})


def test_monument_scores_come_from_the_pdf(project_root):
    one = load_scenario(project_root / "scenarios" / f"{MONUMENT}.json")
    two = load_scenario(project_root / "scenarios" / f"{MONUMENT_MITIGATED}.json")
    for scenario in (one, two):
        assert "healthy_streets" in scenario
        result = evaluate_healthy_streets(scenario["healthy_streets"])
        assert result["overall"]["existing_pct"] == pytest.approx(44.047619, abs=1e-6)
        assert result["source"] == "indicators"
    r1 = evaluate_healthy_streets(one["healthy_streets"])
    r2 = evaluate_healthy_streets(two["healthy_streets"])
    # The PDF publishes 44 -> 66 for the TfL proposal (rounded).
    assert round(r1["overall"]["existing_pct"]) == 44
    assert round(r1["overall"]["proposed_pct"]) == 66
    assert r1["overall"]["delta_pct"] == pytest.approx(22.380952, abs=1e-5)
    # Option 2 adds the mitigation package, so it must not score below Option 1.
    assert r2["overall"]["proposed_pct"] > r1["overall"]["proposed_pct"]
    assert two["healthy_streets"]["mitigation_deltas"]


def test_uplift_factors_are_bounded_and_monotonic():
    flat = evaluate_healthy_streets({"indicators": {"units": "pct",
                                                   "existing": [50] * 10,
                                                   "proposed": [50] * 10}})
    assert junction_uplift(flat)["walk_weight_factor"] == pytest.approx(1.0)
    assert junction_uplift(flat)["interchange_penalty_factor"] == pytest.approx(1.0)
    big = evaluate_healthy_streets({"indicators": {"units": "pct",
                                                  "existing": [0] * 10,
                                                  "proposed": [100] * 10}})
    uplift = junction_uplift(big)
    assert 0.6 <= uplift["walk_weight_factor"] <= 1.0
    assert 0.5 <= uplift["interchange_penalty_factor"] <= 1.0
    assert uplift["walk_weight_factor"] < junction_uplift(flat)["walk_weight_factor"]


# ---------------------------------------------------------------------------
# Appraisal wiring
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def monument_runs(project_root, tmp_path_factory):
    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result, write_outputs

    runs = {}
    for name in (MONUMENT, MONUMENT_MITIGATED):
        scenario = load_scenario(project_root / "scenarios" / f"{name}.json")
        run = run_model(scenario, use_osm=False)
        result = assemble_result(run)
        out = tmp_path_factory.mktemp(name)
        write_outputs(run, result, out)
        runs[name] = {"scenario": scenario, "run": run, "result": result, "out": out}
    return runs


def test_model_couples_health_uplift_to_active_travel(monument_runs):
    entry = monument_runs[MONUMENT]
    run = entry["run"]
    assert run["healthy_streets"] is not None
    base_values = run["base_model"].values
    scheme_values = run["scheme_model"].values
    assert scheme_values["walk_weight"] < base_values["walk_weight"]
    assert (scheme_values["interchange_penalty_min"]
            < base_values["interchange_penalty_min"])
    assert entry["result"]["healthy_streets"]["overall"]["proposed_pct"] == pytest.approx(
        66.428571, abs=1e-5)


def test_legacy_scenarios_are_unaffected(project_root):
    from imperialtag.model import run_model

    legacy = load_scenario(project_root / "scenarios" / "wlo.json")
    run = run_model(legacy, use_osm=False)
    assert run["healthy_streets"] is None
    assert (run["scheme_model"].values["walk_weight"]
            == run["base_model"].values["walk_weight"])


def test_sdi_ast_report_and_state_carry_the_audit(monument_runs):
    entry = monument_runs[MONUMENT]
    result = entry["result"]
    ast_areas = {row[0]: row for row in result["ast"]["rows"]}
    assert any("Healthy Streets" in row[1] for row in result["ast"]["rows"])
    assert "Healthy Streets" in result["report_markdown"]
    state = json.loads((entry["out"] / "state.json").read_text(encoding="utf-8"))
    assert state["healthy_streets"]["overall"]["proposed_pct"] == pytest.approx(
        66.428571, abs=1e-5)
    # The SDI must be at least as favourable with the junction audit as without.
    from imperialtag.cba import build_sdi
    plain = build_sdi(1.2, 0.0, 3.0, 0.0, 2.0, [])
    with_hs = build_sdi(1.2, 0.0, 3.0, 0.0, 2.0, [],
                        healthy_streets=entry["run"]["healthy_streets"])
    plain_activity = plain["matrix"][0][plain["impacts"].index("Physical activity")]
    hs_activity = with_hs["matrix"][0][with_hs["impacts"].index("Physical activity")]
    assert hs_activity >= plain_activity
    assert ast_areas  # keep the AST map meaningful


def test_web_summary_exposes_healthy_streets(monument_runs):
    from imperialtag.web import _summary_from_result

    summary = _summary_from_result(monument_runs[MONUMENT]["result"])
    hs = summary["healthy_streets"]
    assert hs["existing_pct"] == pytest.approx(44.047619, abs=1e-5)
    assert hs["proposed_pct"] == pytest.approx(66.428571, abs=1e-5)
    assert hs["delta_pct"] == pytest.approx(22.380952, abs=1e-5)

    legacy_summary = _summary_from_result({"kpis": {}, "tables": {}})
    assert legacy_summary["healthy_streets"] is None


def test_unassessed_metrics_are_not_red_flags():
    result = evaluate_healthy_streets({"metrics": {"existing": {}, "proposed": {}}})
    assert result["red_flags"] == []
    assert result["red_flag_status"] == "incomplete"
    assert result["zero_scores"] == {"existing": 0, "proposed": 0}