"""Tests for the mixed (random-coefficient) logit module."""

import math

import numpy as np
import pytest

from imperialtag.mixed_logit import (compare_with_mnl, halton_draws,
                                    mixed_logit_cv, mixed_logit_shares,
                                    normal_draws)


def _mnl_shares(costs, lam=1.0):
    utilities = {a: -lam * c for a, c in costs.items()}
    top = max(utilities.values())
    weights = {a: math.exp(u - top) for a, u in utilities.items()}
    total = sum(weights.values())
    return {a: w / total for a, w in weights.items()}


def test_zero_sigma_reproduces_mnl():
    costs = {"car": 3.0, "rail": 2.0, "bus": 2.5}
    sigma = {a: 0.0 for a in costs}
    result = mixed_logit_shares(costs, sigma, draws=64, seed=7)
    expected = _mnl_shares(costs)
    for alternative, share in expected.items():
        assert result["shares"][alternative] == pytest.approx(share, abs=1e-12)
    assert max(result["simulation_error"].values()) == pytest.approx(0.0, abs=1e-12)


def test_shares_sum_to_one():
    result = mixed_logit_shares({"a": 1.0, "b": 2.0, "c": 0.5},
                                {"a": 0.4, "b": 0.2, "c": 0.1}, draws=128)
    assert sum(result["shares"].values()) == pytest.approx(1.0, abs=1e-12)
    assert result["draws"] == 128 and result["seed"] == 0


def test_identical_alternatives_get_equal_shares():
    result = mixed_logit_shares({"a": 1.5, "b": 1.5}, {"a": 0.3, "b": 0.3},
                                draws=256)
    tolerance = 5.0 * (result["simulation_error"]["a"]
                       + result["simulation_error"]["b"])
    assert abs(result["shares"]["a"] - result["shares"]["b"]) < tolerance
    assert result["shares"]["a"] == pytest.approx(0.5, abs=0.05)


def test_same_seed_reproduces_and_other_seed_differs():
    costs, sigma = {"a": 1.0, "b": 2.0}, {"a": 0.5, "b": 0.5}
    first = mixed_logit_shares(costs, sigma, draws=64, seed=3)
    again = mixed_logit_shares(costs, sigma, draws=64, seed=3)
    other = mixed_logit_shares(costs, sigma, draws=64, seed=4)
    assert first["shares"] == again["shares"]
    assert first["shares"] != other["shares"]


def test_cv_positive_when_costs_fall():
    result = mixed_logit_cv({"car": 5.0, "bus": 3.0}, {"car": 4.0, "bus": 2.5},
                            {"car": 0.5, "bus": 0.3}, draws=128, seed=1)
    assert result["cv"] > 0.0
    assert result["se"] >= 0.0
    assert result["draws"] == 128 and result["seed"] == 1


def test_zero_sigma_cv_matches_mnl():
    cost0, cost1 = {"a": 2.0, "b": 1.0}, {"a": 1.5, "b": 1.0}
    result = mixed_logit_cv(cost0, cost1, {"a": 0.0, "b": 0.0}, draws=32)

    def logsum(costs):
        return math.log(sum(math.exp(-c) for c in costs.values()))

    assert result["cv"] == pytest.approx(logsum(cost1) - logsum(cost0), abs=1e-12)
    assert result["se"] == pytest.approx(0.0, abs=1e-12)


def test_more_draws_reduce_simulation_error():
    costs = {"a": 1.0, "b": 2.0, "c": 3.0}
    sigma = {"a": 0.5, "b": 0.5, "c": 0.5}
    coarse = mixed_logit_shares(costs, sigma, draws=32)
    fine = mixed_logit_shares(costs, sigma, draws=2048)
    assert max(fine["simulation_error"].values()) < max(coarse["simulation_error"].values())


def test_halton_values_and_distinct_columns():
    draws = halton_draws(64, 4, seed=2)
    assert draws.shape == (64, 4)
    assert np.all(draws > 0.0) and np.all(draws < 1.0)
    for i in range(4):
        for j in range(i + 1, 4):
            assert not np.allclose(draws[:, i], draws[:, j])


def test_normal_draws_are_finite_and_cached():
    z = normal_draws(128, 3, seed=5)
    assert z.shape == (128, 3)
    assert np.all(np.isfinite(z))
    assert np.array_equal(z, normal_draws(128, 3, seed=5))
    assert not np.array_equal(z, normal_draws(128, 3, seed=6))


def test_compare_with_mnl_reports_differences():
    report = compare_with_mnl({"car": 3.0, "rail": 2.0}, {"car": 2.0, "rail": 2.0},
                              {"car": 0.6, "rail": 0.2}, draws=128)
    assert set(report["mnl"]["shares_scheme"]) == {"car", "rail"}
    assert set(report["mixed"]["shares_scheme"]) == {"car", "rail"}
    assert report["mixed"]["cv"] > 0.0
    assert report["cv_difference"] == pytest.approx(
        report["mixed"]["cv"] - report["mnl"]["cv"])


def test_mismatched_alternatives_raise():
    with pytest.raises(ValueError):
        mixed_logit_cv({"a": 1.0}, {"b": 1.0}, {"a": 0.0})


def test_unavailable_alternatives_give_zero_shares():
    import math

    from imperialtag.mixed_logit import mixed_logit_shares

    out = mixed_logit_shares({"a": math.inf, "b": math.inf}, {})
    assert out["shares"] == {"a": 0.0, "b": 0.0}