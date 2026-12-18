"""Probit and Dial stochastic assignment: loading, MSA and diagnostics."""

import numpy as np
import pytest

from imperialtag.assignment import (Link, dial, path_cost_covariance,
                                    path_link_incidence,
                                    stochastic_user_equilibrium_probit)


def _parallel():
    links = [Link("fast", "o", "d", 4.0, 100.0), Link("slow", "o", "d", 6.0, 100.0)]
    paths = [["fast"], ["slow"]]
    return links, paths, np.array([10.0])


def test_probit_is_deterministic_for_a_seed_and_conserves_demand():
    links, paths, od = _parallel()
    a = stochastic_user_equilibrium_probit(links, paths, od, sigma=0.2, draws=16,
                                           seed=7, max_iter=100, tol=1e-6)
    b = stochastic_user_equilibrium_probit(links, paths, od, sigma=0.2, draws=16,
                                           seed=7, max_iter=100, tol=1e-6)
    assert a["objective"] == "sue_probit"
    assert a["method"] == "monte_carlo"
    assert np.array_equal(a["link_flows"], b["link_flows"])
    assert a["link_flows"].sum() == pytest.approx(od.sum())
    assert a["path_shares"].sum() == pytest.approx(1.0)
    assert len(a["convergence"]) == a["iterations"]
    assert all(np.isfinite(row["gap"]) for row in a["convergence"])


def test_probit_zero_sigma_is_pure_aon_msa():
    links, paths, od = _parallel()
    res = stochastic_user_equilibrium_probit(links, paths, od, sigma=0.0, draws=4,
                                             seed=1, max_iter=50, tol=1e-9)
    assert np.all(np.isfinite(res["link_flows"]))
    assert res["link_flows"].sum() == pytest.approx(od.sum())


def test_probit_rejects_bad_parameters():
    links, paths, od = _parallel()
    with pytest.raises(ValueError):
        stochastic_user_equilibrium_probit(links, paths, od, sigma=-0.1)
    with pytest.raises(ValueError):
        stochastic_user_equilibrium_probit(links, paths, od, draws=0)
    with pytest.raises(ValueError):
        stochastic_user_equilibrium_probit(links, paths, od, method="quadrature")


# ---------------------------------------------------------------------------
# Analytical Clark probit
# ---------------------------------------------------------------------------
def test_analytical_probit_is_deterministic_and_reports_diagnostics():
    links, paths, od = _parallel()
    a = stochastic_user_equilibrium_probit(links, paths, od, sigma=0.2,
                                           max_iter=200, tol=1e-6,
                                           method="analytical")
    b = stochastic_user_equilibrium_probit(links, paths, od, sigma=0.2,
                                           max_iter=200, tol=1e-6,
                                           method="analytical")
    assert a["objective"] == "sue_probit"
    assert a["method"] == "analytical"
    assert "draws" not in a and "seed" not in a
    assert np.array_equal(a["link_flows"], b["link_flows"])
    assert np.array_equal(a["path_shares"], b["path_shares"])
    assert a["link_flows"].sum() == pytest.approx(od.sum())
    assert a["path_shares"].sum() == pytest.approx(1.0)
    assert len(a["convergence"]) == a["iterations"]
    assert all(np.isfinite(row["gap"]) for row in a["convergence"])


def test_analytical_probit_agrees_with_monte_carlo_on_a_parallel_network():
    """Both loaders solve the same two-path probit SUE.

    Documented tolerance: with 256 draws the Monte Carlo direction is noisy at
    the few-percent level, so the link flows must agree within 1% of the OD
    demand (0.1 vehicles here).
    """
    links, paths, od = _parallel()
    mc = stochastic_user_equilibrium_probit(links, paths, od, sigma=0.15,
                                            draws=256, seed=7, max_iter=300,
                                            tol=1e-4, method="monte_carlo")
    an = stochastic_user_equilibrium_probit(links, paths, od, sigma=0.15,
                                            max_iter=300, tol=1e-4,
                                            method="analytical")
    assert np.allclose(mc["link_flows"], an["link_flows"], atol=0.01 * od.sum())
    assert mc["link_flows"].sum() == pytest.approx(an["link_flows"].sum())


def test_path_cost_covariance_counts_shared_links():
    links = [Link("a", "o", "m", 2.0, 100.0), Link("b", "m", "d", 3.0, 100.0),
             Link("c", "m", "e", 4.0, 100.0)]
    paths = [["a", "b"], ["a", "c"]]
    P = path_link_incidence(paths, [link.id for link in links])
    cov = path_cost_covariance(P, [2.0, 3.0, 4.0], sigma=0.5)
    # Shared link a: sigma^2 * t_a^2 = 0.25 * 4.
    assert cov[0, 1] == pytest.approx(1.0)
    assert cov[0, 0] == pytest.approx(0.25 * (2.0 ** 2 + 3.0 ** 2))
    assert cov[1, 1] == pytest.approx(0.25 * (2.0 ** 2 + 4.0 ** 2))
    # Disjoint paths are uncorrelated.
    P2 = path_link_incidence([["b"], ["c"]], [link.id for link in links])
    assert path_cost_covariance(P2, [2.0, 3.0, 4.0], sigma=0.5)[0, 1] == 0.0


def test_shared_links_raise_the_favourite_path_share():
    # Same path means (4 and 6 min); as the shared link carries more of the
    # time, the positive correlation between the two path costs grows and the
    # cheaper path's share must rise.
    def shares(shared_time: float):
        links = [Link("a", "o", "d", 4.0 - shared_time, 1e12),
                 Link("b", "o", "d", 6.0 - shared_time, 1e12),
                 Link("s", "o", "x", shared_time, 1e12)]
        res = stochastic_user_equilibrium_probit(
            links, [["a", "s"], ["b", "s"]], np.array([10.0]), sigma=0.5,
            max_iter=1, method="analytical")
        return res["path_shares"]

    independent = shares(0.0)
    overlapping = shares(1.0)
    assert independent[0] == pytest.approx(1.0 - independent[1])
    assert overlapping[0] > independent[0] > 0.5


def test_analytical_probit_merges_identical_padded_paths():
    links, _, od = _parallel()
    res = stochastic_user_equilibrium_probit(links, [["fast"], ["fast"]], od,
                                             sigma=0.2, max_iter=50,
                                             method="analytical")
    assert np.all(np.isfinite(res["link_flows"]))
    assert res["link_flows"].sum() == pytest.approx(od.sum())
    assert res["path_shares"][1] == 0.0


def test_dial_dispersion_parameter_orders_the_loading():
    links, paths, od = _parallel()
    dispersed = dial(links, paths, od, theta=0.1, max_iter=200, tol=1e-8)
    sharp = dial(links, paths, od, theta=10.0, max_iter=200, tol=1e-8)
    assert dispersed["link_flows"].sum() == pytest.approx(od.sum())
    assert sharp["link_flows"].sum() == pytest.approx(od.sum())
    # Higher theta puts more flow on the faster link.
    assert sharp["link_flows"][0] > dispersed["link_flows"][0]
    assert sharp["link_flows"][1] < dispersed["link_flows"][1]


def test_dial_convergence_diagnostics():
    links, paths, od = _parallel()
    res = dial(links, paths, od, theta=1.0, max_iter=100, tol=1e-6)
    assert res["objective"] == "dial"
    assert res["theta"] == 1.0
    assert len(res["convergence"]) == res["iterations"]
    assert res["convergence"][0]["iteration"] == 1
    assert all(np.isfinite(row["gap"]) for row in res["convergence"])


def test_dial_rejects_negative_theta():
    links, paths, od = _parallel()
    with pytest.raises(ValueError):
        dial(links, paths, od, theta=-1.0)
