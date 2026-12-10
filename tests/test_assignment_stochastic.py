"""Probit and Dial stochastic assignment: loading, MSA and diagnostics."""

import numpy as np
import pytest

from imperialtag.assignment import (Link, dial,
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
