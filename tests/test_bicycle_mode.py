"""Bicycle mode (WebTAG A5.1) integration tests.

Four-mode choice set, segregated-cycleway cost effect, health/safety valuation
feeding BCR, NPV, AST and SDI, the Monument options and backward compatibility
of the legacy scenarios.
"""

import copy
import time
from pathlib import Path

import pytest

from imperialtag.config import load_scenario, normalise_scenario
from imperialtag.generalised_cost import (MODES, generalised_cost, incremental_logit,
                                         vot_gbp_per_hour)
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result

# Demand shares are rounded to 6 dp per mode, so a four-mode sum can miss 1 by 2e-6.
SHARE_TOL = 2e-6

TOY_TARGETS = {"rail": 0.22, "bus": 0.28, "car": 0.42, "cycle": 0.08}

CYCLE_LANE = {
    "id": "cycle-lane", "name": "Segregated cycleway", "mode": "cycle",
    "stops": ["s0", "s1", "s2", "s3", "s4"], "headway_min": 0.5,
    "speed_kmh": 15.5, "fare": 0, "in_base": False, "in_scheme": True,
    "asl": True, "cycle_gate": True, "segregated": True,
}

MONUMENT = ["monument_junction", "monument_junction_mitigated"]
LEGACY = ["wlo", "sl11"]
PACK_DIR = Path(__file__).resolve().parents[1] / "scenarios" / "uk_packs"
LEGACY_NAMES = LEGACY + sorted(p.stem for p in PACK_DIR.glob("*.json"))


def _toy_with_cycle(toy_scenario, lane=False):
    """Toy corridor with an 8% cycle target and, optionally, a cycle lane."""
    scenario = copy.deepcopy(toy_scenario)
    scenario["assumptions"]["values"]["mode_targets"] = dict(TOY_TARGETS)
    if lane:
        scenario["services"].append(copy.deepcopy(CYCLE_LANE))
    return normalise_scenario(scenario)


def test_four_mode_incremental_logit_shares_sum_to_one(toy_scenario):
    assert set(MODES) == {"rail", "bus", "car", "cycle"}
    p0 = {"rail": 0.2, "bus": 0.3, "car": 0.4, "cycle": 0.1}
    c0 = {"rail": 5.0, "bus": 4.0, "car": 6.0, "cycle": 3.0}
    c1 = dict(c0, cycle=2.0)  # cycling gets cheaper, everything else unchanged
    p1 = incremental_logit(p0, c0, c1, 0.08)
    assert set(p1) == set(MODES)
    assert sum(p1.values()) == pytest.approx(1.0, abs=1e-12)
    assert p1["cycle"] > p0["cycle"]

    run = run_model(_toy_with_cycle(toy_scenario), use_osm=False)
    demand = run["demand"]
    for purpose, block in demand.purposes.items():
        for key in ("share_base", "share_scheme"):
            shares = block[key]
            assert "cycle" in shares, (purpose, key)
            assert sum(shares.values()) == pytest.approx(1.0, abs=SHARE_TOL), (purpose, key)
    for shares in (demand.mode_share_base, demand.mode_share_scheme):
        assert set(shares) == set(MODES)
        assert sum(shares.values()) == pytest.approx(1.0, abs=SHARE_TOL)


def test_segregated_cycleway_cuts_cycle_cost_and_shifts_from_car_and_bus(toy_scenario):
    plain = _toy_with_cycle(toy_scenario)
    lane = _toy_with_cycle(toy_scenario, lane=True)
    plain_run = run_model(plain, use_osm=False)
    lane_run = run_model(lane, use_osm=False)

    plain_leg = plain_run["scheme_model"].legs["commute"]["cycle"][("z0", "z4")]
    lane_leg = lane_run["scheme_model"].legs["commute"]["cycle"][("z0", "z4")]
    assert plain_leg.ivt_weight == pytest.approx(1.35)
    assert lane_leg.ivt_weight == pytest.approx(0.95)
    values = lane["assumptions"]["values"]
    vot = vot_gbp_per_hour(values, "commute")
    assert generalised_cost(lane_leg, vot, values) < generalised_cost(plain_leg, vot, values)

    plain_share = plain_run["demand"].mode_share_scheme
    lane_share = lane_run["demand"].mode_share_scheme
    assert lane_share["cycle"] > plain_share["cycle"]
    assert (lane_share["car"] + lane_share["bus"]
            < plain_share["car"] + plain_share["bus"])
    # No added tailpipe vkm: the lane only shifts trips away from motor modes.
    assert (lane_run["appraisal"]["car_vkm"]["change_daily"]
            <= plain_run["appraisal"]["car_vkm"]["change_daily"] + 1e-9)


def test_a51_health_and_safety_feed_bcr_npv_ast_and_sdi(toy_scenario):
    scenario = _toy_with_cycle(toy_scenario, lane=True)
    run = run_model(scenario, use_osm=False)
    cycle = run["appraisal"]["cycle"]
    assert cycle["enabled"]
    assert cycle["health_benefit_m"] != 0
    assert cycle["safety_benefit_m"] != 0
    assert cycle["km"]["change_daily"] > 0

    result = assemble_result(run)
    active = [row for row in result["ast"]["rows"]
              if "Active travel (cycling)" in str(row[0])]
    assert active
    assert active[0][2] != "Not monetised"

    impacts = result["sdi"]["impacts"]
    column = impacts.index("Physical activity")
    assert any(row[column] != 0 for row in result["sdi"]["matrix"])

    zero = copy.deepcopy(scenario)
    zero["assumptions"]["values"]["health_gbp_per_cycle_km"] = 0.0
    zero["assumptions"]["values"]["cycle_casualty_gbp_per_km"] = 0.0
    zero_run = run_model(zero, use_osm=False)
    # The rates are valuations only, so they cannot change demand.
    assert zero_run["demand"].mode_share_scheme == run["demand"].mode_share_scheme
    base_npv, zero_npv = run["appraisal"]["npv"], zero_run["appraisal"]["npv"]
    assert abs(zero_npv["bcr"] - base_npv["bcr"]) > 1e-6
    assert base_npv["benefits_m"] > zero_npv["benefits_m"]


@pytest.fixture(scope="module")
def monument_runs():
    out = {}
    for name in MONUMENT:
        scenario = load_scenario(name)
        start = time.perf_counter()
        run = run_model(scenario, use_osm=False)
        result = assemble_result(run)
        out[name] = {"run": run, "result": result,
                     "elapsed": time.perf_counter() - start}
    return out


@pytest.mark.parametrize("name", MONUMENT)
def test_monument_options_run_with_cycle(monument_runs, name):
    entry = monument_runs[name]
    assert entry["elapsed"] < 10.0, f"{name} took {entry['elapsed']:.2f}s"
    cycle = entry["run"]["appraisal"]["cycle"]
    assert cycle["enabled"]
    assert cycle["share_scheme"] > 0.05
    assert cycle["km"]["scheme_daily"] > 0
    assert "cycle" in entry["result"]["tables"]["mode_share"]["scheme"]


@pytest.fixture(scope="module")
def legacy_runs(project_root):
    out = {}
    for name in LEGACY_NAMES:
        pack = project_root / "scenarios" / "uk_packs" / f"{name}.json"
        scenario = load_scenario(pack if pack.exists()
                                 else project_root / "scenarios" / f"{name}.json")
        run = run_model(scenario, use_osm=False)
        out[name] = {"run": run, "result": assemble_result(run)}
    return out


@pytest.mark.parametrize("name", LEGACY_NAMES)
def test_benchmark_and_uk_pack_scenarios_run_cleanly(legacy_runs, name):
    entry = legacy_runs[name]
    assert entry["result"]["kpis"]["bcr"] > 0
    for variant in ("base", "scheme"):
        shares = entry["result"]["tables"]["mode_share"][variant]
        assert "cycle" in shares, (name, variant)
        assert sum(shares.values()) == pytest.approx(1.0, abs=SHARE_TOL), (name, variant)
        # No cycle target or cycle service: the legacy choice set is unchanged.
        assert shares["cycle"] == 0, (name, variant)
    assert entry["run"]["demand"].mode_share_scheme["cycle"] == 0


def test_walking_appraisal_is_opt_in(toy_scenario):
    import copy

    from imperialtag.model import run_model

    # Stations sit ~450 m from their zone centroid, so access walking is real.
    sc = copy.deepcopy(toy_scenario)
    for station in sc["stations"]:
        station["lat"] = float(station["lat"]) + 0.004
    off = run_model(sc, use_osm=False)["appraisal"]
    assert off["walking"]["enabled"] is False
    sc["assumptions"]["curriculum"]["walking_appraisal"] = True
    walk = run_model(sc, use_osm=False)["appraisal"]
    assert walk["walking"]["enabled"] is True
    assert walk["walking"]["km"]["base_daily"] > 0
    assert walk["walking"]["km"]["scheme_daily"] > 0
    # Walking to stops is appraised, so the active-travel benefit moves the BCR.
    assert walk["npv"]["bcr"] != off["npv"]["bcr"]
    # Zero valuation rates leave the appraisal unchanged even when enabled.
    sc["assumptions"]["values"]["health_gbp_per_walk_km"] = 0.0
    sc["assumptions"]["values"]["walk_casualty_gbp_per_km"] = 0.0
    zero = run_model(sc, use_osm=False)["appraisal"]
    assert zero["npv"]["bcr"] == off["npv"]["bcr"]
