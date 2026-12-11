"""Latent cycling demand: level of service, cost, propensity and aggregation."""

import pytest

from imperialtag.cycling import (cycle_generalised_cost, cycle_level_of_service,
                                 distance_propensity, latent_cycle_probability,
                                 latent_cycling_demand)


def _zones():
    return [
        {"id": "a", "lon": -0.30, "lat": 51.50},
        {"id": "b", "lon": -0.28, "lat": 51.50},
        {"id": "c", "lon": -0.20, "lat": 51.50},
    ]


# ---------------------------------------------------------------------------
# Supply and cost
# ---------------------------------------------------------------------------
def test_level_of_service_is_length_weighted_and_validates_class():
    all_protected = cycle_level_of_service(
        [{"km": 2.0, "class": "protected"}, {"km": 1.0, "class": "protected"}])
    assert all_protected["quality"] == pytest.approx(1.0)
    assert all_protected["km"] == pytest.approx(3.0)
    assert all_protected["stress_km"] == 0.0

    mixed = cycle_level_of_service([{"km": 3.0, "class": "protected"},
                                    {"km": 1.0, "class": "hostile"}])
    assert mixed["quality"] == pytest.approx((3 * 1.0 + 1 * 0.1) / 4)
    assert mixed["km_by_class"] == {"protected": 3.0, "hostile": 1.0}
    assert mixed["stress_km"] > 0

    with pytest.raises(ValueError):
        cycle_level_of_service([{"km": 1.0, "class": "motorway"}])


def test_generalised_cost_grows_with_distance_and_falls_with_quality():
    vot = 7.0
    short = cycle_generalised_cost(2.0, vot, quality=0.8)
    long = cycle_generalised_cost(6.0, vot, quality=0.8)
    assert long > short
    hostile = cycle_generalised_cost(6.0, vot, quality=0.1)
    protected = cycle_generalised_cost(6.0, vot, quality=1.0)
    assert hostile > protected
    # Time-only floor: 6 km at 15 km/h = 24 min = 0.4 h.
    assert protected >= vot * 0.4 - 1e-9


def test_generalised_cost_rejects_bad_inputs():
    with pytest.raises(ValueError):
        cycle_generalised_cost(-1.0, 7.0)
    with pytest.raises(ValueError):
        cycle_generalised_cost(1.0, 7.0, quality=1.5)


# ---------------------------------------------------------------------------
# Propensity and probability
# ---------------------------------------------------------------------------
def test_distance_propensity_taper():
    assert distance_propensity(2.0) == 1.0
    assert distance_propensity(20.0) == 0.0
    assert distance_propensity(5.0) == pytest.approx((15 - 5) / (15 - 3))
    with pytest.raises(ValueError):
        distance_propensity(-1.0)


def test_cycle_probability_responds_to_cost_and_distance():
    near = latent_cycle_probability(2.0, gc_cycle=1.0, gc_alt=2.0)
    far = latent_cycle_probability(12.0, gc_cycle=1.0, gc_alt=2.0)
    assert near > far
    worse_cycle = latent_cycle_probability(2.0, gc_cycle=6.0, gc_alt=2.0)
    assert near > worse_cycle
    better_alt = latent_cycle_probability(2.0, gc_cycle=1.0, gc_alt=1.2)
    assert better_alt < near
    # No motorised alternative: fall back to the distance propensity.
    assert latent_cycle_probability(2.0, 1.0, float("inf")) == 1.0
    # No cycle alternative: nothing can be latent.
    assert latent_cycle_probability(2.0, float("inf"), 1.0) == 0.0
    with pytest.raises(ValueError):
        latent_cycle_probability(2.0, 1.0, 2.0, lam=0.0)


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------
def test_latent_demand_totals_and_bands_are_consistent():
    zones = _zones()
    trips = {("a", "b"): 100.0, ("a", "c"): 200.0, ("b", "c"): 50.0}
    cycle_costs = {("a", "b"): 1.0, ("a", "c"): 5.0, ("b", "c"): 3.0}
    alt_costs = {("a", "b"): 2.0, ("a", "c"): 6.0, ("b", "c"): 3.2}
    out = latent_cycling_demand(zones, cycle_costs, alt_costs, trips, quality=0.7)
    assert 0.0 < out["latent_trips"] < sum(trips.values())
    assert out["share_of_trips"] == pytest.approx(out["latent_trips"] / 350.0, rel=1e-5)
    assert sum(b["latent"] for b in out["by_distance_band"].values()) == pytest.approx(
        out["latent_trips"], abs=1e-3)
    assert out["met_minutes"] > 0
    assert out["mean_distance_km"] > 0


def test_better_cycle_supply_raises_latent_demand():
    zones = _zones()
    trips = {("a", "b"): 100.0}
    # Same OD, better cycling cost wins more demand.
    low = latent_cycling_demand(zones, {("a", "b"): 4.0}, {("a", "b"): 3.0}, trips)
    high = latent_cycling_demand(zones, {("a", "b"): 1.5}, {("a", "b"): 3.0}, trips)
    assert high["latent_trips"] > low["latent_trips"]


def test_long_trips_contribute_no_latent_demand():
    zones = [
        {"id": "a", "lon": -5.0, "lat": 50.0},
        {"id": "b", "lon": 1.0, "lat": 52.0},
    ]
    out = latent_cycling_demand(zones, {("a", "b"): 1.0}, {("a", "b"): 2.0},
                                {("a", "b"): 10.0})
    assert out["latent_trips"] == 0.0
    assert out["met_minutes"] == 0.0


def test_empty_zones_return_zero():
    out = latent_cycling_demand([], {}, {}, {})
    assert out["latent_trips"] == 0.0
