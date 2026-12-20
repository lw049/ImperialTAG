import numpy as np
import pytest

from imperialtag.distribution import (calibrate_asc_matrix, composite_cost_matrix,
                                      doubly_constrained_gravity, furness,
                                      incremental_logit_matrix, logit_share_matrix)


def test_furness_marginals_below_1e8():
    seed = np.array([[10.0, 2.0, 1.0], [3.0, 15.0, 4.0], [1.0, 2.0, 12.0]])
    rows = np.array([100.0, 150.0, 80.0])
    cols = np.array([120.0, 110.0, 100.0])
    res = furness(seed, rows, cols)
    assert res.max_error < 1e-8
    np.testing.assert_allclose(res.matrix.sum(axis=1), rows, atol=1e-8)
    np.testing.assert_allclose(res.matrix.sum(axis=0), cols, atol=1e-8)
    assert res.matrix.sum() == pytest.approx(rows.sum(), rel=1e-10)


def test_furness_tight_tolerance():
    rng = np.random.default_rng(7)
    seed = rng.random((8, 6)) + 0.05
    rows = rng.random(8) * 100 + 10
    cols = rng.random(6) * 100 + 10
    cols = cols / cols.sum() * rows.sum()
    res = furness(seed, rows, cols, tol=1e-12)
    assert res.max_error < 1e-8
    assert res.iterations < 500


def test_furness_rejects_infeasible():
    seed = np.array([[1.0, 0.0], [0.0, 0.0]])
    with pytest.raises(ValueError):
        furness(seed, np.array([1.0, 1.0]), np.array([1.0, 0.0]))


def test_gravity_formula_and_marginals():
    O = np.array([120.0, 80.0, 60.0])
    D = np.array([90.0, 100.0, 70.0])
    cost = np.array([[1.0, 3.0, 6.0], [2.0, 1.5, 4.0], [5.0, 2.5, 1.0]])
    lam = 0.4
    res = doubly_constrained_gravity(O, D, cost, lam)
    assert res.max_error < 1e-8
    np.testing.assert_allclose(res.matrix.sum(axis=1), O, rtol=1e-9, atol=1e-9)
    np.testing.assert_allclose(res.matrix.sum(axis=0), D, rtol=1e-9, atol=1e-9)
    expected = np.exp(-lam * cost) * res.row_factors[:, None] * res.col_factors[None, :]
    np.testing.assert_allclose(res.matrix, expected, rtol=1e-9, atol=1e-9)


def test_logit_shares_sum_to_one_and_handle_unavailable():
    costs = np.array([[1.0, 2.0, 3.0], [0.5, np.inf, 1.0]])
    shares = logit_share_matrix(costs, 1.0, np.zeros(3))
    np.testing.assert_allclose(shares.sum(axis=1), 1.0, atol=1e-12)
    assert shares[1, 1] == 0.0
    np.testing.assert_allclose(shares[1, [0, 2]].sum(), 1.0, atol=1e-12)
    assert shares[1, 0] > shares[1, 2]  # cheapest available mode in the row


def test_incremental_logit_identity_and_normalisation():
    p0 = np.array([[[0.2, 0.5, 0.3]]])
    c0 = np.array([[[0.1, 0.1, 0.8]]])
    c1 = np.array([[[1.0, 2.0, 3.0]]])
    p1 = incremental_logit_matrix(p0, c0, c1, 0.08)
    np.testing.assert_allclose(p1.sum(axis=2), 1.0, atol=1e-12)
    np.testing.assert_allclose(incremental_logit_matrix(p0, c0, c0, 0.08), p0, atol=1e-12)
    raw = p0[0, 0] * np.exp(-0.08 * (c1[0, 0] - c0[0, 0]))
    np.testing.assert_allclose(p1[0, 0], raw / raw.sum(), atol=1e-12)
    # An unavailable mode (infinite cost) keeps its zero share.
    p_keep = incremental_logit_matrix(p0, np.array([[[0.5, np.inf, 3.0]]]),
                                      np.array([[[2.0, 2.0, 2.0]]]), 0.08)
    np.testing.assert_allclose(p_keep.sum(axis=2), 1.0, atol=1e-12)


def test_composite_cost_matches_direct_formula():
    costs = np.array([[2.0, 4.0, 9.0]])
    lam = 0.1
    got = composite_cost_matrix(costs, lam, 0.1)
    expected = -np.log(np.exp(-lam * costs[0]).sum()) / 0.1
    assert got[0] == pytest.approx(expected, rel=1e-12)


def test_asc_calibration_hits_targets():
    rng = np.random.default_rng(11)
    costs = rng.random((60, 3)) * 10
    modes = ["rail", "bus", "car"]
    targets = {"rail": 0.2, "bus": 0.3, "car": 0.5}
    lam = 0.08
    asc = calibrate_asc_matrix(costs, modes, targets, lam)
    shares = logit_share_matrix(costs, lam, asc)
    np.testing.assert_allclose(shares.mean(axis=0), (0.2, 0.3, 0.5), atol=1e-6)
    # Newton converges to modest ASCs, not a saturated logit.
    assert np.max(np.abs(asc)) < 10.0


def test_asc_calibration_projects_an_infeasible_target():
    # The bus exists in only 10 of 100 rows, so a 30% target is impossible.
    rng = np.random.default_rng(3)
    costs = rng.random((100, 2)) * 5
    costs[10:, 1] = np.inf
    asc = calibrate_asc_matrix(costs, ["rail", "bus"], {"rail": 0.7, "bus": 0.3}, 0.08)
    assert np.all(np.isfinite(asc))
    assert np.max(np.abs(asc)) < 20.0
    shares = logit_share_matrix(costs, 0.08, asc)
    assert shares[:, 1].mean() == pytest.approx(0.1, abs=0.01)  # the feasible cap


def test_furness_rejects_a_non_positive_max_iter():
    from imperialtag.distribution import furness

    with pytest.raises(ValueError):
        furness(np.ones((2, 2)), [1.0, 1.0], [1.0, 1.0], max_iter=0)

def test_nested_composite_cost_uses_beta():
    from imperialtag.distribution import nested_mode_choice
    from imperialtag.nested_logit import mnl_logsum

    costs = np.array([[[1.0, 2.0, 3.0]]])  # one OD pair, three modes
    modes = ["rail", "bus", "car"]
    utilities = {m: -0.08 * c for m, c in zip(modes, costs[0, 0])}
    _, composite = nested_mode_choice(costs, np.zeros(3), None, modes, mu=1.0,
                                      lam=0.08, beta=0.10)
    assert composite[0, 0] == pytest.approx(-mnl_logsum(utilities) / 0.10)
    # Default beta is lam, so the old behaviour is unchanged.
    _, legacy = nested_mode_choice(costs, np.zeros(3), None, modes, mu=1.0, lam=0.08)
    assert legacy[0, 0] == pytest.approx(-mnl_logsum(utilities) / 0.08)

def test_crowding_summary_bands():
    from types import SimpleNamespace

    from imperialtag.distribution import _crowding_summary

    model = SimpleNamespace(services=[
        {"id": "a", "mode": "bus", "headway_min": 10, "capacity": 100},
        {"id": "b", "mode": "bus", "headway_min": 10, "capacity": 100},
    ])
    # 16 h * 6 veh/h * 100 pax = 9,600 capacity-hours per service.
    summary = _crowding_summary(model, {"a": 7_200.0, "b": 12_000.0}, 16.0, 0.3, 1.0)
    assert summary["services"]["a"]["status"] == "seated"
    assert summary["services"]["b"]["status"] == "crushed"
    assert summary["services"]["b"]["crowding_passenger_min"] > 0
    assert summary["summary"]["over_capacity"] == ["b"]

    # The peak factor scales the average load: 0.75 * 2 = 1.5 at the peak.
    peak = _crowding_summary(model, {"a": 7_200.0}, 16.0, 0.3, 2.0)
    assert peak["services"]["a"]["peak_load_factor"] == pytest.approx(1.5)
    assert peak["services"]["a"]["status"] == "crushed"
    assert peak["services"]["a"]["crowding_multiplier"] > summary["services"]["a"]["crowding_multiplier"]

    # A missing capacity is a data gap, not an overload.
    no_cap = _crowding_summary(SimpleNamespace(services=[
        {"id": "c", "mode": "bus", "headway_min": 10}]), {"c": 100.0}, 16.0, 0.3, 1.0)
    assert no_cap["summary"]["no_capacity"] == ["c"]
    assert no_cap["summary"]["over_capacity"] == []


def test_crowding_falls_when_capacity_rises(toy_scenario):
    import copy

    from imperialtag.model import run_model

    scenario = copy.deepcopy(toy_scenario)
    for service in scenario["services"]:
        service["capacity"] = float(service.get("capacity", 90.0))
    baseline = run_model(scenario, use_osm=False)["crowding"]
    assert baseline["scheme"]["summary"]["services"] > 0
    assert baseline["scheme"]["summary"]["max_load_factor"] > 0.0

    upgraded_scenario = copy.deepcopy(scenario)
    for service in upgraded_scenario["services"]:
        service["capacity"] *= 3.0
    upgraded = run_model(upgraded_scenario, use_osm=False)["crowding"]
    assert (upgraded["scheme"]["summary"]["max_load_factor"]
            < baseline["scheme"]["summary"]["max_load_factor"])


def test_crowding_feedback_reaches_costs(toy_scenario):
    import copy

    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result

    scenario = copy.deepcopy(toy_scenario)
    for service in scenario["services"]:
        service["capacity"] = 20.0
    scenario["assumptions"]["values"].update({"crowding_alpha": 1.0,
                                              "crowding_peak_factor": 2.0,
                                              "crowding_iterations": 3})
    feedback = assemble_result(run_model(scenario, use_osm=False))
    assert feedback["crowding"]["feedback"]["enabled"]
    assert feedback["crowding"]["feedback"]["iterations"] >= 1
    assert any(row["crowding_multiplier"] > 1.0
               for row in feedback["crowding"]["scheme"]["services"].values())

    plain_scenario = copy.deepcopy(scenario)
    plain_scenario["assumptions"]["values"]["crowding_iterations"] = 0
    plain = assemble_result(run_model(plain_scenario, use_osm=False))
    assert feedback["tables"]["mode_share"]["scheme"] != plain["tables"]["mode_share"]["scheme"]
