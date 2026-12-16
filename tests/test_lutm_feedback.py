"""Tests for the Manheim LUTM supply feedback and convergence diagnostics."""

import copy

import numpy as np
import pytest

from imperialtag.lutm import estimate_elasticities, run_lutm

COSTS = np.array([[1.0, 2.0, 3.0],
                  [2.0, 1.0, 4.0],
                  [3.0, 4.0, 1.0]])


def make_zones():
    return [
        {"id": "a", "population": 100.0, "employment": 50.0},
        {"id": "b", "population": 60.0, "employment": 80.0},
        {"id": "c", "population": 30.0, "employment": 20.0},
    ]


def make_transport(costs=COSTS, accessibility=(3.0, 1.0, 2.0)):
    costs = np.asarray(costs, dtype=float)
    accessibility = np.asarray(accessibility, dtype=float)

    def transport_fn(zones):
        pop = np.array([z["population"] for z in zones])
        emp = np.array([z["employment"] for z in zones])
        return {
            "od": np.outer(pop, emp),
            "costs": costs.copy(),
            "accessibility": accessibility.copy(),
            "service": np.ones(len(zones)),
        }

    return transport_fn


def test_costs_rise_as_od_grows():
    zones = make_zones()
    out = run_lutm(zones, make_transport(), years=5)
    year_costs = [np.asarray(row["costs"]) for row in out["years"]]
    # Year 1 has no previous load: base costs. Later years only add congestion.
    assert np.allclose(year_costs[0], COSTS)
    assert np.all(year_costs[-1] >= COSTS - 1e-12)
    assert np.mean(year_costs[-1]) > np.mean(year_costs[0])
    # A larger capacity proxy means less congestion.
    tight = run_lutm(zones, make_transport(), years=5, capacity_scale=0.5)
    loose = run_lutm(zones, make_transport(), years=5, capacity_scale=10.0)
    assert (np.mean(tight["years"][-1]["costs"])
            > np.mean(loose["years"][-1]["costs"]))
    # alpha=0 disables the feedback entirely.
    off = run_lutm(zones, make_transport(), years=3, congestion_alpha=0.0)
    assert all(np.allclose(row["costs"], COSTS) for row in off["years"])


def test_residual_history_and_convergence_flag():
    out = run_lutm(make_zones(), make_transport(), years=4)
    history = out["residual_history"]
    assert len(history) == 4
    assert [h["year"] for h in history] == [1, 2, 3, 4]
    for h in history:
        assert {"year", "population", "employment", "accessibility"} <= set(h)
        assert h["population"] >= 0.0
        assert h["employment"] >= 0.0
    # No prior accessibility exists in year 1.
    assert history[0]["accessibility"] is None
    assert all(h["accessibility"] is not None for h in history[1:])
    assert out["converged"] is False
    # The tolerance is configurable: a loose one converges.
    loose = run_lutm(make_zones(), make_transport(), years=4, tol=1.0)
    assert loose["converged"] is True


def test_estimate_elasticities_recovers_known_slope():
    access = np.array([1.0, 1.25, 1.6, 2.0, 2.5])
    history = [
        {"accessibility": np.array([a, 0.8 * a]),
         "population": np.array([100.0, 50.0]) * a ** 0.2,
         "employment": np.array([80.0, 40.0]) * a ** 0.1}
        for a in access
    ]
    est = estimate_elasticities(history)
    assert est["pop_elasticity"] == pytest.approx(0.2, rel=1e-9)
    assert est["emp_elasticity"] == pytest.approx(0.1, rel=1e-9)
    assert est["r2_pop"] == pytest.approx(1.0)
    assert est["r2_emp"] == pytest.approx(1.0)
    assert est["n"] == 8  # 4 year transitions x 2 zones


def test_estimate_elasticities_short_history():
    est = estimate_elasticities(
        [{"accessibility": 1.0, "population": 10.0, "employment": 5.0}])
    assert est == {"pop_elasticity": 0.0, "emp_elasticity": 0.0,
                   "r2_pop": 0.0, "r2_emp": 0.0, "n": 0}


def test_input_zones_are_not_mutated():
    zones = make_zones()
    snapshot = copy.deepcopy(zones)
    out = run_lutm(zones, make_transport(), years=3)
    assert zones == snapshot
    assert out["final_zones"] is not zones


def test_run_lutm_is_deterministic():
    first = run_lutm(make_zones(), make_transport(), years=4)
    second = run_lutm(make_zones(), make_transport(), years=4)
    assert first["summary"] == second["summary"]
    assert first["residual_history"] == second["residual_history"]
    for row_a, row_b in zip(first["years"], second["years"]):
        for key in ("population", "employment", "od_matrix", "costs", "accessibility"):
            assert np.array_equal(row_a[key], row_b[key])


def test_run_lutm_keeps_existing_return_keys():
    out = run_lutm(make_zones(), make_transport(), years=2)
    assert {"years", "final_zones", "converged", "summary"} <= set(out)
    assert {"years", "population_total", "employment_total", "accessibility_mean",
            "last_change", "converged", "elasticities"} <= set(out["summary"])
