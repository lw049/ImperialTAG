"""CIVE70120 curriculum analytics: assignment, category analysis, welfare,
MCDA weighting and data imputation."""

import numpy as np
import pytest

from imperialtag.assignment import (Link, frank_wolfe, network_load,
                                   path_link_incidence, price_of_anarchy,
                                   stochastic_user_equilibrium)
from imperialtag.cba import (ahp_weights, declining_elasticity, log_sum_cv,
                            rule_of_half_comparison, smarter_weights)
from imperialtag.data_pipeline import conditional_mean_imputation
from imperialtag.distribution import category_analysis, household_strata


# ---------------------------------------------------------------------------
# WP1 / WP2 assignment
# ---------------------------------------------------------------------------
def _parallel_network():
    links = [Link("p1", "A", "B", t0=10.0, capacity=100.0),
             Link("p2", "A", "B", t0=11.0, capacity=100.0)]
    return links, [["p1"], ["p2"]], [100.0]


def test_frank_wolfe_wp1_converges_with_flow_conservation():
    links, paths, od = _parallel_network()
    ue = frank_wolfe(links, paths, od, objective="ue", max_iter=500, tol=1e-8)
    assert ue["objective"] == "ue"
    assert ue["converged"]
    assert ue["gap"] < 1e-4
    # Every OD trip uses exactly one of the two parallel links.
    assert ue["link_flows"].sum() == pytest.approx(sum(od), rel=1e-6)
    assert np.all(ue["link_flows"] >= 0)
    # At user equilibrium the two routes have (near) equal travel time.
    assert ue["link_times"][0] == pytest.approx(ue["link_times"][1], rel=1e-3)
    assert ue["total_cost"] == pytest.approx(float(ue["link_flows"] @ ue["link_times"]), rel=1e-9)


def test_frank_wolfe_shared_link_flow_conservation():
    links = [Link("a", "A", "B", t0=10.0, capacity=100.0),
             Link("b", "B", "D", t0=10.0, capacity=100.0),
             Link("c", "A", "D", t0=25.0, capacity=200.0)]
    ue = frank_wolfe(links, [["a", "b"], ["c"]], [120.0], objective="ue",
                     max_iter=500, tol=1e-8)
    v = ue["link_flows"]
    assert v[0] == pytest.approx(v[1])          # every a-b trip uses both links
    assert v[0] + v[2] == pytest.approx(120.0)  # OD demand is conserved


def test_network_load_matches_path_incidence():
    P = path_link_incidence([["a", "b"], ["c"]], ["a", "b", "c"])
    assert P.tolist() == [[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]
    assert network_load(P, np.array([10.0, 4.0])).tolist() == [10.0, 10.0, 4.0]


def test_wp2_system_optimal_beats_wp1_and_price_of_anarchy():
    links, paths, od = _parallel_network()
    ue = frank_wolfe(links, paths, od, objective="ue", max_iter=500, tol=1e-8)
    so = frank_wolfe(links, paths, od, objective="so", max_iter=500, tol=1e-8)
    assert so["total_cost"] <= ue["total_cost"] + 1e-9
    poa = price_of_anarchy(ue, so)
    assert poa["poa"] >= 1.0
    assert poa["efficiency_loss_pct"] >= 0.0
    assert poa["so_total_time"] <= poa["ue_total_time"]


def test_sue_spreads_demand_and_conserves_flow():
    links, paths, od = _parallel_network()
    sue = stochastic_user_equilibrium(links, paths, od, theta=1.0,
                                      max_iter=5000, tol=1e-5)
    assert sue["objective"] == "sue" and sue["theta"] == 1.0
    assert sue["converged"] and sue["gap"] < 1e-4
    # Demand is conserved and both parallel routes carry flow (unlike AON).
    assert sue["link_flows"].sum() == pytest.approx(sum(od), rel=1e-9)
    assert np.all(sue["link_flows"] > 0)
    ue = frank_wolfe(links, paths, od, objective="ue", max_iter=500, tol=1e-8)
    assert not np.allclose(sue["link_flows"], ue["link_flows"])


def test_sue_approaches_user_equilibrium_as_theta_grows():
    links, paths, od = _parallel_network()
    ue = frank_wolfe(links, paths, od, objective="ue", max_iter=500, tol=1e-8)
    dispersed = stochastic_user_equilibrium(links, paths, od, theta=0.1,
                                            max_iter=5000, tol=1e-5)
    sharp = stochastic_user_equilibrium(links, paths, od, theta=100.0,
                                        max_iter=5000, tol=1e-5)
    assert abs(sharp["link_flows"][0] - ue["link_flows"][0]) < abs(
        dispersed["link_flows"][0] - ue["link_flows"][0])
    assert abs(sharp["total_time"] - ue["total_time"]) < abs(
        dispersed["total_time"] - ue["total_time"])


def test_sue_is_invalid_for_non_positive_theta():
    links, paths, od = _parallel_network()
    with pytest.raises(ValueError):
        stochastic_user_equilibrium(links, paths, od, theta=0.0)


def test_run_model_reports_sue_assignment(toy_scenario):
    from imperialtag.model import run_model
    block = run_model(toy_scenario, use_osm=False)["assignment"]
    assert block["enabled"]
    assert block["sue"]["objective"] == "sue"
    assert block["sue"]["theta"] == pytest.approx(1.0)
    assert block["sue"]["gap"] <= 1e-2
    assert "sue_vs_ue_total_time_pct" in block


def test_abm_demand_engine_is_opt_in_and_validated(toy_scenario):
    import copy

    from imperialtag.model import run_model
    off = run_model(toy_scenario, use_osm=False)["curriculum"]
    assert "abm_demand" not in off
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["curriculum"]["abm_demand"] = True
    block = run_model(sc, use_osm=False)["curriculum"]["abm_demand"]
    assert block["households"] > 0 and block["tours"] > 0
    assert block["validation"]["ok"], block["validation"]["checks"]
    agreement = block["gravity_agreement"]
    assert -1.0 <= agreement["correlation"] <= 1.0
    assert agreement["total_ratio"] > 0


# ---------------------------------------------------------------------------
# Category analysis (trip generation)
# ---------------------------------------------------------------------------
def _zones():
    return [
        {"id": "z1", "population": 30000, "car_ownership": 0.2, "imd_decile": 3},
        {"id": "z2", "population": 50000, "car_ownership": 0.6, "imd_decile": 7},
        {"id": "z3", "population": 20000, "car_ownership": 0.9, "imd_decile": 9},
    ]


def _values():
    return {"trips_per_person_day": 1.5,
            "purpose_shares": {"commute": 0.4, "leisure": 0.2}}


def test_category_analysis_matches_stratum_identity():
    zones = _zones()
    cat = category_analysis(zones, _values(), purpose="commute")
    strata = household_strata(zones)
    manual = np.zeros(len(zones))
    for key, rate in cat["trip_rates"].items():
        band, income = key.split("|")
        manual += np.array([strata[z["id"]][(band, income)] for z in zones]) * rate
    # T_i = sum_h N_{i,h} R_h
    np.testing.assert_allclose(cat["origin_totals"], manual, rtol=1e-10)
    stacked = np.sum(list(cat["by_stratum"].values()), axis=0)
    np.testing.assert_allclose(stacked, manual, rtol=1e-10)


def test_category_analysis_telework_reduces_commute():
    zones = _zones()
    base = category_analysis(zones, _values(), purpose="commute", telework_share=0.0)
    tele = category_analysis(zones, _values(), purpose="commute", telework_share=0.3)
    total = base["origin_totals"].sum()
    assert tele["origin_totals"].sum() == pytest.approx(total * 0.7)
    assert tele["virtual_trips"] == pytest.approx(total * 0.3)
    # Teleworking only applies to the commute purpose.
    leisure = category_analysis(zones, _values(), purpose="leisure", telework_share=0.3)
    assert leisure["telework_share"] == 0.0
    assert leisure["virtual_trips"] == 0.0


# ---------------------------------------------------------------------------
# Welfare: log-sum CV against the Rule of a Half
# ---------------------------------------------------------------------------
def test_log_sum_cv_matches_analytic_logit():
    cost0 = np.array([[0.0, 1.0], [2.0, 2.5]])
    cost1 = np.array([[1.0, 1.0], [1.0, 3.0]])
    lam = 1.3
    cv = log_sum_cv(cost0, cost1, lam)
    analytic = (np.log(np.exp(-lam * cost1).sum(axis=1))
                - np.log(np.exp(-lam * cost0).sum(axis=1))) / lam
    np.testing.assert_allclose(cv, analytic, rtol=1e-12)
    # beta is the marginal utility of income and separates from the choice
    # lambda, which stays inside the log-sum.
    np.testing.assert_allclose(log_sum_cv(cost0, cost1, lam, beta=0.5),
                               analytic * lam / 0.5, rtol=1e-12)


def test_log_sum_cv_income_effect_scales_beta():
    cost0 = np.array([[0.0, 1.0], [0.5, 1.5]])
    cost1 = np.array([[0.5, 1.5], [0.0, 1.0]])
    lam, beta, income = 1.0, 0.08, np.array([10.0, 40.0])
    cv = log_sum_cv(cost0, cost1, lam, beta=beta, income=income, income_effect=0.5)
    # Costs are small, so the plain analytic log-sum is numerically safe.
    ls0 = np.log(np.exp(-lam * cost0).sum(axis=1))
    ls1 = np.log(np.exp(-lam * cost1).sum(axis=1))
    beta_eff = beta / (1.0 + 0.5 * income / income.mean())
    np.testing.assert_allclose(cv, (ls1 - ls0) / beta_eff, rtol=1e-12)
    # A positive income effect lowers the marginal utility of income, so the
    # welfare change grows relative to the constant-beta CV.
    assert np.all(np.abs(cv) > np.abs(log_sum_cv(cost0, cost1, lam, beta=beta)))


def test_declining_elasticity_decays_to_floor():
    base, floor = -0.30, -0.05
    # At the reference cost the elasticity is the base elasticity.
    assert declining_elasticity(cost=2.5, reference=2.5) == pytest.approx(base)
    costs = np.array([2.5, 5.0, 10.0, 50.0])
    eps = declining_elasticity(costs, base_elasticity=base, decay=0.5,
                               floor=floor, reference=2.5)
    # Demand gets less price-sensitive as cost grows: monotonically up to the
    # floor, which it approaches from the base side without ever crossing.
    assert np.all(np.diff(eps) > 0)
    assert np.all(eps >= base)
    assert np.all(eps < floor)
    assert np.all(np.abs(eps) >= abs(floor))
    # Far from the reference cost the elasticity has decayed onto the floor.
    assert declining_elasticity(500.0, reference=2.5) == pytest.approx(floor, abs=1e-6)


def test_rule_of_half_flags_big_cost_change():
    cost0 = np.array([[5.0, 6.0]])
    cost1 = np.array([[4.0, 5.0]])
    T0 = np.array([[100.0]])
    T1 = np.array([[400.0]])
    big = rule_of_half_comparison(T0, T1, cost0, cost1, 1.0, divergence_threshold=0.10)
    assert big["flag"] is True
    assert big["divergence_pct"] > 10.0
    assert "diverges" in big["reason"]
    small = rule_of_half_comparison(T0, T0, cost0, cost0 - 0.01, 1.0)
    assert small["flag"] is False


# ---------------------------------------------------------------------------
# MCDA weights
# ---------------------------------------------------------------------------
def test_smarter_weights_sum_and_rank_monotone():
    weights = smarter_weights(["A", "B", "C"])
    assert sum(weights.values()) == pytest.approx(1.0)
    assert weights["A"] > weights["B"] > weights["C"]
    n = 3
    expected = [sum(1 / k for k in range(r, n + 1)) / n for r in range(1, n + 1)]
    assert list(weights.values()) == pytest.approx(expected)
    ranked = smarter_weights(["A", "B", "C"], ["C", "A", "B"])
    assert ranked["C"] == pytest.approx(expected[0])
    assert ranked["A"] == pytest.approx(expected[1])
    assert ranked["B"] == pytest.approx(expected[2])


def test_ahp_weights_consistent_matrix_has_zero_cr():
    priority = np.array([0.5, 0.3, 0.2])
    pairwise = np.outer(priority, 1 / priority)
    eigen = ahp_weights(pairwise, ["a", "b", "c"])
    assert eigen["consistent"] is True
    assert eigen["consistency_ratio"] == pytest.approx(0.0, abs=1e-9)
    assert sum(eigen["weights"].values()) == pytest.approx(1.0)
    for key, value in zip(["a", "b", "c"], priority, strict=True):
        assert eigen["weights"][key] == pytest.approx(value, rel=1e-6)
    geometric = ahp_weights(pairwise, ["a", "b", "c"], method="geometric")
    assert sum(geometric["weights"].values()) == pytest.approx(1.0)
    for key, value in zip(["a", "b", "c"], priority, strict=True):
        assert geometric["weights"][key] == pytest.approx(value, rel=1e-6)


def test_ahp_weights_inconsistent_matrix_has_positive_cr():
    saaty = np.array([[1.0, 3.0, 5.0], [1 / 3, 1.0, 3.0], [1 / 5, 1 / 3, 1.0]])
    result = ahp_weights(saaty, ["a", "b", "c"])
    assert result["consistency_ratio"] > 0.0
    assert sum(result["weights"].values()) == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# Data pipeline
# ---------------------------------------------------------------------------
def test_conditional_mean_imputation_by_stratum():
    records = [
        {"car_ownership": 1, "income": 30.0},
        {"car_ownership": 1, "income": 50.0},
        {"car_ownership": 0, "income": 10.0},
        {"car_ownership": 1, "income": None},
        {"car_ownership": 0},
        {"car_ownership": 2, "income": ""},
    ]
    filled, diagnostics = conditional_mean_imputation(records, "income")
    assert diagnostics["imputed"] == 3
    assert diagnostics["stratum_means"] == {"1": 40.0, "0": 10.0}
    assert filled[3]["income"] == 40.0
    assert filled[4]["income"] == 10.0
    # No observed record for car ownership 2 -> fall back to the global mean.
    assert filled[5]["income"] == pytest.approx((30 + 50 + 10) / 3)
    assert diagnostics["fallback_mean"] == pytest.approx((30 + 50 + 10) / 3)
    # Input records are not mutated.
    assert records[3]["income"] is None


def test_conditional_mean_imputation_explicit_fallback():
    filled, diagnostics = conditional_mean_imputation(
        [{"car_ownership": 3}], "income", fallback=0.0)
    assert filled[0]["income"] == 0.0
    assert diagnostics["fallback_mean"] == 0.0
