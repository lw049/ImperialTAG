"""Scenario-configurable nested-logit nest tree."""

import pytest

from imperialtag.config import validate_scenario
from imperialtag.model import run_model
from imperialtag.nested_logit import DEFAULT_NESTS, resolve_nests


def test_default_nest_tree():
    assert resolve_nests() == DEFAULT_NESTS
    assert resolve_nests({"nest_mu": 0.5}) == DEFAULT_NESTS


def test_custom_nest_tree_from_values():
    values = {"nests": {"motorised": ["rail", "bus", "car"], "active": ["cycle"]}}
    assert resolve_nests(values) == {"motorised": ("rail", "bus", "car"),
                                     "active": ("cycle",)}


def test_duplicate_mode_and_empty_nest_are_rejected():
    with pytest.raises(ValueError, match="appears in nests"):
        resolve_nests({"nests": {"a": ["rail"], "b": ["rail"]}})
    with pytest.raises(ValueError, match="empty"):
        resolve_nests({"nests": {"a": []}})
    with pytest.raises(ValueError, match="object"):
        resolve_nests({"nests": ["rail"]})


def test_scenario_validation_reports_bad_nests(toy_scenario):
    bad = dict(toy_scenario)
    bad["assumptions"] = {
        **toy_scenario["assumptions"],
        "values": {**toy_scenario["assumptions"]["values"],
                   "nests": {"a": ["rail"], "b": ["rail"]}},
    }
    errors = validate_scenario(bad)
    assert any("nests" in error for error in errors)


def test_run_model_and_trace_use_the_configured_nests(toy_scenario):
    scenario = dict(toy_scenario)
    scenario["assumptions"] = {
        **toy_scenario["assumptions"],
        "values": {**toy_scenario["assumptions"]["values"],
                   "nests": {"motorised": ["rail", "bus", "car"],
                             "active": ["cycle"]}},
    }
    run = run_model(scenario, use_osm=False)
    report = run["appraisal"]["advanced"]["nested_logit"]
    assert report["nests"] == {"motorised": ["rail", "bus", "car"],
                               "active": ["cycle"]}
    trace = run["appraisal"]["advanced"]["inspector"]["trace"]
    assert trace is not None
    nest_step = next(step for step in trace["steps"] if step["id"] == "nests")
    assert nest_step["inputs"]["nests"] == {"motorised": ["rail", "bus", "car"],
                                            "active": ["cycle"]}
