"""Demand-to-assignment coupling, path shares and convergence history."""

import numpy as np
import pytest

from imperialtag.assignment import (Link, build_od_network, frank_wolfe,
                                    path_link_incidence)
from imperialtag.model import run_model


def _zones():
    return [
        {"id": "a", "lon": 0.0, "lat": 0.0, "population": 10000, "employment": 5000},
        {"id": "b", "lon": 0.1, "lat": 0.0, "population": 8000, "employment": 9000},
        {"id": "c", "lon": 0.2, "lat": 0.05, "population": 6000, "employment": 4000},
    ]


def _cost():
    return np.array([[0.0, 10.0, 20.0], [10.0, 0.0, 12.0], [20.0, 12.0, 0.0]])


def test_supplied_od_matrix_replaces_synthetic_flows():
    matrix = np.zeros((3, 3))
    matrix[0, 1] = 120.0
    matrix[2, 0] = 30.0
    network = build_od_network(_zones(), _cost(), od_matrix=matrix)
    assert network["od_pairs"] == [("a", "b"), ("c", "a")]
    assert network["od_flows"].tolist() == [120.0, 30.0]
    assert len(network["paths"]) == 4  # k=2 paths per OD pair


def test_default_od_flow_is_still_synthetic():
    network = build_od_network(_zones(), _cost())
    assert len(network["od_pairs"]) > 0
    assert np.all(network["od_flows"] > 0)


def test_od_matrix_is_validated():
    with pytest.raises(ValueError, match="od_matrix must be"):
        build_od_network(_zones(), _cost(), od_matrix=np.zeros((2, 2)))
    bad = np.zeros((3, 3))
    bad[0, 1] = -1.0
    with pytest.raises(ValueError, match="finite and non-negative"):
        build_od_network(_zones(), _cost(), od_matrix=bad)


def _parallel():
    links = [Link("fast", "o", "d", 4.0, 100.0), Link("slow", "o", "d", 6.0, 100.0)]
    paths = [["fast"], ["slow"]]
    return links, paths, np.array([10.0])


def test_frank_wolfe_path_decomposition_matches_link_flows():
    links, paths, od = _parallel()
    res = frank_wolfe(links, paths, od, objective="ue", max_iter=50, tol=1e-8)
    P = path_link_incidence(paths, [link.id for link in links])
    assert np.allclose(P @ res["path_flows"], res["link_flows"])
    assert res["path_shares"].sum() == pytest.approx(1.0)
    assert np.all(res["path_flows"] >= 0)


def test_frank_wolfe_convergence_history_is_bounded_and_informative():
    links, paths, od = _parallel()
    res = frank_wolfe(links, paths, od, objective="ue", max_iter=50, tol=1e-8)
    history = res["convergence"]
    assert len(history) == res["iterations"]
    assert [row["iteration"] for row in history] == list(range(1, len(history) + 1))
    assert history[-1]["gap"] <= history[0]["gap"]
    assert all(np.isfinite(row["objective_value"]) for row in history)


def test_model_feeds_demand_into_assignment_and_reports_traces(toy_scenario):
    assignment = run_model(toy_scenario, use_osm=False)["assignment"]
    assert assignment["enabled"] is True
    assert assignment["od_source"] == "demand.commute.car"
    for key in ("ue", "so", "dial", "probit"):
        summary = assignment[key]
        assert summary["convergence"]
        assert summary["convergence"][0]["iteration"] == 1
    for key in ("ue", "so", "probit"):
        summary = assignment[key]
        assert summary["path_share_summary"]["paths"] > 0
        assert 0.0 <= summary["path_share_summary"]["max"] <= 1.0


def test_model_exposes_dial_and_probit_parameters(toy_scenario):
    assignment = run_model(toy_scenario, use_osm=False)["assignment"]
    assert assignment["dial"]["objective"] == "dial"
    assert assignment["dial"]["theta"] == 1.0
    assert assignment["probit"]["objective"] == "sue_probit"
    assert assignment["probit"]["sigma"] == 0.15
    assert assignment["probit"]["draws"] == 8
    assert assignment["probit"]["seed"] == 2026


def test_teaching_assignment_topic_consumes_dial_and_probit(toy_scenario):
    from imperialtag.teaching import lesson

    assignment = run_model(toy_scenario, use_osm=False)["assignment"]
    row = lesson("assignment", "practitioner", result={"assignment": assignment})
    by_path = {item["path"]: item for item in row["evidence"]}
    assert by_path["assignment.dial"]["available"] is True
    assert by_path["assignment.dial.convergence"]["available"] is True
    assert by_path["assignment.probit"]["available"] is True
    assert by_path["assignment.probit.convergence"]["available"] is True


def test_config_validates_stochastic_assignment_levers(toy_scenario):
    from imperialtag.config import validate_scenario

    bad = dict(toy_scenario)
    bad["assumptions"] = {
        **toy_scenario["assumptions"],
        "values": {**toy_scenario["assumptions"]["values"],
                   "dial_theta": -1.0, "probit_sigma": -0.1, "probit_draws": 0,
                   "probit_seed": "abc"},
    }
    errors = validate_scenario(bad)
    assert any("dial_theta" in error for error in errors)
    assert any("probit_sigma" in error for error in errors)
    assert any("probit_draws" in error for error in errors)
    assert any("probit_seed" in error for error in errors)
