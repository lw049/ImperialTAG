import pytest

from imperialtag.portfolio import (compare_options, efficient_frontier,
                                   option_record, portfolio_summary,
                                   staged_decision)


def _opt(oid, npv=0.0, capex=0.0, carbon=0.0, bcr=1.0, access=0.0, p=0.5):
    return {"id": oid, "name": oid.title(), "npv_m": npv, "capex_m": capex,
            "carbon_tonnes": carbon, "bcr": bcr,
            "accessibility_change_pct": access, "p_bcr_gt_1": p}


def test_option_record_from_nested_appraisal_result():
    result = {
        "meta": {"name": "Do Something", "slug": "do-something"},
        "kpis": {"bcr": 1.8, "npv_m": 42.5, "accessibility_change_pct": 2.5,
                 "monte_carlo_p_bcr_gt_1": 0.75},
        "appraisal": {"npv": {"bcr": 1.8, "net_m": 42.5},
                      "carbon": {"net_tonnes": -120.0},
                      "costs": {"capex_total_m": 150.0}},
    }
    rec = option_record(result)
    assert rec == {"id": "do-something", "name": "Do Something", "bcr": 1.8,
                   "npv_m": 42.5, "capex_m": 150.0, "carbon_tonnes": -120.0,
                   "accessibility_change_pct": 2.5, "p_bcr_gt_1": 0.75}


def test_option_record_flat_keys_and_missing_data():
    flat = option_record({"id": 7, "name": "Flat", "bcr": 2.0, "npv_m": 10.0})
    assert flat["id"] == "7"
    assert flat["bcr"] == 2.0
    assert flat["capex_m"] == 0.0
    empty = option_record({})
    assert empty["id"] == "option"
    assert empty["bcr"] == 0.0
    hinted = option_record({"kpis": None, "appraisal": "bad"}, name="Named")
    assert hinted["id"] == "named"
    assert hinted["name"] == "Named"
    overridden = option_record({"meta": {"name": "Original"}}, name="Override")
    assert overridden["name"] == "Override"


def test_efficient_frontier_keeps_non_dominated_sorted_by_cost():
    options = [_opt("a", npv=5, capex=10), _opt("b", npv=10, capex=20),
               _opt("c", npv=4, capex=20), _opt("d", npv=20, capex=30),
               _opt("e", npv=3, capex=40)]
    front = efficient_frontier(options)
    assert [o["id"] for o in front] == ["a", "b", "d"]
    costs = [o["capex_m"] for o in front]
    assert costs == sorted(costs)


def test_efficient_frontier_custom_axes_none_and_duplicates():
    options = [{"id": "x", "cost": 2, "benefit": 5},
               {"id": "y", "cost": 3, "benefit": None}]
    front = efficient_frontier(options, cost_key="cost", benefit_key="benefit")
    assert [o["id"] for o in front] == ["x"]
    duplicates = [_opt("dup", npv=1, capex=1), _opt("dup", npv=9, capex=9)]
    assert len(efficient_frontier(duplicates)) == 1
    assert efficient_frontier([]) == []
    assert [o["id"] for o in efficient_frontier([{"id": "solo"}])] == ["solo"]


def test_compare_options_ranking_respects_weights():
    x = _opt("x", npv=10, bcr=3.0)
    y = _opt("y", npv=100, bcr=1.0)
    by_bcr = compare_options([x, y], weights={"bcr": 1.0, "npv_m": 0.0})
    assert by_bcr["best"] == "x"
    by_npv = compare_options([x, y], weights={"bcr": 0.0, "npv_m": 1.0})
    assert by_npv["best"] == "y"
    assert by_npv["ranking"][0] == "y"
    assert sum(by_npv["weights"].values()) == pytest.approx(1.0)


def test_compare_options_prefers_lower_carbon_all_else_equal():
    dirty = _opt("dirty", carbon=300.0)
    clean = _opt("clean", carbon=100.0)
    out = compare_options([dirty, clean])
    assert out["ranking"] == ["clean", "dirty"]
    assert out["best"] == "clean"
    assert out["normalised_scores"]["clean"]["carbon_tonnes"] == 1.0
    assert out["normalised_scores"]["dirty"]["carbon_tonnes"] == 0.0


def test_compare_options_treats_cost_as_lower_is_better():
    cheap = _opt("cheap", capex=10)
    pricey = _opt("pricey", capex=90)
    assert compare_options([cheap, pricey], criteria=["capex_m"])["best"] == "cheap"
    assert compare_options([cheap, pricey], criteria={"capex_m": None})["best"] == "cheap"


def test_compare_options_empty_and_deterministic():
    assert compare_options([]) == {"scores": {}, "weights": {}, "ranking": [],
                                   "best": None, "frontier": []}
    options = [_opt("a", npv=5, capex=10, carbon=50), _opt("b", npv=8, capex=20, carbon=30)]
    assert compare_options(options) == compare_options(options)
    assert compare_options(options) == compare_options(list(reversed(options)))
    assert [o["id"] for o in compare_options(options)["frontier"]] == ["a", "b"]


def test_staged_decision_waits_when_cheap_with_large_upside():
    out = staged_decision([_opt("pilot", npv=100.0, capex=10.0)],
                          scenarios={"down": -0.5, "mid": 1.0, "up": 3.0},
                          wait_cost_pct=2.0)
    row = out["options"][0]
    assert row["decision"] == "wait"
    assert row["option_value_m"] > 0
    assert out["recommended"] == "pilot"
    assert out["summary"] == {"wait": 1, "commit": 0}


def test_staged_decision_commits_when_waiting_is_expensive():
    out = staged_decision([_opt("big", npv=100.0, capex=10_000.0)],
                          scenarios={"down": -0.5, "mid": 1.0, "up": 3.0},
                          wait_cost_pct=2.0)
    row = out["options"][0]
    assert row["decision"] == "commit"
    assert row["option_value_m"] < 0


def test_staged_decision_defaults_and_empty_input():
    empty = staged_decision([])
    assert empty["recommended"] is None
    assert empty["options"] == []
    assert empty["summary"] == {"wait": 0, "commit": 0}
    assert empty["scenarios"]
    assert staged_decision([_opt("a", npv=10, capex=5)]) == \
        staged_decision([_opt("a", npv=10, capex=5)])


def test_portfolio_summary_totals_and_bcr():
    options = [_opt("a", npv=30, capex=100, carbon=10),
               _opt("b", npv=-10, capex=50, carbon=-4),
               _opt("c", npv=20, capex=50, carbon=6)]
    out = portfolio_summary(options)
    assert out["count"] == 3
    assert out["totals"] == {"capex_m": 200.0, "npv_m": 40.0, "carbon_tonnes": 12.0}
    assert out["bcr"] == pytest.approx((40.0 + 200.0) / 200.0)
    assert out["frontier_count"] == len(efficient_frontier(options)) == 2
    assert out["frontier"] == ["c", "a"]
    assert out["package"] is None


def test_portfolio_summary_budget_package_prefers_best_ratio():
    options = [_opt("cheap", npv=10, capex=10), _opt("rich", npv=100, capex=100),
               _opt("star", npv=50, capex=10), _opt("loss", npv=-5, capex=5)]
    package = portfolio_summary(options, budget_m=25)["package"]
    assert package["options"] == ["star", "cheap"]
    assert package["capex_m"] == 20.0
    assert package["npv_m"] == 60.0
    assert package["remaining_m"] == 5.0
    assert portfolio_summary(options, budget_m=0)["package"]["options"] == []


def test_empty_inputs_do_not_crash():
    summary = portfolio_summary([])
    assert summary["count"] == 0
    assert summary["bcr"] == 0.0
    assert summary["totals"] == {"capex_m": 0.0, "npv_m": 0.0, "carbon_tonnes": 0.0}
    assert summary["frontier"] == []
    assert compare_options([])["best"] is None
    assert staged_decision([])["ranking"] == []


def test_none_negative_and_junk_values_are_tolerated():
    options = [{"id": "a", "npv_m": None, "capex_m": None, "carbon_tonnes": None},
               {"id": "b", "npv_m": -20.0, "capex_m": -5.0, "carbon_tonnes": -40.0},
               {"id": "b", "npv_m": 999.0}, None, "not an option"]
    assert len(efficient_frontier(options)) == 2
    summary = portfolio_summary(options)
    assert summary["count"] == 2
    assert summary["totals"]["npv_m"] == -20.0
    assert compare_options(options)["ranking"]
    assert staged_decision(options)["options"]
    assert option_record(None)["id"] == "option"
