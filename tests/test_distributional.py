"""TAG A4.2 SDI post-processing: screening, severity and casualty risk."""

import pytest

from imperialtag.cba import SDI_SCALE, build_sdi
from imperialtag.distributional import (SEVERITY_SCALE, observed_casualty_block,
                                       screen_impacts, severity_label,
                                       severity_score, user_group_casualty_risk)


def test_severity_scale_matches_the_sdi_scale():
    assert SEVERITY_SCALE == SDI_SCALE


@pytest.mark.parametrize("value,expected", [
    (0.0, 0), (0.49, 0), (0.5, 1), (1.49, 1), (1.5, 2), (2.49, 2),
    (2.5, 3), (9.0, 3), (-0.5, -1), (-1.5, -2), (-2.5, -3), (-9.0, -3),
])
def test_severity_bands(value, expected):
    assert severity_score(value) == expected
    assert severity_label(value) == SEVERITY_SCALE[expected]


def test_screening_uses_spread_and_magnitude():
    groups = {"flat": [0.2, 0.2, 0.2, 0.2],
              "spread": [0.0, 0.2, 0.4, 1.2],
              "large": [1.4, 1.4, 1.4, 1.4]}
    out = screen_impacts(groups)
    assert out["impacts"]["flat"]["screened"] is False
    assert out["impacts"]["spread"]["screened"] is True
    assert "spread" in out["impacts"]["spread"]["reason"]
    assert out["impacts"]["large"]["screened"] is True
    assert set(out["assessed"]) == {"spread", "large"}
    assert out["screened_out"] == ["flat"]


def test_screening_thresholds_are_configurable():
    out = screen_impacts({"x": [0.0, 0.4, 0.8]}, spread_threshold=1.0,
                         magnitude_threshold=2.0)
    assert out["impacts"]["x"]["screened"] is False
    out = screen_impacts({"x": [0.0, 0.4, 0.8]}, spread_threshold=0.5)
    assert out["impacts"]["x"]["screened"] is True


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


CASUALTY_RECORDS = [
    {"group": "Cyclist", "severity": "serious"},
    {"group": "Cyclist", "severity": "slight"},
    {"group": "Pedestrian", "severity": "fatal"},
    {"group": "Pedestrian", "severity": "slight"},
]


def test_observed_casualty_block_without_exposure_is_documented():
    out = observed_casualty_block(CASUALTY_RECORDS)
    assert out["basis"] == "observed casualty records (no exposure)"
    assert out["groups"]["Cyclist"]["casualties"] == 2
    assert out["groups"]["Cyclist"]["ksi"] == 1
    assert out["groups"]["Pedestrian"]["ksi_share"] == pytest.approx(0.5)
    assert out["overall"] == {"casualties": 4, "ksi": 2, "exposure": None,
                              "casualty_rate": None, "ksi_rate": None}
    assert 0.0 <= out["ksi_gini"] <= 1.0
    assert any("exposure" in note for note in out["notes"])


def test_observed_casualty_block_with_exposure_computes_rates():
    out = observed_casualty_block(CASUALTY_RECORDS,
                                  {"Cyclist": 1000.0, "Pedestrian": 500.0})
    assert out["basis"] == "observed casualty records"
    assert out["groups"]["Cyclist"]["casualty_rate"] == pytest.approx(0.002)
    assert out["groups"]["Pedestrian"]["ksi_rate"] == pytest.approx(0.002)
    assert out["overall"]["casualties"] == 4


def test_observed_casualty_block_without_records_is_unavailable():
    out = observed_casualty_block([])
    assert out["basis"] == "unavailable"
    assert out["groups"] == {}


def test_build_sdi_carries_casualty_risk_into_a42():
    sketch = build_sdi(1.2, 0.0, 0.0, 0.0, 0.0, [],
                       collisions={"total": 4, "cycle": 2, "pedestrian": 1})
    assert sketch["a42"]["casualty_risk"]["basis"] == "collision involvement (sketch)"
    safety = {"groups": {"pedestrian": {"casualties": 2, "ksi": 1, "exposure": 10.0,
                                       "casualty_rate": 0.2, "ksi_rate": 0.1,
                                       "risk_ratio": 2.0, "ksi_share": 1.0}},
              "overall": {"casualties": 2, "ksi": 1}, "ksi_gini": 0.0}
    observed = build_sdi(1.2, 0.0, 0.0, 0.0, 0.0, [], safety=safety)
    assert observed["a42"]["casualty_risk"]["basis"] == "observed casualty records"
    assert observed["a42"]["summary"]["casualty_risk_basis"] == "observed casualty records"
    assert observed["user_group_casualty_risk"]["basis"] == "observed casualty records"


def test_build_sdi_keeps_existing_keys_and_adds_a42():
    res = build_sdi(1.8, 4.0, 1.0, -5.0, 3.0, [],
                    collisions={"total": 31, "cycle": 20, "pedestrian": 10,
                                "serious": 10})
    for key in ("groups", "impacts", "matrix", "scale", "equity_flags"):
        assert key in res
    assert res["a42"]["unit"].startswith("DfT TAG Unit A4.2")
    assert set(res["group_screening"]["impacts"]) == set(res["impacts"])
    assert set(res["severity"]) == set(res["groups"])
    assert res["user_group_casualty_risk"]["basis"] == "collision involvement (sketch)"
    assert len(res["matrix"]) == 7 and all(len(row) == 7 for row in res["matrix"])


def test_build_sdi_matrix_is_unchanged_by_the_a42_block():
    # The matrix must stay the seven-point product of the clipped base scores.
    plain = build_sdi(1.2, 0.0, 3.0, 0.0, 2.0, [])
    with_data = build_sdi(1.2, 0.0, 3.0, 0.0, 2.0, [],
                          collisions={"total": 31, "cycle": 20, "pedestrian": 10})
    assert plain["matrix"] == with_data["matrix"]
