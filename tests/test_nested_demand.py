"""Demand-level tests for the opt-in nested-active mode choice."""

import copy

import numpy as np
import pytest

from imperialtag.config import normalise_scenario
from imperialtag.distribution import NESTED_MODES, nested_mode_choice
from imperialtag.model import run_model


def _nested(toy_scenario, mu: float = 0.5) -> dict:
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["curriculum"]["mode_choice"] = "nested"
    sc["assumptions"]["values"]["nest_mu"] = mu
    sc["assumptions"]["values"]["mode_targets"] = {
        "rail": 0.20, "bus": 0.25, "car": 0.40, "cycle": 0.15}
    return normalise_scenario(sc)


def test_default_mode_choice_is_unchanged(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    assert run["demand"].modes == ["rail", "bus", "car", "cycle"]
    assert "walk" not in run["demand"].mode_share_base


def test_mixed_logit_comparison_is_opt_in(toy_scenario):
    base = run_model(toy_scenario, use_osm=False)["appraisal"]["advanced"]["nested_logit"]
    assert "mixed" not in base
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["values"]["mixed_logit_sigma"] = 0.6
    sc["assumptions"]["values"]["mixed_logit_draws"] = 64
    report = run_model(normalise_scenario(sc), use_osm=False)["appraisal"]["advanced"]["nested_logit"]
    assert report["mixed"]["sigma"] == 0.6
    assert sum(report["mixed"]["shares_scheme"].values()) == pytest.approx(1.0, abs=1e-4)


def test_nested_mode_choice_adds_walk_and_keeps_choice_probabilities(toy_scenario):
    run = run_model(_nested(toy_scenario), use_osm=False)
    demand = run["demand"]
    assert demand.modes == list(NESTED_MODES)
    assert demand.modes[-1] == "walk"
    assert "walk" in demand.mode_share_base
    for purpose in ("commute", "business", "leisure"):
        arrays = demand.purposes[purpose]["arrays"]
        p0, C0 = arrays["p0"], arrays["C0"]
        feasible = np.isfinite(C0)
        assert np.allclose(p0.sum(axis=2)[feasible], 1.0, atol=1e-9)
        assert np.all(p0 >= 0.0)
    assert run["appraisal"]["npv"]["bcr"] > 0


def test_nested_mu_changes_mode_shares(toy_scenario):
    independent = run_model(_nested(toy_scenario, mu=1.0), use_osm=False)["demand"]
    nested = run_model(_nested(toy_scenario, mu=0.2), use_osm=False)["demand"]
    differences = {m: abs(nested.mode_share_scheme[m] - independent.mode_share_scheme[m])
                   for m in NESTED_MODES}
    assert max(differences.values()) > 1e-6


def test_nested_mu_one_matches_mnl():
    costs = np.array([[[1.0, 2.0, 3.0]], [[0.5, 4.0, 2.0]]])
    asc = np.array([0.1, -0.2, 0.0])
    modes = ["a", "b", "c"]
    nests = {"n1": ("a", "b"), "n2": ("c",)}
    probs, composite = nested_mode_choice(costs, asc, np.zeros((2, 3)), modes,
                                          nests, mu=1.0, lam=0.5)
    for row in range(2):
        utility = -0.5 * costs[row, 0] + asc
        exps = np.exp(utility - utility.max())
        assert probs[row, 0] == pytest.approx(exps / exps.sum(), rel=1e-12)
        # The composite cost follows the MNL convention: no ASC in the logsum.
        cost_utility = -0.5 * costs[row, 0]
        cost_exps = np.exp(cost_utility - cost_utility.max())
        assert composite[row, 0] == pytest.approx(
            -(cost_utility.max() + np.log(cost_exps.sum())) / 0.5, rel=1e-12)


def test_walk_carries_positive_demand(toy_scenario):
    demand = run_model(_nested(toy_scenario), use_osm=False)["demand"]
    walk_col = NESTED_MODES.index("walk")
    total = sum(demand.purposes[p]["arrays"]["p0"][..., walk_col].sum()
                for p in ("commute", "business", "leisure"))
    assert total > 1e-6


def test_mixed_logit_with_negligible_sigma_matches_mnl(toy_scenario):
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["values"]["mixed_logit_sigma"] = 1e-9
    sc["assumptions"]["values"]["mixed_logit_draws"] = 16
    report = run_model(normalise_scenario(sc), use_osm=False)["appraisal"]["advanced"]["nested_logit"]
    # With no heterogeneity the mixed shares must equal MNL, which only holds
    # when the mixed model receives the same logit scale.
    for mode, share in report["mixed"]["shares_scheme"].items():
        assert share == pytest.approx(report["mnl"]["shares_scheme"][mode], abs=1e-4)