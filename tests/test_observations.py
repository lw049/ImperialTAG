"""Observed-data schemas: one valid and one invalid record per source."""

import math

import pytest

from imperialtag.observations import (OBSERVATION_SCHEMAS, conflict_severity,
                                      normalise_observations, observation_kinds,
                                      parse_timestamp, time_to_collision)

VALID = {
    "ltds": {"household_id": "h1", "person_id": "p1", "trip_id": "t1",
             "mode": "bus", "purpose": "commute", "origin": "o1",
             "destination": "d1", "depart_min": 500, "arrive_min": 530,
             "distance_km": 7.5},
    "link_counts": {"link_id": "z0->z1", "count": 420, "period": "am_peak",
                    "minutes": 60},
    "stated_preference": {"respondent_id": "r1", "task_id": "k1",
                          "alternative_id": "a1", "chosen": True,
                          "travel_time_min": 22, "cost_gbp": 3.2,
                          "attributes": {"headway_min": 10}},
    "turning_counts": {"site_id": "s1", "approach": "north",
                       "movement": "left", "period": "am_peak", "count": 140},
    "signal_timings": {"junction_id": "j1", "stage_id": "st1",
                       "cycle_s": 90, "green_s": 40, "lost_time_s": 5},
    "conflict_sensor": {"sensor_id": "c1", "timestamp": "2026-12-10T08:00:00Z",
                        "road_user_a": "cycle", "road_user_b": "car",
                        "proximity_m": 6.0, "speed_a_kmh": 18.0,
                        "speed_b_kmh": 25.0, "conflict_type": "crossing"},
    "ibus_avl": {"vehicle_id": "v1", "route_id": "11", "trip_id": "tr1",
                 "stop_id": "st1", "timestamp": "2026-12-10T08:00:00Z",
                 "lon": -0.09, "lat": 51.51},
    "gps": {"device_id": "g1", "timestamp": "2026-12-10T08:00:00Z",
            "lon": -0.1, "lat": 51.5, "speed_kmh": 12.0},
    "active_counts": {"site_id": "a1", "timestamp": "2026-12-10T08:00:00Z",
                      "mode": "cycle", "count": 17, "interval_min": 15},
}


def test_registry_covers_every_checklist_source():
    kinds = set(observation_kinds())
    assert kinds == set(OBSERVATION_SCHEMAS)
    assert {"ltds", "link_counts", "stated_preference", "turning_counts",
            "signal_timings", "conflict_sensor", "ibus_avl", "gps",
            "active_counts"} <= kinds


@pytest.mark.parametrize("kind", sorted(VALID))
def test_each_kind_accepts_a_valid_record(kind):
    out = normalise_observations(kind, [VALID[kind]])
    assert out["valid"] == 1, out["errors"]
    assert out["count"] == 1
    assert out["records"][0]


def test_missing_required_field_is_reported():
    out = normalise_observations("ltds", [{"household_id": "h1"}])
    assert out["valid"] == 0
    fields = {e["field"] for e in out["errors"]}
    assert {"person_id", "trip_id", "mode"} <= fields


def test_ltds_rejects_unknown_mode_and_time_travel():
    bad_mode = dict(VALID["ltds"], mode="hovercraft")
    assert normalise_observations("ltds", [bad_mode])["valid"] == 0
    backwards = dict(VALID["ltds"], depart_min=530, arrive_min=500)
    out = normalise_observations("ltds", [backwards])
    assert out["valid"] == 0
    assert any(e["field"] == "arrive_min" for e in out["errors"])


def test_signal_stage_cannot_exceed_cycle():
    bad = dict(VALID["signal_timings"], green_s=88, lost_time_s=5)
    out = normalise_observations("signal_timings", [bad])
    assert out["valid"] == 0
    assert out["errors"][0]["field"] == "green_s"


def test_active_counts_only_accept_cycle_or_pedestrian():
    bad = dict(VALID["active_counts"], mode="car")
    assert normalise_observations("active_counts", [bad])["valid"] == 0


def test_gps_lat_lon_ranges_are_enforced():
    bad = dict(VALID["gps"], lat=123.0)
    out = normalise_observations("gps", [bad])
    assert out["valid"] == 0
    assert any(e["field"] == "lat" for e in out["errors"])


def test_unknown_kind_raises():
    with pytest.raises(ValueError):
        normalise_observations("telepathy", [])


def test_ttc_and_severity_bands():
    assert time_to_collision(10.0, 36.0, 0.0) == pytest.approx(1.0)
    assert math.isinf(time_to_collision(10.0, 0.0, 0.0))
    assert conflict_severity(1.0) == "severe"
    assert conflict_severity(2.0) == "moderate"
    assert conflict_severity(5.0) == "minor"
    with pytest.raises(ValueError):
        time_to_collision(-1.0, 10.0, 10.0)


def test_timestamp_parser():
    assert parse_timestamp("2026-12-10T08:00:00Z").year == 2026
    with pytest.raises(ValueError):
        parse_timestamp("not a timestamp")
