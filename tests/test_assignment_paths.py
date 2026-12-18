"""Path-based assignment: Dijkstra shortest paths and column generation."""

import numpy as np
import pytest

from imperialtag.assignment import (Link, bpr_time, column_generation,
                                   frank_wolfe, relative_gap, shortest_path)


def _grid_links(n: int = 3, t0: float = 1.0, capacity: float = 100.0) -> list[Link]:
    links: list[Link] = []
    for i in range(n):
        for j in range(n):
            for di, dj in ((0, 1), (1, 0)):
                a, b = (i, j), (i + di, j + dj)
                if b[0] >= n or b[1] >= n:
                    continue
                aid, bid = f"n{a[0]}{a[1]}", f"n{b[0]}{b[1]}"
                links.append(Link(f"{aid}->{bid}", aid, bid, t0, capacity))
                links.append(Link(f"{bid}->{aid}", bid, aid, t0, capacity))
    return links


def _assert_path(links: list[Link], origin: str, destination: str,
                 path: list[str]) -> None:
    by_id = {link.id: link for link in links}
    node = origin
    for lid in path:
        assert by_id[lid].tail == node
        node = by_id[lid].head
    assert node == destination


def _cost(links: list[Link], path: list[str], times=None) -> float:
    by_id = {link.id: link for link in links}
    return sum((times or {}).get(lid, by_id[lid].t0) for lid in path)


GRID_OD = [("n00", "n22")]
GRID_DEMAND = np.array([200.0])


def _cg(**kwargs):
    return column_generation(_grid_links(3, capacity=100.0), GRID_OD, GRID_DEMAND,
                             k=2, max_iter=20, tol=1e-4, **kwargs)


# ---------------------------------------------------------------------------
# shortest_path
# ---------------------------------------------------------------------------
def test_shortest_path_on_grid_is_a_valid_minimum_link_path():
    links = _grid_links(3)
    path = shortest_path(links, "n00", "n22")
    assert path is not None
    _assert_path(links, "n00", "n22", path)
    assert len(path) == 4  # uniform times: any monotone 4-link route


def test_shortest_path_uses_supplied_times():
    links = [Link("ab", "A", "B", t0=1.0, capacity=100.0),
             Link("ac", "A", "C", t0=1.0, capacity=100.0),
             Link("cb", "C", "B", t0=1.0, capacity=100.0)]
    assert shortest_path(links, "A", "B") == ["ab"]
    assert shortest_path(links, "A", "B", {"ab": 5.0}) == ["ac", "cb"]
    assert shortest_path(links, "A", "B", np.array([5.0, 1.0, 1.0])) == ["ac", "cb"]


def test_shortest_path_unreachable_and_trivial_od():
    links = [Link("ab", "A", "B", 1.0, 100.0)]
    assert shortest_path(links, "A", "Z") is None
    assert shortest_path(links, "A", "A") == []


# ---------------------------------------------------------------------------
# convergence diagnostics
# ---------------------------------------------------------------------------
def _two_route():
    links = [Link("top", "A", "B", t0=1.0, capacity=50.0),
             Link("bottom", "A", "B", t0=2.0, capacity=500.0)]
    return links, [["top"], ["bottom"]], np.array([100.0])


def test_frank_wolfe_records_the_gap_history():
    links, paths, od = _two_route()
    ue = frank_wolfe(links, paths, od, objective="ue", max_iter=100, tol=1e-4)
    history = ue["gap_history"]
    assert len(history) == ue["iterations"] + 1  # per iteration plus the reported gap
    assert all(np.isfinite(history))
    assert history[0] > 0
    assert history[-1] == pytest.approx(ue["gap"])
    assert history[-1] < history[0]  # the solver made progress


def test_frank_wolfe_reports_hitting_the_iteration_cap():
    links, paths, od = _two_route()
    ue = frank_wolfe(links, paths, od, objective="ue", max_iter=1, tol=0.0)
    assert ue["iterations"] == 1
    assert ue["converged"] is False
    assert len(ue["gap_history"]) == 2


# ---------------------------------------------------------------------------
# relative gap
# ---------------------------------------------------------------------------
def test_relative_gap_measures_excess_over_shortest_path_cost():
    v = np.array([1.0, 1.0])
    t = np.array([2.0, 3.0])
    assert relative_gap(v, t, {("a", "b"): (2.0, 2.0)}) == pytest.approx(0.2)
    assert relative_gap(np.zeros(2), t, {("a", "b"): (2.0, 2.0)}) == 0.0


# ---------------------------------------------------------------------------
# column generation
# ---------------------------------------------------------------------------
def test_column_generation_converges_on_congested_grid():
    out = _cg()
    assert out["converged"]
    assert out["gap"] <= 1e-4
    assert out["iterations"] >= 1
    assert out["gap_history"][-1] <= out["gap_history"][0]
    assert out["gap_history"][-1] < 1e-4
    assert out["added_paths"]  # congestion forced alternatives beyond the initial k
    assert len(out["paths"]) == len(out["path_od"])
    assert set(out["path_od"]) == set(range(len(out["od_pairs"])))
    assert out["link_flows"].shape == (len(_grid_links(3)),)


def test_column_generation_added_paths_join_their_od_group():
    links = _grid_links(3, capacity=100.0)
    out = _cg()
    times = {link.id: float(out["link_times"][i]) for i, link in enumerate(links)}
    for path, od in zip(out["paths"], out["path_od"]):
        origin, destination = out["od_pairs"][od]
        _assert_path(links, origin, destination, path)
    by_od: dict[int, list[float]] = {}
    for path, od in zip(out["paths"], out["path_od"]):
        by_od.setdefault(od, []).append(_cost(links, path, times))
    for costs in by_od.values():
        best = min(costs)
        assert all(c >= best - 1e-9 for c in costs)
    added = set(map(tuple, out["added_paths"]))
    assert added.issubset({tuple(p) for p in out["paths"]})


def test_column_generation_conserves_od_demand():
    links = _grid_links(3, capacity=100.0)
    out = _cg()
    net = {node: 0.0 for link in links for node in (link.tail, link.head)}
    for link, flow in zip(links, out["link_flows"]):
        net[link.tail] -= flow
        net[link.head] += flow
    assert net["n00"] == pytest.approx(-200.0, abs=1e-6)
    assert net["n22"] == pytest.approx(200.0, abs=1e-6)
    for node, value in net.items():
        if node not in ("n00", "n22"):
            assert value == pytest.approx(0.0, abs=1e-6)


def test_equilibrium_total_cost_beats_all_or_nothing():
    links = _grid_links(3, capacity=100.0)
    out = _cg()
    index = {link.id: i for i, link in enumerate(links)}
    v = np.zeros(len(links))
    for (origin, destination), q in zip(GRID_OD, GRID_DEMAND):
        for lid in shortest_path(links, origin, destination):
            v[index[lid]] += q
    t = bpr_time(v, np.array([l.t0 for l in links]),
                 np.array([l.capacity for l in links]))
    aon_cost = float(v @ t)
    assert out["total_time"] <= aon_cost + 1e-9


def test_column_generation_is_deterministic():
    a = _cg()
    b = _cg()
    assert a["paths"] == b["paths"]
    assert a["added_paths"] == b["added_paths"]
    assert a["gap_history"] == b["gap_history"]
    assert a["iterations"] == b["iterations"]
    assert np.array_equal(a["link_flows"], b["link_flows"])


def test_column_generation_skips_unreachable_od_pairs():
    links = _grid_links(2)
    out = column_generation(links, [("n00", "n11"), ("n00", "zz")],
                            [50.0, 25.0], k=2, max_iter=5)
    assert out["od_pairs"] == [("n00", "n11")]
    assert out["od_flows"].tolist() == [50.0]
    assert out["link_flows"].sum() > 0


def test_column_generation_with_no_assignable_demand():
    out = column_generation(_grid_links(2), [("n00", "zz")], [10.0])
    assert out["paths"] == [] and out["converged"]
    assert out["link_flows"].sum() == 0.0


def test_column_generation_is_opt_in_in_the_model(toy_scenario):
    import copy

    from imperialtag.model import run_model

    assert "column_generation" not in run_model(toy_scenario, use_osm=False)["assignment"]
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["curriculum"]["column_generation"] = True
    block = run_model(sc, use_osm=False)["assignment"]["column_generation"]
    assert block["paths"] >= 2
    assert len(block["gap_history"]) == block["iterations"]
    assert block["total_time"] > 0
