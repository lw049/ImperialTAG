"""Safety and equity estimators, checked against hand-computed values.

Every expected number is worked out by hand in the comment above it rather
than copied from the implementation.
"""

import math

import pytest

from imperialtag.safety import (
    casualty_risk,
    empirical_bayes_before_after,
    near_miss_analysis,
    near_miss_before_after,
    normalise_stats19,
)


# ---------------------------------------------------------------------------
# Empirical Bayes before-after
# ---------------------------------------------------------------------------
def test_eb_weight_half_shrinks_toward_spf():
    # k=0.02, spf=50 -> w = 1/(1+1) = 0.5; m_b = 0.5*50 + 0.5*20 = 35.
    # r = 200/200 = 1 -> m_a = 35; var(m_b)=0.5*35=17.5, var(m_a)=17.5.
    # theta = (20/35) / (1 + 17.5/35^2) = 0.5633802817.
    result = empirical_bayes_before_after(20, 20, 200, 200, 50, 0.02)
    assert result["eb_weight"] == pytest.approx(0.5)
    assert result["expected_before"] == pytest.approx(35.0)
    assert result["comparison_ratio"] == pytest.approx(1.0)
    assert result["expected_after"] == pytest.approx(35.0)
    assert result["index_of_effectiveness"] == pytest.approx(0.563380, abs=1e-6)
    assert result["reduction_pct"] == pytest.approx(43.6620, abs=1e-3)
    assert result["potential_reduction"] == pytest.approx(15.0)
    # z = (20-35)/sqrt(35) = -2.535; fewer collisions than expected.
    assert result["poisson_z"] == pytest.approx(-15 / math.sqrt(35))
    assert result["p_value"] < 0.05


def test_eb_comparison_group_worsening_raises_expected_after():
    # Same site, comparison 200 -> 240: r = 1.2, so m_a = 35*1.2 = 42.
    neutral = empirical_bayes_before_after(20, 20, 200, 200, 50, 0.02)
    worse = empirical_bayes_before_after(20, 20, 200, 240, 50, 0.02)
    assert worse["expected_after"] == pytest.approx(42.0)
    assert worse["expected_after"] > neutral["expected_after"]


def test_eb_genuine_forty_percent_drop():
    # k=0.01, spf=100 -> w=0.5; site_before=100 -> m_b=100, r=1 -> m_a=100.
    # 100 -> 60 is a 40% drop; theta = 0.6/(1+50/10000) = 0.5970149.
    result = empirical_bayes_before_after(100, 60, 100, 100, 100, 0.01)
    assert result["index_of_effectiveness"] == pytest.approx(0.5970149, abs=1e-7)
    assert result["reduction_pct"] > 40.0
    assert result["ci95_low"] < result["index_of_effectiveness"] < result["ci95_high"]


def test_eb_perfect_agreement_gives_theta_near_one():
    # Expected after = 100 and observed after = 100; only the small EB
    # variance correction pulls theta below 1: 1/(1+9.0909/10000) = 0.99909.
    result = empirical_bayes_before_after(100, 100, 50, 50, 100, 0.001)
    assert 0.99 < result["index_of_effectiveness"] <= 1.0
    # No overdispersion -> no correction at all.
    exact = empirical_bayes_before_after(100, 100, 50, 50, 100, 0.0)
    assert exact["index_of_effectiveness"] == pytest.approx(1.0)


def test_eb_guards_zero_comparison():
    with pytest.raises(ValueError):
        empirical_bayes_before_after(20, 20, 0, 10, 50, 0.02)


# ---------------------------------------------------------------------------
# Near-miss analysis
# ---------------------------------------------------------------------------
def test_near_miss_analysis_counts_rates_and_pyramid():
    near = [{"type": "close_pass", "severity": "high"}] * 6 + [
        {"type": "sudden_brake", "severity": "low"}
    ] * 4
    collisions = [{"severity": "serious"}] * 2 + [{"severity": "slight"}] * 8
    result = near_miss_analysis(near, collisions, exposure_vkm=50_000)

    assert result["near_misses"] == 10
    assert result["collisions"] == 10
    assert result["near_miss_per_collision"] == pytest.approx(1.0)
    # 10 / 50,000 vehicle-km * 1e6 = 200 per million.
    assert result["near_miss_rate_per_million_vkm"] == pytest.approx(200.0)
    assert result["collision_rate_per_million_vkm"] == pytest.approx(200.0)
    assert result["near_miss_by_type"] == {"close_pass": 6, "sudden_brake": 4}
    assert result["near_miss_by_severity"] == {"high": 6, "low": 4}
    assert result["collision_by_severity"] == {"serious": 2, "slight": 8}
    assert result["severity_pyramid"] == {
        "near_miss": 10,
        "slight": 8,
        "serious": 2,
    }
    # Default weights are all 1 -> the 20 recorded events.
    assert result["weighted_severity_score"] == pytest.approx(20.0)


def test_near_miss_analysis_weights_and_no_collisions():
    near = [{"type": "close_pass", "severity": "high"}] * 6 + [
        {"type": "sudden_brake", "severity": "low"}
    ] * 4
    collisions = [{"severity": "serious"}] * 2 + [{"severity": "slight"}] * 8
    weights = {"near_miss": 0.5, "slight": 1, "serious": 5}
    # 10*0.5 + 8*1 + 2*5 = 23.
    weighted = near_miss_analysis(near, collisions, severity_weights=weights)
    assert weighted["weighted_severity_score"] == pytest.approx(23.0)

    empty = near_miss_analysis(5, 0)
    assert empty["near_miss_per_collision"] is None
    assert empty["near_miss_rate_per_million_vkm"] is None
    assert empty["severity_pyramid"] == {"near_miss": 5}
    assert near_miss_analysis(10, 5)["near_miss_per_collision"] == pytest.approx(2.0)


# ---------------------------------------------------------------------------
# Near-miss before/after Poisson test
# ---------------------------------------------------------------------------
def test_near_miss_before_after_falling_count():
    # RR = 60/100 = 0.6; se = sqrt(1/60+1/100) = 0.16330.
    # CI = 0.6*exp(+/-1.96*0.16330) = (0.4357, 0.8263); z = ln(0.6)/se = -3.13.
    result = near_miss_before_after(100, 60)
    assert result["rate_ratio"] == pytest.approx(0.6)
    assert result["change_pct"] == pytest.approx(-40.0)
    assert result["ci95_low"] == pytest.approx(0.4357, abs=1e-3)
    assert result["ci95_high"] == pytest.approx(0.8263, abs=1e-3)
    assert result["ci95_high"] < 1.0
    assert result["z"] < 0
    assert result["p_value"] < 0.01


def test_near_miss_before_after_accounts_for_exposure():
    # Equal counts but twice the after exposure -> half the rate: 0.5.
    result = near_miss_before_after(50, 50, exposure_before=10_000, exposure_after=20_000)
    assert result["rate_ratio"] == pytest.approx(0.5)
    assert result["rate_after"] == pytest.approx(0.0025)
    assert result["p_value"] < 0.05


def test_near_miss_before_after_zero_count_uses_correction():
    # 5.5/0.5 = 11 with the 0.5 continuity correction.
    result = near_miss_before_after(0, 5)
    assert result["continuity_correction"] is True
    assert result["rate_ratio"] == pytest.approx(11.0)
    assert math.isfinite(result["ci95_high"])


# ---------------------------------------------------------------------------
# Casualty risk across user groups
# ---------------------------------------------------------------------------
def test_casualty_risk_rates_and_ksi_concentration():
    casualties = (
        [{"group": "pedestrian", "severity": "serious"}] * 3
        + [{"group": "cyclist", "severity": "serious"}]
        + [{"group": "cyclist", "severity": "slight"}]
        + [{"group": "car_occupant", "severity": "serious"}]
        + [{"group": "car_occupant", "severity": "slight"}] * 9
    )
    exposure = {"pedestrian": 100.0, "cyclist": 200.0, "car_occupant": 5000.0}
    result = casualty_risk(casualties, exposure)

    assert result["overall"]["casualties"] == 15
    assert result["overall"]["ksi"] == 5
    pedestrian = result["groups"]["pedestrian"]
    car = result["groups"]["car_occupant"]
    assert pedestrian["ksi_rate"] == pytest.approx(3 / 100)
    assert car["ksi_rate"] == pytest.approx(1 / 5000)
    assert pedestrian["ksi_rate"] > car["ksi_rate"]
    assert pedestrian["ksi_risk_ratio"] > 1.0
    assert pedestrian["severity_mix"] == {"serious": 1.0}
    assert car["severity_mix"] == pytest.approx({"serious": 0.1, "slight": 0.9})
    # KSI counts (3, 1, 1): sum of |xi-xj| = 8, 2*n*sum = 30 -> 0.2667.
    assert result["ksi_gini"] == pytest.approx(8 / 30)


def test_casualty_risk_requires_exposure_for_every_group():
    with pytest.raises(ValueError):
        casualty_risk([{"group": "cyclist", "severity": 2}], {"pedestrian": 10})


# ---------------------------------------------------------------------------
# STATS19 normalisation
# ---------------------------------------------------------------------------
def test_normalise_stats19_full_record():
    collision = {
        "date": "2023-04-01",
        "severity": 2,
        "easting": 530000,
        "northing": 180000,
    }
    casualties = [
        {"severity": 2, "casualty_class": 1},
        {"severity": 3, "casualty_class": 3},
    ]
    vehicles = [{"vehicle_type": 9}, {"vehicle_type": 9}, {"vehicle_type": 1}]
    result = normalise_stats19(collision, casualties, vehicles)

    assert result["date"] == "2023-04-01"
    assert result["severity"] == "serious"
    assert result["severity_code"] == 2
    assert (result["easting"], result["northing"]) == (530000, 180000)
    assert result["longitude"] is None and result["latitude"] is None
    assert result["n_vehicles"] == 3
    assert result["vehicle_types"] == {"1": 1, "9": 2}
    assert result["n_casualties"] == 2
    assert result["casualty_classes"] == {"driver_rider": 1, "pedestrian": 1}
    assert result["casualty_severities"] == {"serious": 1, "slight": 1}
    assert result["ksi_casualties"] == 1


def test_normalise_stats19_lon_lat_and_uk_date():
    result = normalise_stats19(
        {
            "date": "01/04/2023",
            "severity": "slight",
            "longitude": -0.1745,
            "latitude": 51.4988,
        }
    )
    assert result["date"] == "2023-04-01"
    assert result["severity"] == "slight"
    assert result["severity_code"] == 3
    assert result["longitude"] == pytest.approx(-0.1745)
    assert result["latitude"] == pytest.approx(51.4988)
    assert result["easting"] is None and result["northing"] is None


def test_normalise_stats19_rejects_unknown_severity():
    with pytest.raises(ValueError):
        normalise_stats19({"date": "2023-04-01", "severity": 9})
    with pytest.raises(ValueError):
        normalise_stats19({"date": "2023-04-01", "severity": "unknown"})


def test_normalise_stats19_rejects_missing_or_partial_fields():
    with pytest.raises(ValueError):
        normalise_stats19({"severity": 2})
    with pytest.raises(ValueError):
        normalise_stats19({"date": "2023-04-01", "severity": 2, "easting": 530000})
    with pytest.raises(ValueError):
        normalise_stats19(
            {"date": "2023-04-01", "severity": 2},
            casualties=[{"casualty_class": 1}],
        )


def test_collision_severity_keys_are_normalised():
    from imperialtag.safety import safety_report

    block = safety_report({"near_misses": [],
                           "collisions": [{"severity": 2}, {"severity": "slight"}]}
                          )["near_misses"]
    assert block["collision_by_severity"] == {"serious": 1, "slight": 1}

# ---------------------------------------------------------------------------
# Wired into the appraisal (roadmap MDL-06)
# ---------------------------------------------------------------------------
def test_safety_block_flows_into_appraisal_and_report(toy_scenario):
    import copy

    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result

    sc = copy.deepcopy(toy_scenario)
    sc["safety"] = {
        "before_after": {"site_before": 20, "site_after": 20,
                         "comparison_before": 200, "comparison_after": 200,
                         "spf_before": 50, "overdispersion_k": 0.02},
        "near_misses": 90, "collisions": 30,
        "casualties": [{"group": "pedestrian", "severity": "serious"},
                       {"group": "cyclist", "severity": "slight"}],
        "exposure_by_group": {"pedestrian": 10.0, "cyclist": 20.0},
    }
    run = run_model(sc, use_osm=False)
    assert run["safety"]["before_after"]["reduction_pct"] > 0
    result = assemble_result(run)
    assert result["safety"]["near_misses"]["near_miss_per_collision"] == 3.0
    assert any("Road safety (EB before/after)" in row[0] for row in result["ast"]["rows"])
    assert "## Safety analysis (TAG A4.1)" in result["report_markdown"]


def test_safety_block_must_be_an_object(toy_scenario):
    import copy

    from imperialtag.config import validate_scenario

    sc = copy.deepcopy(toy_scenario)
    sc["safety"] = [1, 2]
    assert "'safety' must be an object" in validate_scenario(sc)
