"""Tests for the UK policy packs, the EAST sifter and the switching-value engine."""

import copy
import json
import time
from pathlib import Path

import pytest

from imperialtag import sifting
from imperialtag.config import apply_overrides, load_scenario, normalise_scenario
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result
from imperialtag.sifting import (BCR_HIGH_VFM, BCR_LOW_VFM, EAST_DIMENSIONS,
                                 compute_switching_values, east_sift)

PACK_DIR = Path(__file__).resolve().parents[1] / "scenarios" / "uk_packs"
PACK_FILES = sorted(PACK_DIR.glob("*.json"))
EXPECTED_PACKS = {"manchester_bee_fare_cap", "birmingham_caz_hypothecation",
                  "leeds_mass_transit", "bristol_brt_express",
                  "edinburgh_rail_reopening", "cardiff_metro_tod"}
RAG_LEVELS = {"Red", "Amber", "Green"}


@pytest.fixture(scope="module")
def packs() -> dict:
    return {p.stem: load_scenario(p) for p in PACK_FILES}


@pytest.fixture(scope="module")
def pack_results(packs) -> dict:
    out = {}
    for slug, sc in packs.items():
        start = time.perf_counter()
        run = run_model(sc, use_osm=False)
        result = assemble_result(run)
        out[slug] = {"elapsed": time.perf_counter() - start, "run": run, "result": result}
    return out


# ---------------------------------------------------------------------------
# Six UK policy benchmark packs
# ---------------------------------------------------------------------------
def test_uk_policy_packs_present():
    assert EXPECTED_PACKS <= {p.stem for p in PACK_FILES}
    assert len(PACK_FILES) >= 12


def test_uk_packs_validate_and_declare_calibration(packs):
    for slug, sc in packs.items():
        assert sc["schema"] == "imperialtag.scenario/1", slug
        assert sc["pack"]["region"] and sc["pack"]["calibration"], slug
        assert len(sc["zones"]) >= 8 and len(sc["stations"]) >= 8 and len(sc["services"]) >= 4


def test_legacy_schema_is_canonicalised():
    raw = json.loads((PACK_DIR / "cardiff_metro_tod.json").read_text(encoding="utf-8"))
    raw["schema"] = "old.scenario/1"
    assert normalise_scenario(raw)["schema"] == "imperialtag.scenario/1"


def test_uk_packs_run_cleanly_under_5s(pack_results):
    for slug, entry in pack_results.items():
        assert entry["elapsed"] < 5.0, f"{slug} took {entry['elapsed']:.2f}s"
        result = entry["result"]
        assert result["kpis"]["bcr"] > 0, slug
        assert result["ast"]["rows"], slug
        assert len(result["sdi"]["groups"]) == 7, slug
        assert len(result["sdi"]["matrix"]) == 7, slug
        assert result["monte_carlo"]["draws"] == 1000, slug
        assert result["map"]["zones"] and result["map"]["stations"], slug
        assert result["report_markdown"], slug


def test_manchester_bee_fare_cap_pack(packs, pack_results):
    sc = packs["manchester_bee_fare_cap"]
    values = sc["assumptions"]["values"]
    assert values["max_fare_cap"] == 2.0
    assert values["interchange_penalty_min"] < 8.0
    scheme_buses = [s for s in sc["services"] if s.get("in_scheme") and s["mode"] == "bus"]
    assert scheme_buses and all(s["fare"] == 2.0 for s in scheme_buses)
    assert min(s["headway_min"] for s in scheme_buses) <= 8
    assert pack_results["manchester_bee_fare_cap"]["result"]["kpis"]["bcr"] > 0


def test_birmingham_caz_hypothecation_pack(packs):
    sc = packs["birmingham_caz_hypothecation"]
    charged = [z for z in sc["zones"] if z.get("car_surcharge_gbp", 0) > 0]
    assert len(charged) >= 3
    bus_base = [s["headway_min"] for s in sc["services"] if s["mode"] == "bus" and s.get("in_base")]
    bus_scheme = [s["headway_min"] for s in sc["services"] if s["mode"] == "bus" and s.get("in_scheme")]
    assert min(bus_scheme) < min(bus_base)  # CAZ revenue funds faster buses
    assert all(s.get("policy_target") for s in sc["services"]
               if s["mode"] == "bus" and s.get("in_scheme") and not s.get("in_base"))


def test_leeds_mass_transit_pack(packs, pack_results):
    sc = packs["leeds_mass_transit"]
    assert sc["assumptions"]["appraisal"]["optimism_bias_pct"] == 44.0
    assert any(z.get("o_growth_pct", 0) > 0 and z.get("d_growth_pct", 0) > 0 for z in sc["zones"])
    stations = pack_results["leeds_mass_transit"]["result"]["map"]["stations"]
    new_stations = [s for s in stations if s["scheme"] and not s["base"]]
    assert len(new_stations) == 5


def test_bristol_brt_express_exercises_severance_audit(packs, pack_results):
    sc = packs["bristol_brt_express"]
    bypassed = [s for s in sc["stations"] if s.get("bypassed")]
    assert len(bypassed) == 3
    vulnerable = {z["id"] for z in sc["zones"]
                  if z["imd_decile"] <= 3 or z["car_ownership"] < 0.30}
    assert all(s["zone"] in vulnerable for s in bypassed)
    assert len(pack_results["bristol_brt_express"]["result"]["sdi"]["equity_flags"]) >= 3


def test_edinburgh_rail_reopening_pack(packs):
    sc = packs["edinburgh_rail_reopening"]
    values = sc["assumptions"]["values"]
    assert values["vot_business_hr"] > 35.0 and values["vot_commute_hr"] > 7.0
    assert values["purpose_shares"]["business"] > 0.12
    scheme_ids = {s["id"] for s in sc["services"] if s.get("in_scheme")}
    assert {"park-ride-south", "park-ride-west"} <= scheme_ids
    assert any(s["mode"] == "rail" and not s.get("in_base") for s in sc["services"])


def test_cardiff_metro_tod_pack(packs):
    sc = packs["cardiff_metro_tod"]
    rail_base = {s["id"]: s["headway_min"] for s in sc["services"] if s["mode"] == "rail" and s.get("in_base")}
    rail_scheme = {s["id"]: s["headway_min"] for s in sc["services"] if s["mode"] == "rail" and s.get("in_scheme")}
    assert min(rail_scheme.values()) < min(rail_base.values())
    assert sc["assumptions"]["appraisal"]["land_use_growth"]["population_pct"] > 0
    assert sc["assumptions"]["appraisal"]["land_use_growth"]["employment_pct"] > 0
    assert sum(1 for z in sc["zones"] if z.get("o_growth_pct", 0) > 0) >= 4


# ---------------------------------------------------------------------------
# EAST sifting
# ---------------------------------------------------------------------------
def test_east_sift_structure(packs):
    raw_packs = [json.loads(p.read_text(encoding="utf-8")) for p in PACK_FILES]
    sift = east_sift(raw_packs)
    assert sift["dimensions"] == list(EAST_DIMENSIONS)
    assert len(sift["options"]) == len(raw_packs)
    for option in sift["options"]:
        assert set(option["scores"]) == set(EAST_DIMENSIONS)
        for dim in EAST_DIMENSIONS:
            score = option["scores"][dim]
            assert score["rag"] in RAG_LEVELS
            assert 0 <= score["score"] <= 100
            assert len(score["rationale"]) > 20
        assert option["recommendation"]
    for dim in EAST_DIMENSIONS:
        assert sum(sift["rag_counts"][dim].values()) == len(raw_packs)
    assert set(sift["ranking"]) == {sc["slug"] for sc in packs.values()}
    assert "| Option |" in sift["markdown"]


def test_east_sift_red_economic_case_is_discarded(packs):
    failing = copy.deepcopy(packs["manchester_bee_fare_cap"])
    failing["assumptions"]["appraisal"]["capex_m"] = 100000.0
    sift = east_sift([failing])
    option = sift["options"][0]
    assert option["rag"]["Economic"] == "Red"
    assert option["recommendation"].startswith("Discard")


def test_east_sift_rejects_empty_input():
    with pytest.raises(ValueError):
        east_sift([])


# ---------------------------------------------------------------------------
# Switching values
# ---------------------------------------------------------------------------
def _apply_lever(scenario: dict, lever: str, pct: float) -> dict:
    """Independently apply a switching-value lever (mirrors the documented lever)."""
    if lever == "capex_overrun_pct":
        capex = scenario["assumptions"]["appraisal"]["capex_m"]
        return apply_overrides(scenario, {"capex_m": capex * (1.0 + pct / 100.0)})
    if lever == "demand_shortfall_pct":
        adjusted = copy.deepcopy(scenario)
        values = adjusted["assumptions"]["values"]
        values["trips_per_person_day"] = float(values["trips_per_person_day"]) * (1.0 - pct / 100.0)
        return adjusted
    if lever == "vot_growth_pct":
        return apply_overrides(scenario, {"vot_factor": 1.0 + pct / 100.0})
    if lever == "land_use_growth_pct":
        adjusted = copy.deepcopy(scenario)
        growth = adjusted["assumptions"]["appraisal"]["land_use_growth"]
        for key in ("population_pct", "employment_pct"):
            growth[key] = float(growth[key]) * (1.0 + pct / 100.0)
        for zone in adjusted["zones"]:
            for key in ("o_growth_pct", "d_growth_pct"):
                if key in zone:
                    zone[key] = float(zone[key]) * (1.0 + pct / 100.0)
        return adjusted
    raise AssertionError(lever)


@pytest.fixture(scope="module")
def cardiff_switching(packs) -> dict:
    return compute_switching_values(packs["cardiff_metro_tod"])


def test_switching_values_structure(packs, cardiff_switching):
    sc = packs["cardiff_metro_tod"]
    sv = cardiff_switching
    direct = run_model(sc, use_osm=False)["appraisal"]["npv"]["bcr"]
    assert sv["base_bcr"] == pytest.approx(direct, rel=1e-9)
    assert sv["targets"] == {"bcr_1_low_vfm": BCR_LOW_VFM, "bcr_2_high_vfm": BCR_HIGH_VFM}
    assert set(sv["switching_values"]) == {"capex_overrun_pct", "demand_shortfall_pct",
                                           "vot_growth_pct", "land_use_growth_pct"}
    for lever, entry in sv["switching_values"].items():
        assert entry["mechanism"] and entry["search_range_pct"][0] < 0 < entry["search_range_pct"][1]
        for key, target in (("bcr_1", BCR_LOW_VFM), ("bcr_2", BCR_HIGH_VFM)):
            assert entry[key]["target"] == target
            if entry[key]["found"]:
                assert entry[key]["bcr_at_value"] == pytest.approx(target, abs=1e-4)
    found = {(lever, key) for lever, entry in sv["switching_values"].items()
             for key in ("bcr_1", "bcr_2") if entry[key]["found"]}
    # The solver must work, but a lever is not required to cross both VfM
    # thresholds: under the 2026 discount schedule Cardiff's land-use lever
    # stays above the high target even at its most adverse in-range value.
    assert ("capex_overrun_pct", "bcr_1") in found
    assert ("capex_overrun_pct", "bcr_2") in found
    assert sv["method"]["root_finding"] in {"scipy.optimize.brentq", "bisection"}
    assert "M4" in sv["guidance"]


def test_switching_values_are_exact_break_even(packs, cardiff_switching):
    sc = packs["cardiff_metro_tod"]
    sv = cardiff_switching
    checked = 0
    for lever, entry in sv["switching_values"].items():
        for key, target in (("bcr_1", BCR_LOW_VFM), ("bcr_2", BCR_HIGH_VFM)):
            item = entry[key]
            if not item["found"]:
                assert item["value_pct"] is None
                continue
            adjusted = _apply_lever(sc, lever, item["value_pct"])
            bcr = run_model(adjusted, use_osm=False)["appraisal"]["npv"]["bcr"]
            assert bcr == pytest.approx(target, abs=0.01), (lever, key, bcr)
            checked += 1
    assert checked >= 6


def test_switching_values_ordering_for_adverse_levers(cardiff_switching):
    sv = cardiff_switching
    for lever in ("capex_overrun_pct", "demand_shortfall_pct"):
        entry = sv["switching_values"][lever]
        # BCR falls as the adverse lever grows, so the BCR=1 threshold is larger.
        assert entry["bcr_1"]["value_pct"] > entry["bcr_2"]["value_pct"]


def test_solver_bisection_fallback(monkeypatch):
    monkeypatch.setattr(sifting, "_brentq", None)
    root = sifting._solve(lambda x: 2.0 - x / 10.0, 1.0, -100.0, 100.0, 1e-6)
    assert root == pytest.approx(10.0, abs=1e-4)
    assert sifting._solve(lambda x: 5.0, 1.0, -100.0, 100.0, 1e-6) is None


def test_east_economic_score_orders_every_vfm_band():
    from imperialtag.sifting import VFM_ECONOMIC_SCORE

    order = ["Very Poor", "Poor", "Low", "Medium", "High", "Very High"]
    scores = [VFM_ECONOMIC_SCORE[band] for band in order]
    assert scores == sorted(scores)
    assert len(set(scores)) == len(scores)