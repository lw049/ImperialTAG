"""Junction capacity restraint: capacities, cost factors and Link updates."""

import math

import pytest

from imperialtag.assignment import Link
from imperialtag.junction import (
    Approach,
    Junction,
    SignalStage,
    apply_capacity_restraint,
    approach_capacity,
    capacity_restraint,
    webster_timing,
)


def _single(flow, saturation=1800, cycle=60):
    approach = Approach("a", flow, saturation)
    return Junction("one", (approach,), (SignalStage("s", ("a",)),), cycle_s=cycle)


def test_capacity_falls_as_flow_rises():
    low = capacity_restraint(_single(400))
    high = capacity_restraint(_single(1600))
    assert (high["approaches"]["a"]["effective_capacity_vph"]
            < low["approaches"]["a"]["effective_capacity_vph"])


def test_delay_and_cost_factor_increase_monotonically():
    rows = [approach_capacity(_single(flow))["a"] for flow in (200, 600, 1000, 1400)]
    delays = [row["delay_s"] for row in rows]
    factors = [row["cost_factor"] for row in rows]
    assert delays == sorted(delays) and len(set(delays)) == len(delays)
    assert factors == sorted(factors) and len(set(factors)) == len(factors)


def test_saturation_flags_at_high_demand():
    low = capacity_restraint(_single(800))
    high = capacity_restraint(_single(2000))
    assert low["oversaturated"] is False
    assert high["oversaturated"] is True
    assert high["approaches"]["a"]["degree_of_saturation"] > 1.0


def test_raw_degree_of_saturation_is_reported_uncapped():
    timing = webster_timing(_single(2000))
    row = approach_capacity(_single(2000), timing)["a"]
    assert row["degree_of_saturation"] == pytest.approx(2000 / timing["capacity_vph"]["a"])
    assert row["degree_of_saturation"] > 1.0
    # Delay is finite because the formula caps v/c, but the raw ratio is not hidden.
    assert math.isfinite(row["delay_s"])


def test_restraint_converges():
    result = capacity_restraint(_single(1200))
    assert result["converged"] is True
    assert 0 < result["iterations"] <= 20
    row = result["approaches"]["a"]
    assert row["assigned_vph"] == pytest.approx(
        min(row["demand_vph"], row["effective_capacity_vph"]), abs=0.01)
    assert result["total_delay_veh_h"] > 0


def test_apply_capacity_restraint_does_not_mutate_links():
    links = [Link("a", "n1", "j", t0=2.0, capacity=1800.0),
             Link("b", "n2", "j", t0=3.0, capacity=900.0)]
    before = [(link.t0, link.capacity) for link in links]
    out = apply_capacity_restraint(links, {"a": 1.5, "b": 2.0})
    assert [(link.t0, link.capacity) for link in links] == before
    assert out is not links and out[0] is not links[0]
    assert [link.t0 for link in out] == [3.0, 6.0]
    assert [link.capacity for link in out] == [1800.0, 900.0]


def test_apply_capacity_restraint_matches_head_node_and_defaults_to_one():
    link = Link("x", "n1", "a", t0=2.0, capacity=1800.0)
    untouched = Link("y", "n3", "j", t0=4.0, capacity=1200.0)
    out = apply_capacity_restraint([link, untouched], {"a": 2.0})
    assert out[0].t0 == 4.0
    assert out[1].t0 == 4.0
    assert apply_capacity_restraint([link], {"a": 0.5})[0].t0 == 2.0  # factors below 1 -> 1


def test_zero_flow_approach_has_unit_cost_factor():
    row = approach_capacity(_single(0))["a"]
    assert row["delay_s"] == 0.0
    assert row["cost_factor"] == 1.0
    assert row["degree_of_saturation"] == 0.0
    restrained = capacity_restraint(_single(0))["approaches"]["a"]
    assert restrained["cost_factor"] == 1.0
    assert restrained["effective_capacity_vph"] == pytest.approx(row["capacity_vph"])


def test_junction_restraint_reaches_the_assignment(toy_scenario):
    import copy

    from imperialtag.model import run_model

    base = run_model(toy_scenario, use_osm=False)["assignment"]
    assert base["junction_restraint"]["enabled"] is False

    scenario = copy.deepcopy(toy_scenario)
    zone_ids = [zone["id"] for zone in scenario["zones"]]
    scenario["junction"] = {
        "id": "test-junction",
        "approaches": [{"id": z, "flow_vph": 1200, "saturation_vph": 1800}
                       for z in zone_ids],
        "stages": [{"id": f"stage-{z}", "movements": [z], "min_green_s": 8}
                   for z in zone_ids],
    }
    block = run_model(scenario, use_osm=False)["assignment"]["junction_restraint"]
    assert block["enabled"]
    assert block["cost_factors"]
    assert block["links_restrained"] >= 1
