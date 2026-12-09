import math

import pytest

from imperialtag.spatial import (WalkNetwork, equity_severance_audit, hansen_accessibility,
                                 haversine_m)


def _line_network():
    coords = {"s": (0.0, 51.5), "a": (0.001, 51.5), "b": (0.002, 51.5), "c": (0.02, 51.5)}
    # simple chain in metres: s-a 70m, a-b 70m, b-c 1300m
    adj = {"s": [("a", 70.0)], "a": [("s", 70.0), ("b", 70.0)],
           "b": [("a", 70.0), ("c", 500.0)], "c": [("b", 500.0)]}
    return WalkNetwork(coords=coords, adj=adj, source="test")


def test_haversine_known_distances():
    assert haversine_m(-0.1, 51.5, -0.1, 51.5) == pytest.approx(0.0)
    # one degree of latitude ~ 111.2 km
    assert haversine_m(0.0, 51.0, 0.0, 52.0) == pytest.approx(111195, rel=1e-3)


def test_walkshed_thresholds():
    from imperialtag.spatial import walksheds

    net = _line_network()
    zones = {k: {"population": 100.0, "employment": 10.0}
             for k in ("s", "a", "b", "c")}
    out = walksheds(net, ["s"], zones, thresholds=(400, 800))
    assert out["s"][400]["zones"] == ["a", "b", "s"]
    assert out["s"][800]["zones"] == ["a", "b", "c", "s"]
    assert out["s"][400]["population"] == pytest.approx(300.0)


def test_hansen_accessibility_formula():
    costs = {("i", "j"): 0.0, ("i", "k"): 2.0, ("h", "j"): 1.0, ("h", "k"): 1.0}
    emp = {"j": 100.0, "k": 50.0}
    beta = 0.1
    out = hansen_accessibility(["i", "h"], ["j", "k"], costs, emp, beta)
    assert out["i"] == pytest.approx(100 + 50 * math.exp(-0.2))
    assert out["h"] == pytest.approx(150 * math.exp(-0.1))


def test_osm_walk_network_keeps_covered_points():
    import networkx as nx

    g = nx.MultiDiGraph()
    for i, x in enumerate((-0.10, -0.099, -0.098)):
        g.add_node(f"n{i}", x=x, y=51.50)
    g.add_edge("n0", "n1", length=70.0)
    g.add_edge("n1", "n2", length=70.0)
    coords = {"a": (-0.10, 51.50), "b": (-0.098, 51.50), "far": (2.0, 48.0)}
    net = WalkNetwork._from_osm(coords, g)
    assert net.source == "osm"
    assert net.distance("a", "b") == pytest.approx(140.0)
    assert net.adj["far"] == []


def test_equity_audit_flags_deprived_and_car_free():
    zones = [
        {"id": "d", "name": "Deprived", "imd_decile": 2, "car_ownership": 0.6},
        {"id": "c", "name": "Car free", "imd_decile": 8, "car_ownership": 0.2},
        {"id": "r", "name": "Affluent", "imd_decile": 9, "car_ownership": 0.7},
        {"id": "n", "name": "No change", "imd_decile": 2, "car_ownership": 0.4},
    ]
    base = {"d": 10.0, "c": 10.0, "r": 10.0, "n": 10.0}
    scheme = {"d": 5.0, "c": 6.0, "r": 5.0, "n": 10.0}
    flags = equity_severance_audit(zones, base, scheme)
    flagged = {f["zone"]: f for f in flags}
    assert set(flagged) == {"d", "c"}
    assert flagged["d"]["severity"] == "major"
    assert flagged["d"]["reason"] == "deprived"
    assert flagged["c"]["reason"] == "car-free"
