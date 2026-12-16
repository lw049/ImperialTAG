"""Regression tests for the repository audit fixes."""

import hashlib
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from imperialtag.cba import discount_factors, monte_carlo
from imperialtag.config import (MAX_ZONES, ScenarioError, apply_overrides, load_scenario,
                                normalise_scenario, resolve_scenario_path, save_scenario,
                                scenario_services, template_scenario, validate_scenario)
from imperialtag.distribution import trip_ends
from imperialtag.lutm import run_lutm
from imperialtag.model import run_model
from imperialtag.reporting import _html_table, assemble_result
from imperialtag.spatial import dijkstra


def test_zone_totals_must_be_non_negative():
    scenario = template_scenario("Negative")
    scenario["zones"][0]["population"] = -1
    assert any("population" in error for error in validate_scenario(scenario))


def test_malformed_optional_values_are_rejected():
    scenario = template_scenario("Bad land")
    scenario["assumptions"] = {"appraisal": {"land_use_growth": {"population_pct": "high"}}}
    assert any("land_use_growth.population_pct" in e for e in validate_scenario(scenario))
    scenario = template_scenario("Bad shares")
    scenario["assumptions"] = {"values": {"purpose_shares": {"commute": "x"}}}
    assert any("purpose_shares.commute" in e for e in validate_scenario(scenario))
    scenario = template_scenario("Bad published")
    scenario["healthy_streets"] = {"indicators": {"existing": [0] * 10, "proposed": [0] * 10},
                                   "published_overall": {"change_pp": "up"}}
    assert any("published_overall.change_pp" in e for e in validate_scenario(scenario))


@pytest.mark.parametrize("field", ["walk_speed_kmh", "car_speed_kmh"])
def test_zero_speeds_are_rejected(field):
    scenario = template_scenario("Speed")
    scenario["assumptions"] = {"values": {field: 0}}
    assert any(field in error for error in validate_scenario(scenario))


def test_horizon_is_capped():
    scenario = template_scenario("Horizon")
    scenario["assumptions"] = {"discount": {"horizon_years": 10_000_000}}
    assert any("horizon_years" in error for error in validate_scenario(scenario))


def test_zero_employment_zone_still_runs():
    scenario = normalise_scenario(template_scenario("Dormitory"))
    scenario["zones"][0]["employment"] = 0
    result = assemble_result(run_model(scenario))
    assert math.isfinite(result["kpis"]["bcr"])


def test_trip_ends_keep_support_with_zero_attraction():
    zones = [{"id": "a", "population": 100, "employment": 0},
             {"id": "b", "population": 100, "employment": 500}]
    values = normalise_scenario(template_scenario("Ends"))["assumptions"]["values"]
    O, D = trip_ends(zones, "commute", values)
    assert (O > 0).all() and (D > 0).all()


def test_monte_carlo_handles_all_infinite_bcr():
    streams = {"user": np.full(60, 1e6), "revenue": np.zeros(60),
               "externality": np.zeros(60), "capex": np.zeros(60),
               "opex": np.zeros(60), "optimism_bias": 0.4}
    mc = monte_carlo(streams, discount_factors(), draws=50)
    assert mc["prob_bcr_gt_1"] == 1.0
    assert mc["p50"] == math.inf


def test_lutm_years_are_bounded():
    with pytest.raises(ValueError):
        run_lutm([], lambda zones: {}, years=1_000_000)


def test_markdown_table_keeps_escaped_pipe_in_one_cell():
    html = _html_table(["| A | B |", "| :--- | :--- |", "| x\\|y | z |"])
    assert "<td>x|y</td>" in html


def test_untracked_dataset_file_is_adopted(project_root, tmp_path):
    from imperialtag.data_pipeline import load_dataset

    cache = tmp_path / "data" / "cache"
    cache.mkdir(parents=True)
    target = cache / "naptan_london.csv"
    shutil.copy(project_root / "data" / "cache" / "naptan_london.csv", target)
    before = hashlib.sha256(target.read_bytes()).hexdigest()
    rows = load_dataset("naptan", root=tmp_path)
    after = hashlib.sha256(target.read_bytes()).hexdigest()
    entry = json.loads((cache / "manifest.json").read_text(encoding="utf-8"))["datasets"]["naptan"]
    assert before == after
    assert entry["status"] == "adopted"
    assert entry["records"] == len(rows)


def test_non_canonical_scenario_file_resolves(project_root, tmp_path, monkeypatch):
    from imperialtag.web import _existing_scenario_file, clone_scenario

    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    shutil.copy(project_root / "scenarios" / "monument_junction.json",
                scenarios / "monument_junction.json")
    monkeypatch.setenv("IMPERIALTAG_SCENARIOS", str(scenarios))
    assert _existing_scenario_file("monument-junction") == scenarios / "monument_junction.json"
    cloned = clone_scenario("monument-junction", {"slug": "mon-copy"})
    assert cloned["slug"] == "mon-copy"
    assert (scenarios / "mon-copy.json").is_file()


@pytest.mark.parametrize("field,value", [
    ("vot_business_hr", -1.0), ("vot_commute_hr", -7.0), ("vot_leisure_hr", -0.5),
    ("car_occupancy", 0.0),
])
def test_invalid_values_of_time_and_occupancy_are_rejected(field, value):
    scenario = template_scenario("Bad value")
    scenario["assumptions"] = {"values": {field: value}}
    assert any(field in error for error in validate_scenario(scenario))


@pytest.mark.parametrize("field,value", [
    ("vot_commute_hr", float("inf")), ("car_occupancy", float("nan")),
])
def test_non_finite_value_assumptions_are_rejected(field, value):
    scenario = template_scenario("Infinite value")
    scenario["assumptions"] = {"values": {field: value}}
    assert any("finite" in error for error in validate_scenario(scenario))


@pytest.mark.parametrize("field,value", [
    ("rate_1", -1.0), ("rate_2", -1.5), ("switch_year", -1.0),
    ("rate_1", float("inf")), ("switch_year", float("nan")),
])
def test_invalid_discount_assumptions_are_rejected(field, value):
    scenario = template_scenario("Bad discount")
    scenario["assumptions"] = {"discount": {field: value}}
    assert any(field in error for error in validate_scenario(scenario))


def test_single_zone_scenario_is_rejected():
    scenario = template_scenario("One zone")
    scenario["zones"] = scenario["zones"][:1]
    assert any("two zones" in error for error in validate_scenario(scenario))


def test_dijkstra_rejects_negative_edge_weight():
    with pytest.raises(ValueError):
        dijkstra({"a": [("b", -1.0)], "b": []}, {"a": 0.0})


def test_bypassed_stop_drops_service_when_fewer_than_two_stops_remain():
    scenario = template_scenario("Bypass")
    scenario["stations"][1]["bypassed"] = True
    base = {sv["id"]: sv for sv in scenario_services(scenario, "base")}
    scheme = {sv["id"]: sv for sv in scenario_services(scenario, "scheme")}
    assert base["existing-bus"]["stops"] == ["S1", "S2"]
    assert "existing-bus" not in scheme


def test_directory_scenario_path_is_rejected(tmp_path):
    with pytest.raises(ScenarioError):
        resolve_scenario_path(tmp_path, root=tmp_path)


def test_malformed_scenario_json_raises_scenario_error(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(ScenarioError, match="broken.json"):
        load_scenario(path)


def test_invalid_utf8_scenario_raises_scenario_error(tmp_path):
    path = tmp_path / "binary.json"
    path.write_bytes(b'{"name": "\xff"}')
    with pytest.raises(ScenarioError, match="binary.json"):
        load_scenario(path)


def test_dijkstra_rejects_negative_edge_on_unreachable_node():
    # The node is never settled from this source, so an in-loop check would miss it.
    with pytest.raises(ValueError):
        dijkstra({"a": [], "b": [("c", -1.0)]}, {"a": 0.0})


@pytest.mark.parametrize("slug", ["../escape", "C:/Windows/x", "UPPER", "a b", "-leading", ""])
def test_invalid_slugs_are_rejected(slug):
    scenario = template_scenario("Slug")
    scenario["slug"] = slug
    assert any("slug" in error for error in validate_scenario(scenario))


def test_zone_cap_is_enforced():
    scenario = template_scenario("Big")
    template_zone = scenario["zones"][0]
    scenario["zones"] = [dict(template_zone, id=f"z{i}") for i in range(MAX_ZONES + 1)]
    assert any("at most" in error for error in validate_scenario(scenario))


def test_non_object_scenario_documents_are_rejected():
    for document in ([], None, "x"):
        with pytest.raises(ScenarioError, match="JSON object"):
            normalise_scenario(document)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_non_finite_overrides_are_rejected(value):
    with pytest.raises(ScenarioError, match="finite"):
        apply_overrides(template_scenario("Override"), {"fare_factor": value})


def test_wrong_typed_optional_blocks_are_rejected():
    typed = template_scenario("Types")
    typed["assumptions"] = {"appraisal": {"land_use_growth": None}}
    assert any("land_use_growth" in error for error in validate_scenario(typed))
    cases = template_scenario("Cases")
    cases["cases"] = "economic"
    assert any("cases" in error for error in validate_scenario(cases))


def test_save_scenario_does_not_reuse_a_predictable_tmp_file(tmp_path):
    trap = tmp_path / "sc.json.tmp"
    trap.write_text("do not touch", encoding="utf-8")
    save_scenario(template_scenario("Atomic"), tmp_path / "sc.json")
    assert trap.read_text(encoding="utf-8") == "do not touch"
    assert (tmp_path / "sc.json").is_file()

def test_paths_fall_back_to_the_working_directory(monkeypatch, tmp_path):
    from imperialtag import config, data_pipeline

    monkeypatch.delenv("IMPERIALTAG_SCENARIOS", raising=False)
    monkeypatch.delenv("IMPERIALTAG_DATA", raising=False)
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path / "not-a-checkout")
    monkeypatch.setattr(data_pipeline, "PROJECT_ROOT", tmp_path / "not-a-checkout")
    monkeypatch.chdir(tmp_path)
    assert config.scenarios_dir() == tmp_path / "scenarios"
    assert config.outputs_dir() == tmp_path / "outputs"
    assert data_pipeline.data_dir() == tmp_path / "data" / "cache"

@pytest.mark.parametrize("schedule", [
    [[20, 0.05], [10, 0.04]], [[10, -2]], [[10, "x"]], "nope", [],
])
def test_invalid_discount_schedules_are_rejected(schedule):
    scenario = template_scenario("Bad schedule")
    scenario["assumptions"] = {"discount": {"schedule": schedule}}
    assert any("schedule" in error for error in validate_scenario(scenario))


def test_valid_schedule_and_invalid_vintage():
    scenario = template_scenario("Schedule")
    scenario["assumptions"] = {"discount": {"schedule": [[10, 0.05], [30, 0.04]]}}
    assert validate_scenario(scenario) == []
    scenario["assumptions"] = {"discount": {"vintage": "bogus"}}
    assert any("vintage" in error for error in validate_scenario(scenario))