import pytest

from imperialtag.bid_rent import (Bidder, Zone, bid, clear_market,
                                  willingness_to_pay)
from imperialtag.flyvbjerg_audit import (FIVE_CASES, GOVERNANCE_ITEMS,
                                        RAIL_FAILURE_MODES, ROAD_FAILURE_MODES,
                                        governance_gaps, governance_matrix,
                                        matrix_rows, profile_forecast)
from imperialtag.tour_abm import (POLLUTANTS, SpaceTimePrism, TourLeg,
                                  av_escort_tour, cold_start_fraction,
                                  compare_tour_vs_trips, couple_agents,
                                  evaluate_policy, leg_emissions,
                                  pickup_detour_km, rideshare_tour,
                                  simulate_tour, start_class,
                                  substitute_virtual_activity)


# ---------------------------------------------------------------------------
# Tour ABM: six-dimensional matrix
# ---------------------------------------------------------------------------
def test_six_dimension_scores_and_breaking_points():
    res = evaluate_policy({"agent": ["*"], "time": ["time_budget"]})
    assert res.scores["agent"] == pytest.approx(10.0)
    assert res.scores["time"] == pytest.approx(4.0)
    assert res.scores["activities"] == pytest.approx(1.0)
    assert 1.0 <= res.aggregate <= 10.0
    assert res.four_stage_gap["agent"] == pytest.approx(8.0)
    assert "agent" in res.breaking_points
    assert "time" not in res.breaking_points


def test_six_dimension_rejects_unknown_indicator():
    with pytest.raises(ValueError):
        evaluate_policy({"agent": ["teleportation"]})
    with pytest.raises(ValueError):
        evaluate_policy({"agent": ["*"]}, weights={"agents": 1.0})


# ---------------------------------------------------------------------------
# Tour ABM: cold starts and tour chaining
# ---------------------------------------------------------------------------
def test_cold_start_exceeds_warm_start_for_identical_distance():
    for pollutant in POLLUTANTS:
        cold = leg_emissions(12.0, 120.0)[pollutant]
        warm = leg_emissions(12.0, 10.0)[pollutant]
        assert cold > warm
    assert start_class(120.0) == "cold"
    assert start_class(10.0) == "warm"
    assert start_class(45.0) == "semi-cold"


def test_cold_start_fraction_interpolates_soak():
    assert cold_start_fraction(30.0) == 0.0
    assert cold_start_fraction(60.0) == 1.0
    assert 0.0 < cold_start_fraction(45.0) < 1.0


def test_tour_chaining_reduces_emissions_versus_independent_trips():
    legs = [TourLeg("work", 540, 1020, 8.0),
            TourLeg("shopping", 1040, 1060, 3.0),
            TourLeg("home", 1080, 1110, 5.0)]
    cmp = compare_tour_vs_trips(legs)
    for pollutant in POLLUTANTS:
        assert cmp["chained"].totals_g[pollutant] < cmp["independent"].totals_g[pollutant]
        assert cmp["saved_g"][pollutant] > 0
    assert cmp["chained"].cold_starts == 1
    assert cmp["independent"].cold_starts == 3


def test_early_work_release_becomes_a_cold_start():
    # Leaving work early leaves an 80-minute dwell before shopping -> cold.
    legs = [TourLeg("work", 540, 960, 8.0),
            TourLeg("shopping", 1040, 1060, 3.0),
            TourLeg("home", 1080, 1110, 5.0)]
    res = simulate_tour(legs)
    assert res.start_counts["cold"] == 2
    assert res.per_leg[1]["soak_min"] == pytest.approx(80.0)
    assert res.per_leg[1]["start"] == "cold"


def test_overlapping_legs_rejected():
    with pytest.raises(ValueError):
        simulate_tour([TourLeg("a", 0, 30, 1.0), TourLeg("b", 20, 50, 1.0)])


# ---------------------------------------------------------------------------
# Tour ABM: space-time prisms, coupling, virtual substitution
# ---------------------------------------------------------------------------
def test_space_time_prism_dwell_budget():
    prism = SpaceTimePrism(origin_x=0.0, activity_x=10.0, window_start=0.0,
                           window_end=120.0, speed=0.5)
    assert prism.travel_time_min == pytest.approx(20.0)
    assert prism.max_dwell_min == pytest.approx(80.0)
    assert prism.feasible(min_dwell=60.0)
    too_short = SpaceTimePrism(0.0, 10.0, 0.0, 30.0, 0.5)
    assert too_short.max_dwell_min == pytest.approx(-10.0)
    assert not too_short.feasible()


def test_coupling_and_virtual_substitution():
    a = SpaceTimePrism(0.0, 5.0, 0.0, 60.0, 1.0)
    b = SpaceTimePrism(0.0, 5.0, 0.0, 60.0, 1.0)
    physical = couple_agents([a, b], meeting_x=5.0, min_duration=40.0)
    assert physical.feasible
    assert physical.available_min == pytest.approx(50.0)

    sub = substitute_virtual_activity([a, b], meeting_x=5.0, duration_min=55.0)
    assert not sub.physical.feasible
    assert sub.virtual_feasible
    assert sub.enabled_by_ict
    assert sub.extra_available_min == pytest.approx(10.0)


# ---------------------------------------------------------------------------
# Tour ABM: ridesharing and AV escort VKM accounting
# ---------------------------------------------------------------------------
def test_rideshare_detour_and_net_vkm():
    assert pickup_detour_km(0.0, 5.0, 10.0) == pytest.approx(0.0)
    assert pickup_detour_km(0.0, 15.0, 10.0) == pytest.approx(10.0)

    acc = rideshare_tour(driver_km=10.0, passenger_km=[8.0, 6.0],
                         pickup_detours_km=[0.0, 2.0])
    assert acc.shared_vkm == pytest.approx(12.0)
    assert acc.detour_vkm == pytest.approx(2.0)
    assert acc.removed_vkm == pytest.approx(14.0)
    assert acc.net_vkm == pytest.approx(-2.0)
    assert acc.vkm_saved == pytest.approx(2.0)
    assert acc.co2_saved_g == pytest.approx(2.0 * 170.0)
    assert acc.net_vkm == pytest.approx(acc.shared_vkm - acc.removed_vkm)

    with pytest.raises(ValueError):
        rideshare_tour(10.0, [5.0], [])


def test_av_escort_vkm_accounting():
    without_return = av_escort_tour(home_km=0.0, dropoffs_km=[4.0, 10.0],
                                    return_to_depot=False)
    assert without_return.shared_vkm == pytest.approx(10.0)
    assert without_return.detour_vkm == pytest.approx(0.0)
    assert without_return.removed_vkm == pytest.approx(14.0)
    assert without_return.vkm_saved == pytest.approx(4.0)

    with_return = av_escort_tour(home_km=0.0, dropoffs_km=[4.0, 10.0],
                                 return_to_depot=True)
    assert with_return.shared_vkm == pytest.approx(20.0)
    assert with_return.detour_vkm == pytest.approx(10.0)
    assert with_return.net_vkm == pytest.approx(6.0)


# ---------------------------------------------------------------------------
# Bid-rent land market
# ---------------------------------------------------------------------------
def test_bid_rent_formula():
    zone = Zone("z1", accessibility=5.0, supply=10.0, cost=2.0)
    bidder = Bidder("h", wtp_base=20.0, wtp_access=3.0, demand=8.0)
    assert willingness_to_pay(bidder, 5.0) == pytest.approx(35.0)
    assert bid(bidder, zone) == pytest.approx(33.0)


def _market_zones(access_a: float = 2.0) -> list[Zone]:
    return [Zone("a", accessibility=access_a, supply=10.0, base_rent=0.0),
            Zone("b", accessibility=4.0, supply=10.0, base_rent=0.0),
            Zone("c", accessibility=6.0, supply=10.0, base_rent=0.0)]


def _market_bidders() -> list[Bidder]:
    return [Bidder("households", wtp_base=10.0, wtp_access=4.0, demand=18.0),
            Bidder("firms", wtp_base=8.0, wtp_access=5.0, demand=15.0)]


def test_bid_rent_clears_and_respects_supply():
    res = clear_market(_market_zones(), _market_bidders())
    assert res.converged
    for zone in _market_zones():
        allocated = sum(res.allocation[b.id][zone.id] for b in _market_bidders())
        assert allocated <= zone.supply + 1e-9
    assert all(rent >= 0.0 for rent in res.rents.values())


def test_bid_rent_price_rises_in_accessibility_gaining_zone():
    base = clear_market(_market_zones(access_a=2.0), _market_bidders())
    boosted = clear_market(_market_zones(access_a=6.0), _market_bidders())
    assert boosted.rents["a"] > base.rents["a"]
    assert boosted.consumer_surplus > base.consumer_surplus


def test_bid_rent_exogenous_discrete_choice_comparison():
    res = clear_market(_market_zones(), _market_bidders())
    exo = res.exogenous
    assert set(exo["rent_gap"]) == {"a", "b", "c"}
    assert exo["allocation_shift_plots"] >= 0.0
    assert "c" in exo["zones_revalued"]  # highest-access zone repriced upward
    assert exo["consumer_surplus_delta"] != 0.0


# ---------------------------------------------------------------------------
# Flyvbjerg inaccuracy profiler
# ---------------------------------------------------------------------------
def test_flyvbjerg_rail_vs_road_risk_ranking():
    rail = profile_forecast("rail")
    road = profile_forecast("road")
    assert rail.ranking[0] == "trip_distribution"
    assert road.ranking[0] == "trip_generation"

    rail_ranks = {m.key: m.rank for m in RAIL_FAILURE_MODES}
    assert rail_ranks["trip_distribution"] == 1
    assert rail_ranks["deliberately_slanted_forecast"] == 2
    assert rail_ranks["trip_generation"] == 4
    assert rail_ranks["opening_delay"] == 6

    road_ranks = {m.key: m.rank for m in ROAD_FAILURE_MODES}
    assert road_ranks == {"trip_generation": 1, "land_use_development": 2,
                          "trip_distribution": 3}
    assert rail.overall_risk == pytest.approx(100.0)
    assert any("gateline" in c for c in rail.recommended_controls)


def test_flyvbjerg_exposure_changes_ranking():
    profile = profile_forecast("rail", exposure={
        "trip_distribution": 0.0, "deliberately_slanted_forecast": 0.0,
        "trip_generation": 0.0, "opening_delay": 1.0,
    })
    assert profile.ranking[0] == "opening_delay"
    assert profile.overall_risk < 100.0
    with pytest.raises(ValueError):
        profile_forecast("rail", exposure={"opening_delay": 1.5})
    with pytest.raises(ValueError):
        profile_forecast("road", exposure={"opening_delay": 1.0})


# ---------------------------------------------------------------------------
# DfT TBC Five Case governance matrix
# ---------------------------------------------------------------------------
def test_five_case_governance_mapping():
    matrix = governance_matrix()
    assert set(matrix) == set(FIVE_CASES)
    for case in FIVE_CASES:
        assert matrix[case]["items"], f"case {case} has no evidence item"

    stage_1 = {k for case in FIVE_CASES for k in matrix[case]["by_stage"]["stage_1"]}
    stage_2 = {k for case in FIVE_CASES for k in matrix[case]["by_stage"]["stage_2"]}
    statutory = {k for case in FIVE_CASES for k in matrix[case]["by_stage"]["statutory"]}
    assert stage_1 == {"east", "oar", "asr"}
    assert stage_2 == {"ast", "tee", "pa", "amcb", "ghg", "noise", "aq", "sdi"}
    assert statutory == {"grip", "pcf", "gateway", "carbon_tool"}

    assert "east" in matrix["strategic"]["by_stage"]["stage_1"]
    assert "oar" in matrix["strategic"]["by_stage"]["stage_1"]
    assert "asr" in matrix["economic"]["by_stage"]["stage_1"]
    assert "ast" in matrix["economic"]["by_stage"]["stage_2"]
    assert "tee" in matrix["economic"]["by_stage"]["stage_2"]
    assert "pa" in matrix["financial"]["by_stage"]["stage_2"]
    assert "amcb" in matrix["economic"]["by_stage"]["stage_2"]
    for worksheet in ("ghg", "noise", "aq", "sdi"):
        assert worksheet in matrix["economic"]["by_stage"]["stage_2"]
    assert "grip" in matrix["managerial"]["by_stage"]["statutory"]
    assert "pcf" in matrix["managerial"]["by_stage"]["statutory"]
    assert "gateway" in matrix["managerial"]["by_stage"]["statutory"]
    assert "carbon_tool" in matrix["economic"]["by_stage"]["statutory"]

    rows = matrix_rows()
    assert len(rows) == sum(len(item.cases) for item in GOVERNANCE_ITEMS)


def test_governance_gap_detection():
    partial = governance_gaps({"east", "ast"})
    assert "oar" in partial["strategic"]["missing"]["stage_1"]
    assert "east" not in partial["strategic"]["missing"]["stage_1"]
    assert partial["economic"]["complete"] is False

    full = governance_gaps({item.key for item in GOVERNANCE_ITEMS})
    assert all(case["complete"] for case in full.values())


def test_bid_rent_rejects_non_finite_inputs():
    with pytest.raises(ValueError):
        Zone("z", accessibility=1.0, supply=float("nan"))
    with pytest.raises(ValueError):
        Zone("z", accessibility=1.0, supply=float("inf"))
    with pytest.raises(ValueError):
        Bidder("b", wtp_base=1.0, wtp_access=1.0, demand=float("inf"))
    with pytest.raises(ValueError):
        Bidder("b", wtp_base=1.0, wtp_access=1.0, demand=float("nan"))

# ---------------------------------------------------------------------------
# Household synthesis and the ABM demand engine
# ---------------------------------------------------------------------------
ZONES = [
    {"id": "A", "population": 40000, "car_ownership": 0.3, "imd_decile": 3,
     "employment": 12000},
    {"id": "B", "population": 20000, "car_ownership": 0.6, "imd_decile": 9,
     "employment": 30000},
]


def test_synthetic_population_matches_zone_controls():
    from imperialtag.tour_abm import synthetic_population, validate_population

    population = synthetic_population(ZONES)
    assert population["households"] and population["people"]
    report = validate_population(population, ZONES)
    assert report["ok"], report["checks"]
    # Deterministic: the same controls give the same agents.
    assert synthetic_population(ZONES) == population
    # Income strata follow the IMD decile.
    incomes = {h["zone"]: h["income"] for h in population["households"]}
    assert incomes == {"A": "low", "B": "high"}
    # Car bands: a high-ownership zone has households with 0, 1 and 2 cars.
    cars_b = {h["cars"] for h in population["households"] if h["zone"] == "B"}
    assert cars_b == {0, 1, 2}


def test_household_allocation_respects_car_supply():
    from imperialtag.tour_abm import allocate_household_tours, synthetic_population

    population = synthetic_population(ZONES)
    tours = allocate_household_tours(population)
    workers = {p["id"] for p in population["people"] if p["role"] == "worker"}
    assert {t["agent"] for t in tours if t["purpose"] == "commute"} == workers
    car_tours: dict[str, int] = {}
    for tour in tours:
        if tour["mode"] == "car":
            car_tours[tour["household"]] = car_tours.get(tour["household"], 0) + 1
    cars = {h["id"]: h["cars"] for h in population["households"]}
    assert all(count <= cars[hid] for hid, count in car_tours.items())


def test_abm_od_matrix_conserves_tours():
    from imperialtag.tour_abm import (abm_od_matrix, allocate_household_tours,
                                      synthetic_population)

    tours = allocate_household_tours(synthetic_population(ZONES))
    od = abm_od_matrix(ZONES, tours)
    assert od["tours"] == sum(1 for t in tours if t["purpose"] == "commute")
    assert sum(od["row_totals"]) == pytest.approx(od["tours"])
    assert sum(od["col_totals"]) == pytest.approx(od["tours"])
    # Employment attracts work tours: zone B gets more destinations than A.
    assert od["col_totals"][1] > od["col_totals"][0]
    school = abm_od_matrix(ZONES, tours, purpose="school")
    assert school["tours"] == sum(1 for t in tours if t["purpose"] == "school")


def test_research_abm_endpoint_accepts_zones():
    from imperialtag.research_web import api_abm

    plain = api_abm({"policy": {"agent": ["*"]}})
    assert set(plain) == {"matrix", "tour", "legs"}
    out = api_abm({"zones": ZONES})
    assert out["population"]["households"] > 0
    assert out["population"]["validation"]["ok"]
    assert out["tours"]["commute"] > 0
    assert sum(out["od"]["row_totals"]) == pytest.approx(out["od"]["tours"])


def test_household_records_alone_drive_the_tours():
    from imperialtag.tour_abm import allocate_household_tours, synthetic_population

    light = synthetic_population(ZONES, include_people=False)
    assert light["people"] == []
    tours = allocate_household_tours(light)
    assert tours and all(tour["purpose"] in ("commute", "school") for tour in tours)
    # At most one escorting worker per household, and only when a child rides.
    by_household: dict[str, list] = {}
    for tour in tours:
        by_household.setdefault(tour["household"], []).append(tour)
    for household_tours in by_household.values():
        escorts = [t for t in household_tours if t["purpose"] == "commute" and t["escort"]]
        child_car = [t for t in household_tours if t["purpose"] == "school" and t["mode"] == "car"]
        assert len(escorts) <= 1
        assert bool(escorts) == bool(child_car)
