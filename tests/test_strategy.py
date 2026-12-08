"""Strategy layer tests: PSL, peak spreading, ICT time, ethical lenses, TAG M4.

The PSL overlap correction, the departure-time conservation, the ICT
in-vehicle-time discount, the three ethical lenses and the methodology
advisor rules are each checked against a hand-computed value.
"""

import copy
import re

import numpy as np
import pytest

from imperialtag.assignment import (PERIODS, DEFAULT_PERIOD_PROFILE,
                                   assign_departure_periods, departure_time_choice)
from imperialtag.cba import ethical_appraisal_lenses, gini, uncertainty_log
from imperialtag.config import PROJECT_ROOT
from imperialtag.generalised_cost import (Leg, generalised_cost, logit_shares,
                                         path_size, path_size_factors, path_size_logit,
                                         service_has_real_time_info,
                                         service_is_ict_equipped)
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result
from imperialtag.strategy import DIMENSIONS, PARADIGMS, recommend_methodology

VALUES = {
    "vot_business_hr": 35.0, "vot_commute_hr": 7.0, "vot_leisure_hr": 7.0,
    "walk_weight": 2.0, "wait_weight": 2.0, "interchange_penalty_min": 8.0,
    "ict_ivt_discount": 0.85, "rti_wait_discount": 0.85, "rti_reliability_share": 0.2,
    "schedule_early_factor": 0.6, "schedule_late_factor": 2.0, "reliability_factor": 1.2,
}


# ---------------------------------------------------------------------------
# Path Size Logit
# ---------------------------------------------------------------------------
def test_path_size_formula():
    # A unique path has PS = 1.
    assert path_size({"a": 10.0}, {"a": 1}) == pytest.approx(1.0)
    # Two identical paths each have PS = 1/2.
    identical = path_size_factors({"x": {"a": 10.0}, "y": {"a": 10.0}})
    assert identical["x"] == pytest.approx(0.5)
    assert identical["y"] == pytest.approx(0.5)
    # Partial overlap: link a is used twice, b and c once.
    partial = path_size_factors({"x": {"a": 5.0, "b": 5.0}, "y": {"a": 5.0, "c": 5.0}})
    assert partial["x"] == pytest.approx(0.75)
    assert partial["y"] == pytest.approx(0.75)


def test_path_size_logit_damps_overlapping_alternatives():
    costs = {"rail": 5.0, "bus": 5.0, "car": 6.0}
    overlapping = {"rail": {"a": 10.0}, "bus": {"a": 10.0}, "car": {"b": 10.0}}
    mnl = logit_shares(costs, 0.5)
    psl = path_size_logit(costs, overlapping, 0.5, beta_ps=1.0)
    assert sum(psl.values()) == pytest.approx(1.0)
    # The car (unique corridor) gains; the two overlapping transit paths lose.
    assert psl["car"] > mnl["car"]
    assert psl["rail"] + psl["bus"] < mnl["rail"] + mnl["bus"]
    assert psl["rail"] == pytest.approx(psl["bus"])
    # With no overlap the correction is a no-op.
    unique = {"rail": {"a": 10.0}, "bus": {"b": 10.0}, "car": {"c": 10.0}}
    psl_unique = path_size_logit(costs, unique, 0.5)
    for mode in costs:
        assert psl_unique[mode] == pytest.approx(mnl[mode])


def test_transport_model_path_sizes(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    ps = run["scheme_model"].mean_path_size("commute")
    assert set(ps) == {"rail", "bus", "car"}
    assert all(0.0 < value <= 1.0 + 1e-9 for value in ps.values())
    assert ps["car"] == pytest.approx(1.0)
    # Rail and bus serve the same stops in the toy network, so they overlap.
    assert ps["bus"] < 1.0
    assert ps["rail"] < 1.0


# ---------------------------------------------------------------------------
# Departure-time choice and peak spreading
# ---------------------------------------------------------------------------
def test_departure_time_shares_conserve_demand():
    result = departure_time_choice(VALUES)
    shares = result["shares"]
    assert set(shares) == set(PERIODS)
    assert sum(shares.values()) == pytest.approx(1.0)
    assert all(share > 0 for share in shares.values())

    od = np.array([[10.0, 4.0], [0.0, 6.0]])
    assigned = assign_departure_periods(od, shares)
    np.testing.assert_allclose(sum(assigned.values()), od)
    for period in PERIODS:
        np.testing.assert_allclose(assigned[period], od * shares[period])


def test_real_time_info_relieves_peak():
    base = departure_time_choice(VALUES, real_time_info=0.0)
    informed = departure_time_choice(VALUES, real_time_info=1.0)
    assert informed["shares"]["peak"] <= base["shares"]["peak"]
    assert informed["peak_spreading_relief_pct"] >= 0.0
    assert informed["info_elasticity_peak_share"] <= 0.0
    assert informed["real_time_info"] == 1.0


def test_peak_pricing_spreads_peak():
    profile = {period: dict(values) for period, values in DEFAULT_PERIOD_PROFILE.items()}
    profile["peak"]["fare_gbp"] += 4.0
    base = departure_time_choice(VALUES)
    priced = departure_time_choice(VALUES, periods=profile,
                                   baseline_periods=DEFAULT_PERIOD_PROFILE)
    assert priced["shares"]["peak"] < base["shares"]["peak"]
    assert priced["peak_spreading_relief_pct"] > 0.0


# ---------------------------------------------------------------------------
# ICT productive travel time
# ---------------------------------------------------------------------------
def test_ict_ivt_discount():
    equipped = Leg(mode="rail", available=True, ivt_min=30.0, fare=2.0, ict_equipped=True)
    plain = Leg(mode="rail", available=True, ivt_min=30.0, fare=2.0)
    v = VALUES["vot_commute_hr"] / 60.0
    expected = v * 30.0 * (1.0 - VALUES["ict_ivt_discount"])
    assert (generalised_cost(plain, 7.0, VALUES)
            - generalised_cost(equipped, 7.0, VALUES)) == pytest.approx(expected)


def test_rti_wait_discount():
    informed = Leg(mode="bus", available=True, wait_min=10.0, fare=1.0, real_time_info=True)
    plain = Leg(mode="bus", available=True, wait_min=10.0, fare=1.0)
    v = VALUES["vot_commute_hr"] / 60.0
    expected = v * VALUES["wait_weight"] * 10.0 * (1.0 - VALUES["rti_wait_discount"])
    assert (generalised_cost(plain, 7.0, VALUES)
            - generalised_cost(informed, 7.0, VALUES)) == pytest.approx(expected)


def test_service_amenity_helpers():
    assert service_is_ict_equipped({"wifi": True})
    assert service_is_ict_equipped({"usb": True})
    assert service_is_ict_equipped({"ict_equipped": True})
    assert not service_is_ict_equipped({})
    assert service_has_real_time_info({"real_time_info": True})
    assert not service_has_real_time_info({})


def test_ict_flags_reach_the_routed_leg(toy_scenario):
    scenario = copy.deepcopy(toy_scenario)
    scenario["services"][0]["wifi"] = True
    scenario["services"][0]["real_time_info"] = True
    run = run_model(scenario, use_osm=False)
    legs = run["scheme_model"].legs["commute"]["rail"]
    assert any(leg.ict_equipped for leg in legs.values())
    assert any(leg.real_time_info for leg in legs.values())


# ---------------------------------------------------------------------------
# Ethical lenses
# ---------------------------------------------------------------------------
def test_gini_known_values():
    assert gini([5, 5, 5]) == pytest.approx(0.0, abs=1e-12)
    assert gini([0, 100]) == pytest.approx(0.5)
    # Population weights equal repeating each zone.
    assert gini([1, 3], [3, 1]) == pytest.approx(gini([1, 1, 1, 3]))


def _zone(zid, population, imd, benefit, access, car=0.3, hansen=50.0):
    return {"id": zid, "name": zid, "population": population, "imd_decile": imd,
            "benefit_m": benefit, "access_min": access, "car_ownership": car,
            "hansen_scheme": hansen}


def test_ethical_lenses_metrics():
    zones = [_zone("a", 100, 1, 1.0, 10.0, car=0.2, hansen=100.0),
             _zone("b", 100, 1, 1.0, 20.0, car=0.3, hansen=40.0),
             _zone("c", 100, 10, 2.0, 5.0, car=0.8, hansen=80.0)]
    lenses = ethical_appraisal_lenses(zones, net_benefit_m=4.0)
    ut, eg, suf = lenses["utilitarian"], lenses["egalitarian"], lenses["sufficientarian"]
    assert ut["total_benefit_m"] == pytest.approx(4.0)
    assert ut["net_surplus_m"] == pytest.approx(4.0)
    # The two most deprived zones (bottom quintile) hold half the benefit.
    assert eg["bottom_quintile_benefit_share"] == pytest.approx(0.5)
    assert eg["bottom_quintile_population_share"] == pytest.approx(2 / 3, abs=1e-4)
    assert 0.0 < eg["gini_per_capita_benefit"] < 1.0
    assert suf["pct_zones_meeting_15min"] == pytest.approx(2 / 3, abs=1e-4)
    assert suf["pct_population_meeting_15min"] == pytest.approx(2 / 3, abs=1e-4)
    assert 0.0 <= suf["motility_score"] <= 1.0
    assert suf["bottom_quintile_motility"] < suf["motility_score"]
    assert ethical_appraisal_lenses([]) == {
        "utilitarian": {}, "egalitarian": {}, "sufficientarian": {}}


# ---------------------------------------------------------------------------
# Methodology and data strategy advisor
# ---------------------------------------------------------------------------
def test_methodology_scores_and_data_plan(toy_scenario):
    rec = recommend_methodology(toy_scenario)
    assert rec["paradigm"] in PARADIGMS
    assert set(rec["scores"]) == {key for key, _, _ in DIMENSIONS}
    assert sum(dim["weight"] for dim in rec["scores"].values()) == pytest.approx(1.0)
    assert all(0.0 <= dim["score"] <= 1.0 for dim in rec["scores"].values())
    assert rec["pros"] and rec["cons"]

    plan = rec["data_collection_plan"]
    assert plan["unit"].startswith("DfT TAG Unit M1.2")
    labels = " ".join(method["method"] for method in plan["methods"])
    for token in ("Revealed preference", "Stated preference", "Mobile network data",
                  "Smartcard", "Wi-Fi"):
        assert token in labels, token
    synthetic = plan["synthetic_data"]
    assert synthetic["accepted"] is False
    assert "reject" in synthetic["statement"].lower()
    assert "LLM" in synthetic["policy"]


def test_methodology_decision_rules(toy_scenario):
    def paradigm_with(**hints):
        scenario = copy.deepcopy(toy_scenario)
        scenario["methodology"] = hints
        return recommend_methodology(scenario)["paradigm"]

    low = dict(spatial_scope=0.0, tour_chaining=0.0, intra_household=0.0,
               time_of_day=0.0, price_income=0.0)
    assert paradigm_with(**low) == "Trip-Based"
    assert paradigm_with(**{**low, "tour_chaining": 0.5}) == "Tour-Based"
    assert paradigm_with(tour_chaining=0.7, intra_household=0.6) == "ABM"
    assert paradigm_with(time_of_day=0.8) == "ABM"


def test_expert_scores_override_structure(toy_scenario):
    scenario = copy.deepcopy(toy_scenario)
    scenario["methodology"] = {"spatial_scope": 0.9}
    rec = recommend_methodology(scenario)
    assert rec["scores"]["spatial_scope"]["score"] == pytest.approx(0.9)
    assert "expert score" in rec["scores"]["spatial_scope"]["rationale"]


# ---------------------------------------------------------------------------
# TAG Unit M4 uncertainty log
# ---------------------------------------------------------------------------
def test_uncertainty_log_classifies_three_groups(toy_scenario):
    log = uncertainty_log(toy_scenario)
    categories = {entry["category"] for entry in log["entries"]}
    assert categories == {"Model Parameter Error", "National Demand Growth",
                          "Local Dependent-Development Risk"}
    ids = [entry["id"] for entry in log["entries"]]
    assert len(ids) == len(set(ids))
    assert all(entry_id.startswith("U-") for entry_id in ids)
    assert log["summary"]["total"] == len(log["entries"])
    assert log["summary"]["by_category"]["National Demand Growth"] == 3
    growth = toy_scenario["assumptions"]["appraisal"]["demand_growth_pct_per_year"]
    ndg_ranges = {entry["range"] for entry in log["entries"]
                  if entry["category"] == "National Demand Growth"}
    assert f"{growth:.1f}% per year" in ndg_ranges
    assert all(entry["status"] in ("Open", "Not material") for entry in log["entries"])


def test_uncertainty_log_anchors_to_appraisal(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    log = uncertainty_log(toy_scenario, run["appraisal"])
    assert log["summary"]["cas_bcr"]
    mpe = [entry for entry in log["entries"] if entry["category"] == "Model Parameter Error"]
    assert any(entry["bcr_anchor"] for entry in mpe)


# ---------------------------------------------------------------------------
# End-to-end wiring: result payload, SPA tab and presentation script
# ---------------------------------------------------------------------------
def test_strategy_package_in_assemble_result(toy_scenario):
    result = assemble_result(run_model(toy_scenario, use_osm=False))
    strategy = result["strategy"]
    for key in ("methodology", "data_collection_plan", "ethical_lenses",
                "uncertainty_log", "econometric_extensions"):
        assert key in strategy, key
    assert strategy["methodology"]["paradigm"] in PARADIGMS
    departure = strategy["econometric_extensions"]["departure_time"]
    assert sum(departure["shares"].values()) == pytest.approx(1.0)
    assert result["meta"]["name"]


def test_spa_exposes_strategy_and_data_tab():
    static = PROJECT_ROOT / "src" / "imperialtag" / "static"
    html = (static / "index.html").read_text(encoding="utf-8")
    js = (static / "app.js").read_text(encoding="utf-8")
    assert 'data-tab="strategy"' in html
    assert 'id="panel-strategy"' in html
    assert "Strategy &amp; Data" in html
    assert "function renderStrategy" in js
    assert "renderStrategy();" in js


def test_presentation_script_is_twelve_minutes():
    path = PROJECT_ROOT / "docs" / "PRESENTATION_SCRIPT_12MIN.md"
    text = path.read_text(encoding="utf-8")
    durations = [int(match) for match in re.findall(r"\|\s*(\d+)\s*s\s*\|", text)]
    assert durations == [120, 120, 120, 150, 105, 105]
    assert sum(durations) == 720
    for speaker in ("S1", "S2", "S3", "S4", "S5", "S6"):
        assert f"{speaker} -" in text, speaker
    for topic in ("Manheim", "TAG Unit M1.2", "TAG Unit M4", "Five-case",
                  "Distributional"):
        assert topic in text, topic
