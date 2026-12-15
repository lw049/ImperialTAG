"""Tests for TAG M4 proportionality and bespoke uncertainty scenarios."""

import copy

import pytest

from imperialtag.uncertainty import (PROPORTIONALITY_SCALES, SCENARIO_TEMPLATES,
                                    bespoke_scenarios, proportionality_assessment,
                                    scenario_set, scenario_set_summary)

BASE = {
    "discount": {"vintage": "2026", "horizon_years": 60},
    "days_per_year": 300,
    "values": {"vot_commute_hr": 7.0, "purpose_shares": {"commute": 0.5}},
    "appraisal": {
        "capex_m": 1100.0,
        "construction_years": 6,
        "optimism_bias_pct": 40.0,
        "demand_growth_pct_per_year": 1.2,
        "land_use_growth": {"population_pct": 9.0, "employment_pct": 12.0},
    },
}

CAPEX_GRID = [0.0, 10.0, 24.9, 25.0, 100.0, 249.9, 250.0, 1000.0, 5000.0]
SCALE_ORDER = tuple(PROPORTIONALITY_SCALES)


def _index(scale: str) -> int:
    return SCALE_ORDER.index(scale)


def test_proportionality_scales_are_ordered_with_descriptions():
    assert SCALE_ORDER == ("minimal", "standard", "comprehensive")
    assert all(isinstance(text, str) and text for text in PROPORTIONALITY_SCALES.values())


def test_proportionality_scale_is_monotonic_in_capex():
    for risk in ("low", "medium", "high"):
        indices = [_index(proportionality_assessment(capex, risk)["scale"]) for capex in CAPEX_GRID]
        assert indices == sorted(indices), (risk, indices)


def test_proportionality_risk_never_lowers_the_scale():
    for capex in CAPEX_GRID:
        low = _index(proportionality_assessment(capex, "low")["scale"])
        medium = _index(proportionality_assessment(capex, "medium")["scale"])
        high = _index(proportionality_assessment(capex, "high")["scale"])
        assert low <= medium <= high


def test_proportionality_extremes():
    assert proportionality_assessment(1.0, "low")["scale"] == "minimal"
    assert proportionality_assessment(5000.0, "high")["scale"] == "comprehensive"


def test_proportionality_result_shape():
    out = proportionality_assessment(120.0, "medium")
    assert set(out) == {"scale", "rationale", "scenarios_recommended",
                        "sensitivity_recommended", "notes"}
    assert out["scale"] in PROPORTIONALITY_SCALES
    assert isinstance(out["rationale"], str) and out["rationale"]
    assert isinstance(out["notes"], str) and out["notes"]
    assert isinstance(out["sensitivity_recommended"], bool)
    assert out["scenarios_recommended"]
    assert set(out["scenarios_recommended"]) <= set(SCENARIO_TEMPLATES)
    assert out["sensitivity_recommended"] == (out["scale"] != "minimal")


def test_proportionality_rejects_bad_input():
    with pytest.raises(ValueError):
        proportionality_assessment(-1.0)
    with pytest.raises(ValueError):
        proportionality_assessment(10.0, "severe")


def test_templates_are_well_formed():
    for template_id, template in SCENARIO_TEMPLATES.items():
        assert template_id
        assert template["name"] and template["narrative"]
        assert isinstance(template["overrides"], dict) and template["overrides"]


def test_bespoke_scenarios_builds_all_templates_by_default():
    out = bespoke_scenarios(BASE)
    assert [row["id"] for row in out] == list(SCENARIO_TEMPLATES)
    assert all(set(row) == {"id", "name", "narrative", "assumptions"} for row in out)


def test_bespoke_scenarios_subset_and_merging():
    out = bespoke_scenarios(BASE, ["demand_high"])
    assert len(out) == 1
    assumptions = out[0]["assumptions"]
    assert assumptions["appraisal"]["demand_growth_pct_per_year"] == 2.4
    # Untouched keys survive at every depth.
    assert assumptions["appraisal"]["capex_m"] == BASE["appraisal"]["capex_m"]
    assert assumptions["values"]["vot_commute_hr"] == 7.0
    assert assumptions["discount"] == BASE["discount"]


def test_bespoke_scenarios_does_not_mutate_base():
    before = copy.deepcopy(BASE)
    out = bespoke_scenarios(BASE, ["land_use_upside", "policy_change"])
    assert BASE == before
    # Each result owns its nested structures.
    out[0]["assumptions"]["appraisal"]["land_use_growth"]["population_pct"] = 99.0
    out[0]["assumptions"]["values"]["vot_commute_hr"] = 99.0
    assert BASE == before
    assert out[1]["assumptions"]["appraisal"]["land_use_growth"]["population_pct"] == 9.0


def test_bespoke_scenarios_unknown_template():
    with pytest.raises(ValueError):
        bespoke_scenarios(BASE, ["no_such_template"])


def test_scenario_set_summary_statistics_and_robust_flag():
    results = [
        {"id": "a", "name": "A", "bcr": 0.8, "npv_m": -100.0},
        {"id": "b", "name": "B", "bcr": 1.2, "npv_m": 50.0},
        {"id": "c", "name": "C", "bcr": 1.6, "npv_m": 150.0},
        {"id": "d", "name": "D", "bcr": 2.0, "npv_m": 300.0},
    ]
    out = scenario_set_summary(results)
    assert out["count"] == 4
    assert out["bcr"] == {"min": 0.8, "median": 1.4, "max": 2.0, "mean": 1.4}
    assert out["npv_m"] == {"min": -100.0, "median": 100.0, "max": 300.0, "mean": 100.0}
    assert out["worst"] == "a"
    assert out["best"] == "d"
    assert out["below_one"] == ["a"]
    assert out["robust"] is False


def test_scenario_set_summary_robust_when_all_above_one():
    out = scenario_set_summary([
        {"id": "x", "name": "X", "bcr": 1.0, "npv_m": 0.0},
        {"id": "y", "name": "Y", "bcr": 1.5, "npv_m": 10.0},
    ])
    assert out["robust"] is True
    assert out["below_one"] == []


def test_scenario_set_runs_the_model(toy_scenario):
    out = scenario_set(toy_scenario, ["demand_low", "demand_high"])
    assert [row["id"] for row in out["results"]] == ["demand_low", "demand_high"]
    assert out["summary"]["count"] == 2
    assert out["summary"]["robust"] == all(row["bcr"] >= 1.0 for row in out["results"])


def test_scenario_set_applies_the_policy_vot_factor(toy_scenario):
    out = scenario_set(toy_scenario, ["policy_change"])
    assert out["results"][0]["bcr"] > 0
    # The meta key is consumed, not passed to the model as an assumption.
    assert "_vot_factor" not in out["cases"][0]


def test_scenario_set_summary_empty():
    out = scenario_set_summary([])
    assert out["count"] == 0
    assert out["bcr"] == {"min": None, "median": None, "max": None, "mean": None}
    assert out["npv_m"] == {"min": None, "median": None, "max": None, "mean": None}
    assert out["worst"] is None and out["best"] is None
    assert out["below_one"] == []
    assert out["robust"] is False
