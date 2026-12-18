"""Tests for the Urban Systems Lab advanced appraisal modules."""

import numpy as np
import pytest

from imperialtag.consensus import STAKEHOLDERS, analyse, kendall_tau, rod_weights
from imperialtag.data_fusion import fuse_thick_thin, k_anonymity, privacy_tradeoff
from imperialtag.inspector import reconcile_od_traces, trace_od
from imperialtag.model import run_model
from imperialtag.nested_logit import (DEFAULT_NESTS, compare_models, mnl_logsum,
                                     nested_logit_shares, nested_logsum, red_bus_blue_bus)
from imperialtag.wei import agglomeration_productivity, effective_density, wei_appraisal


def test_nested_logit_reduces_to_mnl_at_mu_one():
    utilities = {"rail": -2.0, "bus": -1.4, "car": -1.8, "walk": -2.6}
    shares = nested_logit_shares(utilities, DEFAULT_NESTS, mu=1.0)
    top = max(utilities.values())
    exps = {m: np.exp(v - top) for m, v in utilities.items()}
    expected = {m: e / sum(exps.values()) for m, e in exps.items()}
    assert sum(shares.values()) == pytest.approx(1.0)
    for mode in utilities:
        assert shares[mode] == pytest.approx(expected[mode], rel=1e-12, abs=1e-15)
    assert nested_logsum(utilities, DEFAULT_NESTS, 1.0) == pytest.approx(
        mnl_logsum(utilities), abs=1e-12)
    improved = {m: v + 0.3 for m, v in utilities.items()}
    comparison = compare_models(utilities, improved, DEFAULT_NESTS, mu=1.0, cost_coefficient=1.0)
    assert comparison["nested"]["shares_scheme"] == pytest.approx(
        comparison["mnl"]["shares_scheme"], rel=1e-12)
    assert comparison["nested"]["cv"] == pytest.approx(comparison["mnl"]["cv"], abs=1e-12)


def test_red_bus_blue_bus_exposes_iia_bias():
    demo = red_bus_blue_bus(mu=0.5)
    assert demo["red_bus_share_change_nested"] < demo["red_bus_share_change_mnl"] < 0
    assert demo["iia_bias_pct"] > 0


def test_effective_density_increases_as_cost_falls():
    employment = np.array([100.0, 250.0, 80.0])
    cost = np.array([[1.0, 2.0, 3.0], [2.0, 1.0, 4.0], [3.0, 4.0, 1.0]])
    base = effective_density(employment, cost, gamma=1.0)
    for factor in (0.9, 0.5, 0.1):
        lower = effective_density(employment, cost * factor, gamma=1.0)
        assert np.all(lower > base)
        assert np.all(lower >= base - 1e-12)


def test_wei_appraisal_reports_adjusted_bcr():
    employment = np.array([1000.0, 500.0, 2000.0])
    cost0 = np.array([[0.5, 2.0, 3.0], [2.0, 0.5, 4.0], [3.0, 4.0, 0.5]])
    result = wei_appraisal(
        employment_base=employment, employment_scheme=employment,
        cost_base=cost0, cost_scheme=cost0 * 0.8,
        business_benefits_m=10.0, core_bcr=2.0, core_benefits_m=100.0,
        core_costs_m=50.0, discount_factors=np.ones(60), zone_ids=["A", "B", "C"])
    assert result["agglomeration"]["pv_m"] > 0
    assert result["imperfect_competition"]["pv_m"] == pytest.approx(1.0)
    assert result["adjusted_bcr"] > result["core_bcr"]
    assert result["adjusted_npv_m"] == pytest.approx(result["core_npv_m"] + result["wei_uplift_m"],
                                                     abs=1e-5)


def test_rod_weights_sum_to_one_and_are_strictly_decreasing():
    for persona in STAKEHOLDERS:
        weights = rod_weights(persona["ranking"])
        assert sum(weights.values()) == pytest.approx(1.0, abs=1e-12)
        ordered = [weights[criterion] for criterion in persona["ranking"]]
        assert all(a > b for a, b in zip(ordered, ordered[1:], strict=False))
    result = analyse()
    assert result["weights_sum"] == pytest.approx(1.0)
    assert len(result["compromise_ranking"]) == len(result["criteria"])
    assert any(item["contested"] for item in result["divergence"])


def _thick_records():
    return [
        {"origin": "A", "destination": "B", "weight": 4.0, "income_index": 0.3,
         "car_ownership": 0.2, "remote_work_propensity": 0.8},
        {"origin": "A", "destination": "C", "weight": 2.0, "income_index": 0.5,
         "car_ownership": 0.4, "remote_work_propensity": 0.5},
        {"origin": "B", "destination": "C", "weight": 3.0, "income_index": 0.7,
         "car_ownership": 0.6, "remote_work_propensity": 0.3},
        {"origin": "C", "destination": "A", "weight": 5.0, "income_index": 0.9,
         "car_ownership": 0.8, "remote_work_propensity": 0.1},
    ]


def test_thick_thin_fusion_preserves_thin_totals():
    thin = np.array([[10.0, 5.0, 0.0], [0.0, 8.0, 4.0], [6.0, 0.0, 12.0]])
    result = fuse_thick_thin(thin, _thick_records(), row_ids=["A", "B", "C"],
                             col_ids=["A", "B", "C"])
    assert result.fused_total == pytest.approx(thin.sum(), rel=1e-12)
    assert result.matrix.sum(axis=1) == pytest.approx(thin.sum(axis=1), rel=1e-6, abs=1e-8)
    assert result.matrix.sum(axis=0) == pytest.approx(thin.sum(axis=0), rel=1e-6, abs=1e-8)
    assert set(result.attribute_means) == {"income_index", "car_ownership",
                                           "remote_work_propensity"}


def test_privacy_risk_falls_with_coarser_aggregation():
    records = [{"zone": f"z{zone}", "borough": f"b{zone // 2}", "hour": hour}
               for zone in range(4) for hour in range(3) for _ in range(2)]
    rows = privacy_tradeoff(records, {"Zone": ["zone"], "Borough": ["borough"]},
                            {"Hour": ["hour"], "All": []})
    by = {(row["spatial"], row["temporal"]): row for row in rows}
    assert by[("Borough", "Hour")]["min_k"] >= by[("Zone", "Hour")]["min_k"]
    assert by[("Zone", "All")]["min_k"] >= by[("Zone", "Hour")]["min_k"]
    stats = k_anonymity({"a": 2, "b": 10, "c": 6})
    assert stats["min_k"] == 2 and stats["max_k"] == 10
    assert stats["share_cells_below"] == pytest.approx(1 / 3, abs=1e-4)


def test_glass_box_trace_reconciles_with_cba(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    reconciliation = reconcile_od_traces(run)
    assert reconciliation["reconciles"], reconciliation
    assert reconciliation["trace_total_m"] == pytest.approx(
        reconciliation["cba_user_benefits_m"], abs=1e-3)
    pair = run["appraisal"]["advanced"]["inspector"]["default_pair"]
    trace = trace_od(run, pair["origin"], pair["destination"], "commute")
    assert [step["id"] for step in trace["steps"]] == [
        "od", "generalised_cost", "nests", "furness", "welfare", "wei", "discount"]
    cs = run["demand"].purposes["commute"]["arrays"]["cs_ij"]
    i = run["demand"].zone_ids.index(pair["origin"])
    j = run["demand"].zone_ids.index(pair["destination"])
    assert trace["summary"]["roh_gbp_per_day"] == pytest.approx(float(cs[i, j]), abs=1e-6)


def test_kendall_tau_signs():
    assert kendall_tau(["a", "b", "c"], ["a", "b", "c"]) == pytest.approx(1.0)
    assert kendall_tau(["a", "b", "c"], ["c", "b", "a"]) == pytest.approx(-1.0)
    assert kendall_tau(["a", "b"], ["a", "b"]) == pytest.approx(1.0)
    assert kendall_tau(["a"], ["a"]) == 0.0

def test_effective_density_handles_negative_logsum_costs():
    employment = np.array([100.0, 100.0])
    near = effective_density(employment, np.array([[0.0, -1.0], [-1.0, 0.0]]), gamma=1.0)
    nearer = effective_density(employment, np.array([[0.0, -2.0], [-2.0, 0.0]]), gamma=1.0)
    # A more negative cost is a closer opportunity, and the two do not collapse.
    assert np.all(nearer > near)
    assert not np.allclose(near, nearer)


def test_agglomeration_change_is_clipped_and_reported_in_percent():
    employment = np.array([1000.0, 100.0])
    cost0 = np.array([[0.0, 5.0], [5.0, 0.0]])
    cost1 = np.array([[0.0, -50.0], [-50.0, 0.0]])  # an extreme improvement
    agg = agglomeration_productivity(employment, cost0, cost1)
    assert np.all(agg["ed_change_pct"] <= 100.0 + 1e-9)
    # mean_change_pct is a percent, matching the employment-weighted array mean.
    assert agg["mean_change_pct"] == pytest.approx(
        float(np.average(agg["ed_change_pct"], weights=employment)), rel=1e-9)

def test_wei_uplift_stays_bounded_for_the_wlo_benchmark(project_root):
    from imperialtag.config import load_scenario

    run = run_model(load_scenario(project_root / "scenarios" / "wlo.json"), use_osm=False)
    wei = run["appraisal"]["advanced"]["wei"]
    assert np.isfinite(wei["adjusted_bcr"])
    # Before the signed-cost fix this was quadrillions; it must stay below the core benefits.
    assert abs(wei["wei_uplift_m"]) < wei["levels"]["level_1_core"]["benefits_m"]
    assert -100.0 <= wei["agglomeration"]["mean_change_pct"] <= 100.0

def test_fused_attribute_means_are_bounded_on_empty_cells():
    thin = np.array([[10.0, 5.0], [0.0, 8.0]])
    thick = [{"origin": "A", "destination": "A", "weight": 4, "car_ownership": 0.2}]
    fused = fuse_thick_thin(thin, thick, row_ids=["A", "B"], col_ids=["A", "B"])
    for attribute, matrix in fused.attribute_means.items():
        assert np.all(np.asarray(matrix) < 1e6), (attribute, matrix)