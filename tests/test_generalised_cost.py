import math

import pytest

from imperialtag.generalised_cost import (Leg, composite_cost, generalised_cost,
                                         incremental_logit, logit_shares, vot_gbp_per_hour)
from imperialtag.model import run_model

VALUES = {
    "vot_business_hr": 35.0,
    "vot_commute_hr": 7.0,
    "vot_leisure_hr": 7.0,
    "walk_weight": 2.0,
    "wait_weight": 2.0,
    "interchange_penalty_min": 8.0,
}


def test_web_tag_values_of_time():
    assert vot_gbp_per_hour(VALUES, "business") == 35.0
    assert vot_gbp_per_hour(VALUES, "commute") == 7.0
    assert vot_gbp_per_hour(VALUES, "leisure") == 7.0


def test_generalised_cost_manual():
    leg = Leg(mode="bus", available=True, ivt_min=20.0, walk_min=10.0,
              wait_min=6.0, interchanges=1, fare=1.75)
    # 1.75 + 7/60 * (20 + 2*10 + 2*6 + 8*1) = 8.75
    expected = 1.75 + 7.0 / 60.0 * (20 + 2 * 10 + 2 * 6 + 8 * 1)
    assert generalised_cost(leg, 7.0, VALUES) == pytest.approx(expected)
    assert expected == pytest.approx(8.75)


def test_generalised_cost_unavailable_is_infinite():
    leg = Leg(mode="rail", available=False)
    assert generalised_cost(leg, 35.0, VALUES) == math.inf


def test_leg_interchange_penalty_override_reaches_the_cost():
    leg = Leg(mode="bus", available=True, interchanges=1, interchange_penalty_min=4.0)
    plain = Leg(mode="bus", available=True, interchanges=1)
    difference = generalised_cost(plain, 7.0, VALUES) - generalised_cost(leg, 7.0, VALUES)
    assert difference == pytest.approx(7.0 / 60.0 * (8.0 - 4.0))


def test_transfer_uses_the_service_interchange_penalty():
    from imperialtag.generalised_cost import _build_mode_adjacency

    stations = {"s1": {"id": "s1", "lon": 0.0, "lat": 0.0},
                "s2": {"id": "s2", "lon": 0.01, "lat": 0.0}}
    services = [
        {"id": "a", "mode": "bus", "stops": ["s1"], "headway_min": 10,
         "speed_kmh": 20, "fare": 2.0},
        {"id": "b", "mode": "bus", "stops": ["s1", "s2"], "headway_min": 10,
         "speed_kmh": 20, "fare": 0.0, "interchange_penalty_min": 4.0},
    ]
    adj, _, _ = _build_mode_adjacency(services, stations, "bus", VALUES, 7.0)
    transfer = next(cost for target, cost, kind, _ in adj[("s1", "a")]
                    if kind == "transfer" and target == ("s1", "b"))
    assert transfer == pytest.approx(7.0 / 60.0 * (4.0 + 2.0 * 5.0))


def test_car_link_penalty_adds_ivt_to_the_named_od_pair():
    from imperialtag.generalised_cost import _route_car

    zones = [{"id": "a", "lon": 0.0, "lat": 0.0},
             {"id": "b", "lon": 0.01, "lat": 0.0}]
    values = {"car_speed_kmh": 30.0, "car_cost_per_km": 0.35, "car_fixed_cost": 4.0}
    plain = _route_car(zones, values)[("a", "b")]
    tolled = _route_car(zones, values, {("a", "b"): 5.0})[("a", "b")]
    assert tolled.ivt_min == pytest.approx(plain.ivt_min + 5.0)
    assert tolled.fare == pytest.approx(plain.fare)


def test_car_network_block_is_validated(toy_scenario):
    import copy

    from imperialtag.config import scenario_car_penalties, validate_scenario

    scenario = copy.deepcopy(toy_scenario)
    a, b = scenario["zones"][0]["id"], scenario["zones"][1]["id"]
    scenario["car_network"] = [{"origin": a, "destination": b, "penalty_min": 5,
                                "in_base": False, "in_scheme": True}]
    assert validate_scenario(scenario) == []
    assert scenario_car_penalties(scenario, "scheme") == {(a, b): 5.0}
    assert scenario_car_penalties(scenario, "base") == {}

    scenario["car_network"] = [{"origin": "nope", "destination": b, "penalty_min": -1,
                                "in_base": "no"}]
    errors = validate_scenario(scenario)
    assert sum("car_network" in error for error in errors) >= 3
    assert any("origin" in error for error in errors)
    assert any("penalty_min" in error for error in errors)
    assert any("in_base" in error for error in errors)


def test_station_access_block_is_validated(toy_scenario):
    import copy

    from imperialtag.config import validate_scenario

    assert validate_scenario(copy.deepcopy(toy_scenario)) == []
    scenario = copy.deepcopy(toy_scenario)
    scenario["station_access"] = [{"station": "missing-station", "base_min": -1}]
    errors = validate_scenario(scenario)
    assert any("station_access" in error for error in errors)


def test_station_access_penalty_is_variant_specific(toy_scenario):
    import copy

    from imperialtag.reporting import assemble_result

    baseline = assemble_result(run_model(copy.deepcopy(toy_scenario), use_osm=False))
    scenario = copy.deepcopy(toy_scenario)
    scenario["station_access"] = [
        {"station": scenario["stations"][0]["id"], "base_min": 10.0, "scheme_min": 0.0}]
    result = assemble_result(run_model(scenario, use_osm=False))

    # The penalty lands in the base only, so the same scheme looks more valuable.
    assert result["tables"]["mode_share"]["base"] != baseline["tables"]["mode_share"]["base"]
    assert result["tables"]["mode_share"]["scheme"]["rail"] \
        > baseline["tables"]["mode_share"]["scheme"]["rail"]
    assert result["kpis"]["npv_m"] > baseline["kpis"]["npv_m"]


def test_transfer_uses_the_station_access_penalty():
    from imperialtag.generalised_cost import _build_mode_adjacency

    stations = {"s1": {"id": "s1", "lon": 0.0, "lat": 0.0, "access_penalty_min": 3.0},
                "s2": {"id": "s2", "lon": 0.01, "lat": 0.0}}
    services = [
        {"id": "a", "mode": "bus", "stops": ["s1"], "headway_min": 10,
         "speed_kmh": 20, "fare": 2.0},
        {"id": "b", "mode": "bus", "stops": ["s1", "s2"], "headway_min": 10,
         "speed_kmh": 20, "fare": 0.0},
    ]
    adj, _, _ = _build_mode_adjacency(services, stations, "bus", VALUES, 7.0)
    transfer = next(cost for target, cost, kind, _ in adj[("s1", "a")]
                    if kind == "transfer" and target == ("s1", "b"))
    assert transfer == pytest.approx(7.0 / 60.0 * (8.0 + 2.0 * 5.0 + 3.0))


def test_logit_shares_sum_to_one():
    shares = logit_shares({"rail": 4.0, "bus": 3.0, "car": 8.0}, 0.08, {"bus": 0.2})
    assert sum(shares.values()) == pytest.approx(1.0)
    assert shares["bus"] > shares["rail"]  # cheaper cost plus a positive ASC


def test_incremental_logit_proportional_form():
    p0 = {"rail": 0.2, "bus": 0.3, "car": 0.5}
    c0 = {"rail": 5.0, "bus": 4.0, "car": 6.0}
    c1 = {"rail": 4.0, "bus": 4.0, "car": 6.0}
    p1 = incremental_logit(p0, c0, c1, 0.08)
    raw = {k: p0[k] * math.exp(-0.08 * (c1[k] - c0[k])) for k in p0}
    norm = sum(raw.values())
    assert p1["rail"] == pytest.approx(raw["rail"] / norm)
    assert sum(p1.values()) == pytest.approx(1.0)
    assert p1["rail"] > p0["rail"]  # rail got cheaper


def test_composite_cost_logsum_default_beta():
    costs = {"rail": 3.0, "bus": 5.0, "car": 4.0}
    lam = 0.2
    direct = -math.log(sum(math.exp(-lam * c) for c in costs.values())) / lam
    assert composite_cost(costs, lam) == pytest.approx(direct)


def test_scheme_never_worsens_generalised_cost(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    base_model, scheme_model = run["base_model"], run["scheme_model"]
    for purpose in ("commute", "business", "leisure"):
        base_costs = base_model.cost_matrix(purpose)
        scheme_costs = scheme_model.cost_matrix(purpose)
        for mode in ("rail", "bus"):
            for key, c0 in base_costs.get(mode, {}).items():
                c1 = scheme_costs.get(mode, {}).get(key)
                if c1 is None or not (math.isfinite(c0) and math.isfinite(c1)):
                    continue
                assert c1 <= c0 + 1e-9, (purpose, mode, key, c0, c1)


def test_service_segments_are_cached(toy_scenario):
    model = run_model(toy_scenario, use_osm=False)["base_model"]
    first = model._service_segments()
    assert first and first is model._service_segments()