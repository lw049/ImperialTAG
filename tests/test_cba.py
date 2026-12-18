import math

import numpy as np
import pytest

from imperialtag.cba import (build_sdi, discount_factors, discount_schedule,
                             discount_segments, monte_carlo, optimism_bias_check,
                             risk_register, rule_of_half, tornado, vfm_rating)
from imperialtag.model import run_model
from imperialtag.params import DISCOUNT_VINTAGES, PARAMETERS


def test_green_book_discount_factors():
    df = discount_factors(include_year_zero=True)
    assert df[0] == pytest.approx(1.0)
    assert df[1] == pytest.approx(1 / 1.035)
    assert df[30] == pytest.approx(1 / 1.035 ** 30)
    assert df[31] == pytest.approx(1 / (1.035 ** 30 * 1.03))
    assert df[60] == pytest.approx(1 / (1.035 ** 30 * 1.03 ** 30))
    assert np.all(np.diff(df) < 0)


def test_rule_of_half_analytical_identity():
    T0 = np.array([[100.0]])
    T1 = np.array([[120.0]])
    GC0 = np.array([[6.0]])
    GC1 = np.array([[4.0]])
    roh = rule_of_half(T0, T1, GC0, GC1)
    # For linear demand the trapezoid is exactly the integral over the cost change.
    integral = (T0[0, 0] + T1[0, 0]) / 2 * (GC0[0, 0] - GC1[0, 0])
    assert roh[0, 0] == pytest.approx(integral)
    assert roh[0, 0] > 0


def test_vfm_rating_thresholds():
    assert vfm_rating(0.9) == "Poor"
    assert vfm_rating(1.0) == "Low"
    assert vfm_rating(1.49) == "Low"
    assert vfm_rating(1.5) == "Medium"
    assert vfm_rating(2.0) == "High"
    assert vfm_rating(2.5) == "Very High"
    assert vfm_rating(math.inf) == "Very High"


def _streams():
    n = 60
    return {"user": np.full(n, 40000000.0),
            "revenue": np.full(n, 5000000.0),
            "externality": np.full(n, 2000000.0),
            "capex": np.zeros(n),
            "opex": np.full(n, 6000000.0),
            "optimism_bias": 0.4}


def test_monte_carlo_deterministic_and_bounded():
    df = discount_factors()
    a = monte_carlo(_streams(), df, draws=500, seed=42)
    b = monte_carlo(_streams(), df, draws=500, seed=42)
    assert a == b
    assert 0.0 <= a["prob_bcr_gt_1"] <= 1.0
    assert a["p5"] <= a["p50"] <= a["p95"]
    assert sum(a["histogram"]["counts"]) == 500


def test_monte_carlo_active_stream_reconciles_with_bcr():
    df = discount_factors()
    base = _streams()
    active = np.full(60, 3000000.0)
    without = monte_carlo(base, df, draws=4000, seed=11)
    with_active = monte_carlo({**base, "active": active}, df, draws=4000, seed=11)
    # Same seed, so the draws are identical: the uplift is exactly the active
    # PV scaled by the demand draw and divided by the random cost base.  Its
    # mean therefore reconciles the Monte Carlo with the deterministic BCR.
    uplift = with_active["mean_bcr"] - without["mean_bcr"]
    expected = float(np.sum(active * df)) / float(np.sum(base["opex"] * df))
    assert uplift == pytest.approx(expected, rel=0.02)
    # Omitting the optional stream keeps the original behaviour.
    assert without["mean_bcr"] < with_active["mean_bcr"]


def test_sdi_matrix_shape_and_scale():
    res = build_sdi(1.8, 4.0, 1.0, -5.0, 3.0, [])
    assert len(res["groups"]) == 7
    assert len(res["impacts"]) == 7
    matrix = np.array(res["matrix"])
    assert matrix.shape == (7, 7)
    assert np.all(matrix >= -3)
    assert np.all(matrix <= 3)
    assert res["scale"]["-3"] == "Large adverse"
    assert res["scale"]["3"] == "Large beneficial"


def test_cv_rule_of_half_matches_cba_user_benefits(toy_scenario):
    from imperialtag.reporting import assemble_result

    result = assemble_result(run_model(toy_scenario, use_osm=False))
    # With beta == lambda the CV block's Rule of a Half is the CBA trapezoid.
    assert result["cv"]["rule_of_half_m_pv"] == pytest.approx(
        result["kpis"]["user_benefits_m"], abs=0.01)
    assert result["cv"]["cv_m_pv"] > 0


def test_appraisal_tables_are_internally_consistent(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    ap = run["appraisal"]
    assert ap["npv"]["bcr"] > 0
    assert ap["vfm"] == ap["vfm_detail"]["category"]
    assert ap["vfm_detail"]["presentation"]["single_bcr"] == pytest.approx(
        ap["npv"]["bcr"], abs=0.001)  # npv rounds the published BCR to 4 dp
    assert ap["discount"]["segments"][0] == [30.0, 0.03]
    assert ap["amcb"]["npv_m"] == pytest.approx(ap["npv"]["net_m"], rel=0.002)
    assert len(ap["annual"]) == ap["horizon_years"]
    tee_sum = sum(row["total"] for row in ap["tee"]["rows"])
    assert tee_sum == pytest.approx(ap["tee"]["total"]["total"], abs=0.001)
    pa_sum = sum(row["total"] for row in ap["public_accounts"]["rows"])
    assert pa_sum == pytest.approx(ap["public_accounts"]["total"]["total"], abs=0.001)
    dfs = [row["discount_factor"] for row in ap["annual"]]
    assert all(a > b for a, b in zip(dfs, dfs[1:], strict=False))
    assert dfs[-1] > 0


def test_discount_factors_accept_numeric_strings():
    # Scenario JSON can carry numbers as strings; validation accepts them, so
    # the appraisal must coerce rather than crash.
    assert np.allclose(discount_factors("0.035", "0.03", "30", "60"),
                       discount_factors(0.035, 0.03, 30, 60))


def test_tornado_demand_swing_includes_active_travel():
    df = discount_factors()
    base = _streams()
    active = np.full(60, 3000000.0)
    without = {row["parameter"]: row for row in tornado(base, df, 10.0)}
    with_active = {row["parameter"]: row for row in tornado({**base, "active": active}, df, 10.0)}
    assert with_active["Demand level"]["swing"] > without["Demand level"]["swing"]


def test_2026_discount_schedule():
    df = discount_factors(horizon_years=60, include_year_zero=True,
                          schedule=DISCOUNT_VINTAGES["2026"])
    assert df[0] == pytest.approx(1.0)
    assert df[1] == pytest.approx(1 / 1.03)
    assert df[30] == pytest.approx(1 / 1.03 ** 30)
    assert df[31] == pytest.approx(1 / (1.03 ** 30 * 1.025))
    assert df[60] == pytest.approx(1 / (1.03 ** 30 * 1.025 ** 30))
    assert np.all(np.diff(df) < 0)


def test_legacy_schedule_matches_the_two_rate_form():
    assert np.allclose(
        discount_factors(0.035, 0.03, 30, 60, include_year_zero=True),
        discount_factors(horizon_years=60, include_year_zero=True,
                         schedule=DISCOUNT_VINTAGES["legacy"]))


def test_discount_schedule_precedence():
    assert discount_schedule({"vintage": "2026"}) == DISCOUNT_VINTAGES["2026"]
    assert discount_schedule({"vintage": "legacy"}) == DISCOUNT_VINTAGES["legacy"]
    # Explicit legacy rates win over the vintage name.
    assert discount_schedule({"vintage": "2026", "rate_1": 0.04}) == (
        (30.0, 0.04), (math.inf, 0.03))
    # An explicit schedule wins over everything.
    assert discount_schedule({"vintage": "legacy", "rate_1": 0.04,
                              "schedule": [[10, 0.05]]}) == ((10.0, 0.05),)


def test_discount_segments_truncate_at_the_horizon():
    assert discount_segments(DISCOUNT_VINTAGES["2026"], 60) == [[30.0, 0.03], [60.0, 0.025]]
    assert discount_segments(DISCOUNT_VINTAGES["legacy"], 60) == [[30.0, 0.035], [60.0, 0.03]]


def test_vot_uprating_switch_raises_bcr(toy_scenario):
    import copy

    base = run_model(toy_scenario, use_osm=False)["appraisal"]
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["appraisal"]["vot_uprating"] = True
    uprated = run_model(sc, use_osm=False)["appraisal"]
    assert uprated["npv"]["bcr"] > base["npv"]["bcr"]
    # An explicit zero growth is honoured, not replaced by the 1.5% default.
    sc["assumptions"]["values"]["vot_growth_per_year"] = 0.0
    flat = run_model(sc, use_osm=False)["appraisal"]
    assert flat["npv"]["bcr"] == pytest.approx(base["npv"]["bcr"])


def test_risk_register_expected_value_and_percentiles():
    block = risk_register([
        {"name": "Ground conditions", "probability": 0.5, "impact_m": 10.0},
        {"name": "Utility diversion", "probability": 0.2, "impact_m": -4.0},
        {"name": "Unpriced item"},
    ])
    assert block["expected_m"] == pytest.approx(4.2)  # 0.5*10 + 0.2*(-4)
    assert block["std_m"] == pytest.approx(math.sqrt(0.25 * 100 + 0.16 * 16), abs=1e-4)
    assert block["p90_m"] > block["p80_m"] > block["expected_m"]
    assert block["p80_m"] == pytest.approx(
        block["expected_m"] + 0.8416 * block["std_m"], abs=1e-4)
    assert [row["expected_m"] for row in block["items"]] == [5.0, -0.8, 0.0]
    assert risk_register([{}])["items"][0]["name"] == "Risk"


def test_risk_register_empty_is_neutral():
    block = risk_register([])
    assert block == {"items": [], "expected_m": 0.0, "std_m": 0.0,
                     "p80_m": 0.0, "p90_m": 0.0}


def test_risk_register_lowers_bcr(toy_scenario):
    import copy

    base = run_model(toy_scenario, use_osm=False)["appraisal"]
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["appraisal"]["risk_register"] = [
        {"name": "Optimism", "probability": 0.5, "impact_m": 100.0}]
    with_risk = run_model(sc, use_osm=False)["appraisal"]
    assert with_risk["npv"]["bcr"] < base["npv"]["bcr"]
    assert with_risk["costs_m"]["risk_register_m"] == pytest.approx(50.0)
    assert with_risk["costs_m"]["capex_total_m"] == pytest.approx(
        base["costs_m"]["capex_total_m"] + 50.0)


def test_risk_register_validation(toy_scenario):
    import copy

    from imperialtag.config import validate_scenario

    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["appraisal"]["risk_register"] = [
        {"name": "Bad probability", "probability": 1.5, "impact_m": 1.0}]
    errors = validate_scenario(sc)
    assert any("probability" in error for error in errors)
    sc["assumptions"]["appraisal"]["risk_register"] = "not a list"
    assert any("risk_register" in error for error in validate_scenario(sc))


def test_operating_years_start_after_construction(toy_scenario):
    import copy

    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["appraisal"]["construction_years"] = 5
    ap = run_model(sc, use_osm=False)["appraisal"]
    for row in ap["annual"][:5]:
        assert row["user_benefit_m"] == 0.0
        assert row["opex_m"] == 0.0
    assert any(row["user_benefit_m"] > 0 for row in ap["annual"][5:])
    assert any(row["capex_m"] > 0 for row in ap["annual"][:5])
    # The annual rows now reconcile with the discounted benefit total.
    discounted = sum(row["discount_factor"] * (
        row["user_benefit_m"] + row["fare_revenue_m"] + row["externalities_m"]
        + row["active_travel_m"]) for row in ap["annual"])
    assert discounted == pytest.approx(ap["annual_summary"]["discounted_benefits_m"], abs=0.1)


def test_tag_a12_optimism_bias_uplifts_registered():
    p = PARAMETERS["appraisal.optimism_bias_uplift_pct"]
    assert (p.source, p.version, p.effective) == (
        "DfT TAG A1.2, Cost estimation", "May 2025", "2025-05")
    assert p.value == {
        "roads": {"sobc": 46, "obc": 23, "fbc": 20},
        "rail": {"sobc": 56, "obc": 33, "fbc": 30},
        "fixed_link": {"sobc": 55, "obc": 32, "fbc": 28},
        "buildings": {"sobc": 70, "obc": 48, "fbc": 44},
        "it": {"sobc": 69, "obc": 50, "fbc": 42},
        "land": {"sobc": 33, "obc": 14, "fbc": 0},
        "rolling_stock": {"sobc": 61, "obc": 38, "fbc": 35},
    }


def test_optimism_bias_check_compares_with_tag_table():
    block = optimism_bias_check(40.0, "roads", "OBC")
    assert (block["scheme_type"], block["stage"]) == ("roads", "obc")
    assert block["applied_pct"] == 40.0
    assert block["recommended_pct"] == 23.0
    assert block["difference_pct"] == pytest.approx(17.0)
    assert block["tag_range_pct"] == {"low": 20.0, "high": 46.0}
    assert block["within_tag_range"] is True
    assert block["reference_class"]["transport_mode"] == "road"
    assert block["recommended_controls"]
    rail = optimism_bias_check(50.0, "rail", "sobc")
    assert rail["recommended_pct"] == 56.0
    assert rail["reference_class"]["transport_mode"] == "rail"
    assert rail["within_tag_range"] is True
    # Outside the scheme range is reported, not clamped.
    assert optimism_bias_check(40.0, "land", "obc")["within_tag_range"] is False
    # transport_mode overrides the scheme type's natural reference class.
    overridden = optimism_bias_check(23.0, "roads", "obc", transport_mode="rail")
    assert overridden["reference_class"]["transport_mode"] == "rail"


def test_optimism_bias_check_rejects_unknown_scheme_or_stage():
    with pytest.raises(ValueError):
        optimism_bias_check(20.0, "spaceport")
    with pytest.raises(ValueError):
        optimism_bias_check(20.0, "roads", "outline")
    with pytest.raises(ValueError):
        optimism_bias_check(20.0, "roads", "obc", transport_mode="bike")


def test_appraisal_cost_checks_are_informational(toy_scenario):
    import copy

    base = run_model(toy_scenario, use_osm=False)["appraisal"]
    assert (base["cost_checks"]["scheme_type"], base["cost_checks"]["stage"]) == (
        "roads", "obc")
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["appraisal"]["scheme_type"] = "rail"
    sc["assumptions"]["appraisal"]["bc_stage"] = "FBC"
    rail = run_model(sc, use_osm=False)["appraisal"]
    assert (rail["cost_checks"]["scheme_type"], rail["cost_checks"]["stage"]) == (
        "rail", "fbc")
    assert rail["cost_checks"]["recommended_pct"] == 30.0
    # Declaring the scheme type and stage never moves the BCR.
    assert rail["npv"]["bcr"] == pytest.approx(base["npv"]["bcr"])


def test_ast_and_report_carry_the_a12_cost_check(toy_scenario):
    from imperialtag.reporting import assemble_result

    result = assemble_result(run_model(toy_scenario, use_osm=False))
    rows = [r for r in result["ast"]["rows"] if r[0] == "Economy - Cost estimate (A1.2)"]
    assert len(rows) == 1
    assert "roads" in rows[0][1] and "OBC" in rows[0][1]
    assert "## Cost estimate check (TAG A1.2)" in result["report_markdown"]
    assert result["cost_checks"]["reference_class"]["top_failure_mode"]
