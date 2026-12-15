"""Signalised junction engine: timing, delay, buses, crossings and conflicts."""

import pytest

from imperialtag.junction import (
    Approach,
    Junction,
    SignalStage,
    bus_delay,
    conflict_exposure,
    crossing_time,
    simulate_junction,
    validate_junction,
    webster_timing,
)


def _junction(flows=None):
    flows = flows or {}
    approaches = (
        Approach("north", flows.get("north", 500), 1800, bus_share=0.2,
                 pedestrian_crossing_m=10.0, conflicting_with=("east",)),
        Approach("east", flows.get("east", 400), 1800, bus_share=0.2,
                 pedestrian_crossing_m=8.0),
        Approach("south", flows.get("south", 450), 1800, bus_share=0.2),
        Approach("west", flows.get("west", 350), 1800, bus_share=0.2),
    )
    stages = (
        SignalStage("ns", ("north", "south")),
        SignalStage("ew", ("east", "west")),
    )
    return Junction("test", approaches, stages)


def _single(flow, saturation=1800, cycle=None, crossing=0.0):
    approach = Approach("a", flow, saturation, pedestrian_crossing_m=crossing)
    return Junction("one", (approach,), (SignalStage("s", ("a",)),), cycle_s=cycle)


def test_webster_green_times_sum_to_cycle_minus_lost_time():
    junction = _junction()
    timing = webster_timing(junction)
    lost = junction.lost_time_s * len(junction.stages)
    assert timing["lost_time_s"] == pytest.approx(lost)
    assert sum(timing["green_by_stage"].values()) == pytest.approx(
        timing["cycle_s"] - lost)


def test_capacity_increases_with_saturation_flow():
    low = webster_timing(_single(600, saturation=1200))
    high = webster_timing(_single(600, saturation=1800))
    assert high["capacity_vph"]["a"] > low["capacity_vph"]["a"]


def test_queue_and_delay_increase_with_demand():
    junction = _junction()
    low = simulate_junction(junction, {"north": 300, "east": 250,
                                       "south": 280, "west": 220})
    high = simulate_junction(junction, {"north": 700, "east": 600,
                                        "south": 650, "west": 550})
    for approach in ("north", "east", "south", "west"):
        assert high["approaches"][approach]["delay_s"] > low["approaches"][approach]["delay_s"]
        assert high["approaches"][approach]["queue_avg_veh"] > low["approaches"][approach]["queue_avg_veh"]


def test_degree_of_saturation_above_one_raises_delay():
    below = simulate_junction(_single(1000, cycle=60))
    above = simulate_junction(_single(1800, cycle=60))
    assert below["approaches"]["a"]["degree_of_saturation"] < 1.0
    assert above["approaches"]["a"]["degree_of_saturation"] > 1.0
    assert above["approaches"]["a"]["delay_s"] > below["approaches"]["a"]["delay_s"]
    assert above["oversaturated"] is True


def test_bus_delay_exceeds_general_traffic_when_dwell_positive():
    junction = _junction()
    result = simulate_junction(junction)
    buses = bus_delay(junction, result, dwell_s=20.0)
    for approach in ("north", "east", "south", "west"):
        general = result["approaches"][approach]["delay_s"]
        assert buses["approaches"][approach]["total_delay_s"] == pytest.approx(general + 20.0)
        assert buses["approaches"][approach]["total_delay_s"] > general
    assert buses["passenger_delay_hr"] > 0.0
    assert buses["average_bus_delay_s"] > result["average_delay_s"]
    assert bus_delay(junction, result, bus_share=0.0)["bus_flow_vph"] == 0.0


def test_crossing_wait_bounded_by_red_time_and_grows_with_cycle():
    short = crossing_time(_single(500, cycle=60, crossing=10.0))
    long = crossing_time(_single(500, cycle=120, crossing=10.0))
    quick, slow = short["crossings"][0], long["crossings"][0]
    assert 0.0 <= quick["average_wait_s"] <= quick["red_s"] <= short["cycle_s"]
    assert quick["max_wait_s"] == pytest.approx(quick["red_s"])
    assert slow["average_wait_s"] > quick["average_wait_s"]
    assert slow["max_wait_s"] > quick["max_wait_s"]


def test_conflict_exposure_zero_without_conflict_and_positive_with_conflict():
    junction = _junction()
    exposure = conflict_exposure(junction, window_h=0.25)
    assert exposure["matrix"]["north"]["south"] == 0.0
    assert exposure["matrix"]["south"]["north"] == 0.0
    assert exposure["matrix"]["north"]["east"] == pytest.approx(500 * 400 * 0.25)
    assert exposure["matrix"]["east"]["north"] == pytest.approx(500 * 400 * 0.25)
    assert exposure["ranked"][0]["exposure"] > 0
    assert not exposure["loading_conflicts"]


def test_conflict_exposure_flags_movements_loaded_together():
    junction = Junction(
        "bad",
        (Approach("north", 500, 1800, conflicting_with=("east",)),
         Approach("east", 400, 1800)),
        (SignalStage("mix", ("north", "east")),),
    )
    flags = conflict_exposure(junction)["loading_conflicts"]
    assert [flag["reason"] for flag in flags] == ["conflicting movements"]


def test_validation_catches_bad_stage_reference():
    junction = Junction("bad", (Approach("north", 500, 1800),),
                        (SignalStage("s", ("ghost",)),))
    errors = validate_junction(junction)
    assert any("ghost" in error for error in errors)
    assert any("north" in error and "served by no stage" in error for error in errors)


def test_validation_catches_duplicate_and_negative_inputs():
    junction = Junction("bad", (Approach("a", -10, 0), Approach("a", 500, 1800)),
                        (SignalStage("s", ("a",)),))
    errors = validate_junction(junction)
    assert any("duplicate approach id" in error for error in errors)
    assert any("flow_vph" in error for error in errors)
    assert any("saturation_vph" in error for error in errors)


def test_validation_accepts_a_valid_junction():
    assert validate_junction(_junction()) == []


def test_derived_cycle_never_starves_a_stage_below_its_minimum_green():
    approaches = tuple(Approach(f"a{i}", 50, 1800) for i in range(5))
    stages = tuple(SignalStage(f"s{i}", (f"a{i}",), min_green_s=30.0)
                   for i in range(5))
    junction = Junction("min-green", approaches, stages)
    assert validate_junction(junction) == []
    timing = webster_timing(junction)
    assert timing["cycle_s"] >= timing["lost_time_s"] + 5 * 30.0
    for stage in stages:
        assert timing["green_by_stage"][stage.id] >= stage.min_green_s


def test_rounding_shortfall_still_honours_the_minimum_green():
    # 8.0 - 0.1 rounds below 7.9, so the available green is one ulp short of the
    # minimum; the split must return the minimum rather than scale it down.
    junction = Junction("ulp", (Approach("a", 100, 1800),),
                        (SignalStage("s", ("a",), min_green_s=7.9),),
                        lost_time_s=0.1, cycle_s=8.0)
    timing = webster_timing(junction)
    assert timing["green_by_stage"]["s"] == 7.9

