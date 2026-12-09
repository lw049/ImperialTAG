"""Regression tests for the repository audit fixes."""

import math

import numpy as np
import pytest

from imperialtag.cba import discount_factors, monte_carlo
from imperialtag.config import normalise_scenario, template_scenario, validate_scenario
from imperialtag.distribution import trip_ends
from imperialtag.lutm import run_lutm
from imperialtag.model import run_model
from imperialtag.reporting import _html_table, assemble_result


def test_zone_totals_must_be_non_negative():
    scenario = template_scenario("Negative")
    scenario["zones"][0]["population"] = -1
    assert any("population" in error for error in validate_scenario(scenario))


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
