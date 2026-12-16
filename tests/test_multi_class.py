"""Multi-class traffic assignment: shared BPR network, class-specific VOT, MSA."""

import numpy as np
import pytest

from imperialtag.assignment import (Link, class_share_summary, frank_wolfe,
                                   multi_class_msa)


def _parallel_links() -> list[Link]:
    # One OD (A -> B) with two routes: the direct link and a two-link detour of
    # equal free-flow time but different capacity, so congestion decides the split.
    return [Link("direct", "A", "B", 1.0, 100.0),
            Link("d1", "A", "M", 0.5, 150.0),
            Link("d2", "M", "B", 0.5, 150.0)]


PARALLEL_PATHS = [["direct"], ["d1", "d2"]]


def _two_od_network(capacity: float = 1000.0) -> tuple[list[Link], list[list[str]]]:
    # OD1 A -> D (paths [ab, bd] and [ac, cd]), OD2 B -> C (paths [bc] and [ba, ac]).
    # The first path of each OD is always cheaper at this capacity.
    links = [Link("ab", "A", "B", 1.0, capacity), Link("bd", "B", "D", 1.0, capacity),
             Link("ac", "A", "C", 5.0, capacity), Link("cd", "C", "D", 5.0, capacity),
             Link("bc", "B", "C", 1.0, capacity), Link("ba", "B", "A", 5.0, capacity)]
    paths = [["ab", "bd"], ["ac", "cd"], ["bc"], ["ba", "ac"]]
    return links, paths


def _node_balance(links: list[Link], flows: np.ndarray) -> dict[str, float]:
    net = {node: 0.0 for link in links for node in (link.tail, link.head)}
    for link, flow in zip(links, flows):
        net[link.tail] -= float(flow)
        net[link.head] += float(flow)
    return net


def test_class_link_flows_sum_to_total():
    out = multi_class_msa(_parallel_links(), PARALLEL_PATHS,
                          {"car": [120.0], "lgv": [80.0]})
    total = sum(np.asarray(block["link_flows"]) for block in out["classes"].values())
    assert np.allclose(total, out["link_flows"])
    assert out["link_flows"].sum() > 0.0


def test_single_class_matches_frank_wolfe_total_time():
    links = _parallel_links()
    fw = frank_wolfe(links, PARALLEL_PATHS, [200.0], max_iter=500, tol=1e-8)
    mc = multi_class_msa(links, PARALLEL_PATHS, {"all": [200.0]}, max_iter=3000)
    assert mc["total_time"] == pytest.approx(fw["total_time"], rel=0.05)
    assert mc["gap"] < 0.01


def test_vot_scales_perceived_cost_but_not_route_choice():
    # On a toll-free network vot multiplies every path cost of a class, so the
    # cheapest path - and the assigned flows - stay the same for all classes;
    # only the perceived mean cost scales.  A time-only BPR network therefore
    # cannot make a high-VOT class travel faster than a low-VOT one at equal demand.
    links = _parallel_links()
    low = multi_class_msa(links, PARALLEL_PATHS, {"commuter": [200.0]}, {"commuter": 1.0})
    high = multi_class_msa(links, PARALLEL_PATHS, {"business": [200.0]}, {"business": 4.0})
    assert np.allclose(low["link_flows"], high["link_flows"])
    assert high["classes"]["business"]["mean_path_cost"] == pytest.approx(
        4.0 * low["classes"]["commuter"]["mean_path_cost"])


def test_zero_demand_class_is_skipped():
    out = multi_class_msa(_parallel_links(), PARALLEL_PATHS,
                          {"car": [150.0], "empty": [0.0]})
    assert out["classes"]["empty"]["total_time"] == 0.0
    assert out["classes"]["empty"]["mean_path_cost"] == 0.0
    assert not np.any(out["classes"]["empty"]["link_flows"])
    assert out["per_class_gap"]["empty"] == 0.0
    assert out["classes"]["car"]["total_time"] > 0.0


def test_all_classes_empty_still_returns_a_result():
    out = multi_class_msa(_parallel_links(), PARALLEL_PATHS, {})
    assert out["classes"] == {}
    assert out["total_time"] == 0.0 and out["gap"] == 0.0
    assert not np.any(out["link_flows"])


def test_gap_is_non_increasing_over_the_first_iterations():
    # The 1/k MSA gap can wobble later, so check the first few steps only.
    gaps = [multi_class_msa(_parallel_links(), PARALLEL_PATHS, {"car": [200.0]},
                            max_iter=k)["gap"] for k in range(1, 4)]
    assert all(b <= a for a, b in zip(gaps, gaps[1:])), gaps
    assert gaps[-1] < gaps[0]


def test_multi_class_is_deterministic():
    kwargs = dict(od_flows_by_class={"car": [120.0], "lgv": [80.0]},
                  value_of_time_by_class={"car": 1.0, "lgv": 2.5}, max_iter=50)
    a = multi_class_msa(_parallel_links(), PARALLEL_PATHS, **kwargs)
    b = multi_class_msa(_parallel_links(), PARALLEL_PATHS, **kwargs)
    assert a["iterations"] == b["iterations"]
    assert a["gap"] == b["gap"] and a["per_class_gap"] == b["per_class_gap"]
    assert np.array_equal(a["link_flows"], b["link_flows"])
    for name in a["classes"]:
        assert np.array_equal(a["classes"][name]["link_flows"],
                              b["classes"][name]["link_flows"])


def test_per_od_demand_matches_equivalent_per_path_demand():
    links, paths = _two_od_network()
    per_od = multi_class_msa(links, paths, {"car": [80.0, 40.0]})
    # Each OD has two paths and the first is always cheaper: [q, 0] per OD is
    # the same loading expressed one entry per path.
    per_path = multi_class_msa(links, paths, {"car": [80.0, 0.0, 40.0, 0.0]})
    assert np.allclose(per_od["link_flows"], per_path["link_flows"])
    assert per_od["total_time"] == pytest.approx(per_path["total_time"])


def test_per_od_loading_conserves_demand_at_nodes():
    links, paths = _two_od_network()
    out = multi_class_msa(links, paths, {"car": [80.0, 40.0], "lgv": [20.0, 10.0]})
    net = _node_balance(links, out["link_flows"])
    # Origins send, destinations receive, everything else balances.
    assert net["A"] == pytest.approx(-100.0, abs=1e-6)
    assert net["B"] == pytest.approx(-50.0, abs=1e-6)
    assert net["C"] == pytest.approx(50.0, abs=1e-6)
    assert net["D"] == pytest.approx(100.0, abs=1e-6)


def test_invalid_vot_is_rejected():
    with pytest.raises(ValueError):
        multi_class_msa(_parallel_links(), PARALLEL_PATHS, {"car": [10.0]},
                        {"car": 0.0})


def test_class_share_summary_shape():
    out = multi_class_msa(_parallel_links(), PARALLEL_PATHS,
                          {"car": [120.0], "lgv": [80.0]},
                          {"car": 1.0, "lgv": 2.0})
    rows = class_share_summary(out)
    assert [row["class"] for row in rows] == ["car", "lgv"]
    for row in rows:
        assert set(row) == {"class", "link_vkm_share", "mean_time_min", "vot"}
        assert row["link_vkm_share"] >= 0.0 and row["mean_time_min"] >= 0.0
    assert sum(row["link_vkm_share"] for row in rows) == pytest.approx(1.0)
    assert [row["vot"] for row in rows] == [1.0, 2.0]
    # mean_time_min is the perceived cost divided by vot, so it is class-specific
    # only through the demand mix, not through vot.
    assert rows[0]["mean_time_min"] == pytest.approx(
        out["classes"]["car"]["mean_path_cost"] / 1.0)


def test_multi_class_is_opt_in_in_the_model(toy_scenario):
    import copy

    from imperialtag.model import run_model

    assert "multi_class" not in run_model(toy_scenario, use_osm=False)["assignment"]
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["curriculum"]["multi_class"] = True
    block = run_model(sc, use_osm=False)["assignment"]["multi_class"]
    assert len(block["classes"]) == 2
    assert block["iterations"] >= 1
    assert "gap" in block and "per_class_gap" in block