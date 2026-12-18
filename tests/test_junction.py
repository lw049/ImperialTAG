"""Signalised junction engine: timing, delay, buses, crossings and conflicts."""

import pytest

from imperialtag.junction import (
    Approach,
    Junction,
    SignalStage,
    bus_delay,
    bus_priority,
    conflict_exposure,
    crossing_time,
    gap_acceptance_capacity,
    give_way_approach,
    give_way_delay,
    roundabout,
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



# ---------------------------------------------------------------------------
# Unsignalised junctions: priority streams and roundabout entries
# ---------------------------------------------------------------------------
def test_gap_acceptance_capacity_hand_computed():
    # q=600, tc=4.5, tf=2.5: 600 * exp(-0.75) / (1 - exp(-5/12))
    # = 600 * 0.47236655 / 0.34075936 = 831.730 veh/h.
    assert gap_acceptance_capacity(600) == pytest.approx(831.730, abs=1e-3)


def test_gap_acceptance_capacity_limits():
    import math

    assert gap_acceptance_capacity(0) == math.inf
    caps = [gap_acceptance_capacity(q) for q in (100, 300, 600, 1200)]
    assert caps == sorted(caps, reverse=True)  # more conflict, less capacity
    assert gap_acceptance_capacity(1) < 3600 / 2.5  # tends to the saturation flow
    with pytest.raises(ValueError):
        gap_acceptance_capacity(600, critical_gap_s=0)


def test_give_way_delay_hand_computed():
    # v=400, c=1000, T=0.25: x=0.4; sqrt(0.36 + 3.6*0.4/112.5) = 0.6105735
    # d = 3.6 + 225*(-0.6+0.6105735) + 2.0 = 7.979 s.
    assert give_way_delay(400, 1000) == pytest.approx(7.979, abs=1e-3)
    assert give_way_delay(0, 1000) == 0.0
    assert give_way_delay(400, float("inf")) == 0.0
    assert give_way_delay(400, 0) == float("inf")


def test_give_way_approach_reports_los_and_queue():
    light = give_way_approach(50, 100)
    assert light["los"] == "A"
    assert light["queue_veh"] == pytest.approx(50 * light["delay_s"] / 3600)
    heavy = give_way_approach(1800, 1800)
    assert heavy["degree_of_saturation"] > 1
    assert heavy["los"] == "F"


def test_roundabout_circulating_flow_and_overrides():
    result = roundabout({"north": 400, "east": 300, "south": 200, "west": 100})
    assert result["total_entry_vph"] == 1000
    north = result["entries"]["north"]
    assert north["conflicting_vph"] == 600  # the other three arms
    assert north["capacity_vph"] == pytest.approx(gap_acceptance_capacity(600))
    explicit = roundabout({"north": 400, "east": 300}, circulating={"north": 250})
    assert explicit["entries"]["north"]["conflicting_vph"] == 250
    assert explicit["entries"]["east"]["conflicting_vph"] == 400


def test_give_way_approach_bus_share_hand_computed():
    # q=600, tc=4.5: car capacity 600*exp(-0.75)/(1-exp(-5/12)) = 831.730 veh/h.
    # A bus has tf=2.5*2=5.0, so its capacity is
    # 600*exp(-0.75)/(1-exp(-5/6)) = 501.272 veh/h. Bus flow = 600*0.2 = 120,
    # x=120/501.272=0.23939, 3600/c=7.18173:
    # d = 7.18173 + 225*(-0.76061+sqrt(0.57853+0.01528)) + 5*0.23939
    #   = 7.18173 + 2.24595 + 1.19696 = 10.624 s.
    row = give_way_approach(600, 600, bus_share=0.2)
    assert row["capacity_vph"] == pytest.approx(831.730, abs=1e-3)
    assert row["bus"]["follow_up_s"] == pytest.approx(5.0)
    assert row["bus"]["bus_flow_vph"] == pytest.approx(120.0)
    assert row["bus"]["capacity_vph"] == pytest.approx(501.272, abs=1e-3)
    assert row["bus"]["delay_s"] == pytest.approx(10.624, abs=1e-3)
    assert row["bus"]["los"] == "B"


def test_give_way_approach_bus_pcu_one_is_a_car_and_share_is_clamped():
    row = give_way_approach(600, 600, bus_share=0.2, bus_pcu=1.0)
    assert row["bus"]["follow_up_s"] == pytest.approx(row["follow_up_s"])
    assert row["bus"]["capacity_vph"] == pytest.approx(row["capacity_vph"])
    assert give_way_approach(600, 600, bus_share=1.5)["bus"]["bus_share"] == 1.0


def test_bus_priority_hand_computed():
    # v=600, q=600, share=0.1: bus flow 60, car flow 540, car capacity 831.730.
    # Without priority a bus sits in the whole stream: d(600, 831.730) = 18.287 s.
    # A bus gate has capacity 501.272 (tf=5.0); d(60, 501.272):
    # x=0.11970, 3600/c=7.18173,
    # d = 7.18173 + 225*(-0.88030+sqrt(0.77494+0.00764)) + 5*0.11970
    #   = 7.18173 + 0.97403 + 0.59848 = 8.754 s.
    # Saving = 18.287 - 8.754 = 9.533 s, and cars keep d(540, 831.730) = 15.216 s.
    result = bus_priority(600, 600, 0.1)
    assert result["bus_flow_vph"] == pytest.approx(60.0)
    assert result["general_flow_vph"] == pytest.approx(540.0)
    assert result["bus_capacity_vph"] == pytest.approx(501.272, abs=1e-3)
    assert result["bus_delay_without_priority_s"] == pytest.approx(18.287, abs=1e-3)
    assert result["bus_delay_with_priority_s"] == pytest.approx(8.754, abs=1e-3)
    assert result["delay_saving_s"] == pytest.approx(9.533, abs=1e-3)
    assert result["general_delay_s"] == pytest.approx(15.216, abs=1e-3)


def test_bus_priority_without_buses_saves_nothing():
    result = bus_priority(600, 600, 0.0)
    assert result["bus_flow_vph"] == 0.0
    assert result["bus_delay_without_priority_s"] == 0.0
    assert result["bus_delay_with_priority_s"] == 0.0
    assert result["delay_saving_s"] == 0.0
    assert result["general_delay_s"] == pytest.approx(18.287, abs=1e-3)


def test_give_way_without_conflict_is_not_saturated():
    # No conflicting flow means infinite capacity: no saturation, no delay.
    row = give_way_approach(100, 0)
    assert row["capacity_vph"] == float("inf")
    assert row["degree_of_saturation"] == 0.0
    assert row["delay_s"] == 0.0
    assert row["los"] == "A"
    assert give_way_approach(100, 1000)["degree_of_saturation"] > 0
