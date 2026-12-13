"""Casualty-risk post-processing for the A4.2 accident step."""

import pytest

from imperialtag.cba import build_sdi
from imperialtag.distributional import (gini, observed_casualty_block,
                                       user_group_casualty_risk)


def test_gini_matches_the_known_limits():
    assert gini([1, 1, 1]) == pytest.approx(0.0)
    assert gini([0, 0, 10]) == pytest.approx(2 / 3)
    assert gini([1, 1, 1], weights=[1, 2, 3]) == pytest.approx(0.0)
    assert gini([-5, 1, 1]) == gini([0, 1, 1])


def test_casualty_risk_sketch_from_collisions():
    out = user_group_casualty_risk(
        collisions={"total": 31, "cycle": 20, "pedestrian": 10, "serious": 10},
        cycle={"km": {"scheme_daily": 1000.0}, "casualty_gbp_per_km": 0.06})
    assert out["basis"] == "collision involvement (sketch)"
    assert out["groups"]["Cyclists"]["collisions"] == 20
    assert out["groups"]["Pedestrians"]["collisions"] == 10
    assert out["groups"]["Other road users"]["collisions"] == 1
    shares = sum(row["involvement_share"] for row in out["groups"].values())
    assert shares == pytest.approx(1.0)
    assert sum(row["allocated_serious"] for row in out["groups"].values()) == pytest.approx(10.0)
    assert out["groups"]["Cyclists"]["involvement_per_million_cycle_km"] == pytest.approx(20000.0)
    assert 0.0 <= out["ksi_gini"] <= 1.0


def test_casualty_risk_handles_overlapping_involvement():
    out = user_group_casualty_risk(collisions={"total": 10, "cycle": 8, "pedestrian": 6})
    assert out["overall"]["collisions"] == 14  # 8 + 6 involvement > 10 collisions
    assert out["groups"]["Other road users"]["collisions"] == 0


def test_casualty_risk_prefers_observed_safety_records():
    safety = {"groups": {"pedestrian": {"casualties": 3, "ksi": 1, "exposure": 100.0,
                                       "casualty_rate": 0.03, "ksi_rate": 0.01,
                                       "risk_ratio": 1.5, "ksi_share": 1.0}},
              "overall": {"casualties": 3, "ksi": 1}, "ksi_gini": 0.0}
    out = user_group_casualty_risk(collisions={"total": 99}, safety=safety)
    assert out["basis"] == "observed casualty records"
    assert out["groups"]["pedestrian"]["risk_ratio"] == 1.5
    assert out["ksi_gini"] == 0.0


def test_casualty_risk_without_evidence_is_explicit():
    out = user_group_casualty_risk()
    assert out["basis"] == "unavailable"
    assert out["groups"] == {}
    assert out["overall"] is None


def test_observed_casualty_block_without_exposure_reports_counts():
    block = observed_casualty_block([
        {"group": "Cyclist", "severity": "serious"},
        {"group": "Cyclist", "severity": "slight"},
        {"group": "Pedestrian", "severity": "fatal"},
    ])
    assert block["basis"] == "observed casualty records (no exposure)"
    assert block["groups"]["Cyclist"]["ksi"] == 1
    assert block["overall"]["ksi"] == 2
    assert block["ksi_gini"] >= 0


def test_build_sdi_keeps_existing_keys_and_adds_a42():
    res = build_sdi(1.8, 4.0, 1.0, -5.0, 3.0, [],
                    collisions={"total": 31, "cycle": 20, "pedestrian": 10,
                                "serious": 10})
    for key in ("groups", "impacts", "matrix", "scale", "equity_flags",
                "a42", "user_group_casualty_risk"):
        assert key in res
    assert res["a42"]["unit"].startswith("DfT TAG Unit A4.2")
    assert res["a42"]["matrix"] == res["matrix"]
    assert len(res["matrix"]) == 7 and all(len(row) == 7 for row in res["matrix"])
