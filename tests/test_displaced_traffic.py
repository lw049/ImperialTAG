"""Demand-coupled assignment: OD matrix input and link-level displaced car-km."""

import numpy as np
import pytest

from imperialtag.assignment import build_od_network, displaced_car_traffic
from imperialtag.model import run_model


def _zones():
    return [
        {"id": "a", "lon": -0.30, "lat": 51.50, "population": 40000, "employment": 30000},
        {"id": "b", "lon": -0.28, "lat": 51.50, "population": 30000, "employment": 20000},
        {"id": "c", "lon": -0.20, "lat": 51.52, "population": 20000, "employment": 10000},
    ]


def _costs():
    return np.array([[0.0, 2.0, 5.0], [2.0, 0.0, 4.0], [5.0, 4.0, 0.0]])


# ---------------------------------------------------------------------------
# OD matrix coupling
# ---------------------------------------------------------------------------
def test_build_od_network_uses_the_supplied_matrix():
    od = np.zeros((3, 3))
    od[0, 1] = 100.0
    net = build_od_network(_zones(), _costs(), k=1, od_matrix=od)
    assert net["od_flows"].sum() == pytest.approx(100.0)
    assert len(net["od_flows"]) == len(net["od_pairs"])

    empty = build_od_network(_zones(), _costs(), k=1, od_matrix=np.zeros((3, 3)))
    assert empty["od_flows"].sum() == 0.0


def test_build_od_network_accepts_a_pair_dict():
    net = build_od_network(_zones(), _costs(), k=1,
                           od_matrix={("a", "b"): 50.0, ("nope", "b"): 999.0})
    assert net["od_flows"].sum() == pytest.approx(50.0)


def test_build_od_network_rejects_a_wrong_shape():
    with pytest.raises(ValueError):
        build_od_network(_zones(), _costs(), od_matrix=np.zeros((2, 2)))


# ---------------------------------------------------------------------------
# Displaced car traffic
# ---------------------------------------------------------------------------
def test_displaced_car_traffic_attributes_link_level_reductions():
    base_od = np.zeros((3, 3))
    base_od[0, 1] = 300.0
    scheme_od = np.zeros((3, 3))
    scheme_od[0, 1] = 120.0
    out = displaced_car_traffic(_zones(), _costs(), _costs(), base_od, scheme_od, k=1)
    assert out["unit"] == "vehicle-km per modelled period"
    assert out["base_vkm"] > out["scheme_vkm"]
    assert out["displaced_vkm"] > 0
    assert out["induced_vkm"] == pytest.approx(0.0, abs=1e-3)
    assert out["net_vkm"] == pytest.approx(
        out["induced_vkm"] - out["displaced_vkm"], abs=1e-3)
    assert out["top_links"] and out["top_links"][0]["displaced_vkm"] > 0


def test_displaced_car_traffic_reports_induced_traffic_when_demand_rises():
    base_od = np.zeros((3, 3))
    base_od[0, 1] = 100.0
    scheme_od = np.zeros((3, 3))
    scheme_od[0, 1] = 250.0
    out = displaced_car_traffic(_zones(), _costs(), _costs(), base_od, scheme_od, k=1)
    assert out["induced_vkm"] > 0
    assert out["displaced_vkm"] == pytest.approx(0.0, abs=1e-3)
    assert out["net_vkm"] > 0


def test_displaced_car_traffic_accepts_pair_dicts():
    out = displaced_car_traffic(_zones(), _costs(), _costs(),
                                {("a", "b"): 200.0}, {("a", "b"): 100.0}, k=1)
    assert out["displaced_vkm"] > 0


# ---------------------------------------------------------------------------
# Demand level
# ---------------------------------------------------------------------------
def test_run_model_reports_displaced_traffic(toy_scenario):
    block = run_model(toy_scenario, use_osm=False)["assignment"]["displaced_traffic"]
    assert block["unit"] == "vehicle-km per modelled period"
    assert block["base_vkm"] > 0 and block["scheme_vkm"] > 0
    assert block["displaced_vkm"] >= 0 and block["induced_vkm"] >= 0
    assert block["net_vkm"] == pytest.approx(
        block["induced_vkm"] - block["displaced_vkm"], abs=1e-3)
    assert 1 <= len(block["top_links"]) <= block["n_links"]


def test_displaced_traffic_reuses_one_network_when_availability_matches(monkeypatch):
    from imperialtag import assignment

    calls = []
    real = assignment.build_od_network

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(assignment, "build_od_network", counting)
    od_base = np.array([[0.0, 100.0, 50.0], [80.0, 0.0, 30.0], [20.0, 10.0, 0.0]])
    out = displaced_car_traffic(_zones(), _costs(), _costs() * 0.9, od_base,
                                od_base * 0.9, k=1)
    assert len(calls) == 1
    assert out["n_links"] > 0


def test_reused_network_carries_the_scheme_demand():
    zones, costs = _zones(), _costs()
    od_base = np.array([[0.0, 100.0, 50.0], [80.0, 0.0, 30.0], [20.0, 10.0, 0.0]])
    od_scheme = od_base * 0.5
    base = build_od_network(zones, costs, k=1, od_matrix=od_base)
    fresh = build_od_network(zones, costs * 0.9, k=1, od_matrix=od_scheme)
    position = {zone["id"]: i for i, zone in enumerate(zones)}
    reused = np.array([od_scheme[position[o], position[d]] for o, d in base["od_pairs"]])
    np.testing.assert_allclose(reused, fresh["od_flows"])