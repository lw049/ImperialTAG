"""Latent cycling demand wired into the advanced appraisal output."""

import copy

import pytest

from imperialtag.config import normalise_scenario
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result


def _with_cycle(toy_scenario) -> dict:
    sc = copy.deepcopy(toy_scenario)
    sc["assumptions"]["values"]["mode_targets"]["cycle"] = 0.15
    return normalise_scenario(sc)


def test_latent_cycling_block_shape(toy_scenario):
    block = run_model(_with_cycle(toy_scenario), use_osm=False)[
        "appraisal"]["advanced"]["latent_cycling"]
    assert block["unit"] == "latent cycle trips per modelled day"
    for label in ("base", "scheme"):
        assert block[label]["latent_trips"] >= 0
        assert set(block[label]["by_distance_band"]) == {
            "0-2 km", "2-5 km", "5-10 km", "10-15 km"}
        assert 0.0 <= block[label]["share_of_trips"] <= 1.0
    assert block["delta_latent_trips"] == pytest.approx(
        block["scheme"]["latent_trips"] - block["base"]["latent_trips"], abs=1e-3)


def test_latent_cycling_is_positive_when_cycle_is_enabled(toy_scenario):
    block = run_model(_with_cycle(toy_scenario), use_osm=False)[
        "appraisal"]["advanced"]["latent_cycling"]
    assert block["scheme"]["latent_trips"] > 0
    assert block["scheme"]["share_of_trips"] > 0
    assert block["scheme"]["met_minutes"] > 0
    assert block["scheme"]["mean_distance_km"] > 0
    assert block["scheme"]["quality"] > 0


def test_latent_cycling_is_zero_without_a_cycle_alternative(toy_scenario):
    # The default toy scenario has cycle target 0 and no cycle services.
    block = run_model(toy_scenario, use_osm=False)[
        "appraisal"]["advanced"]["latent_cycling"]
    assert block["base"]["latent_trips"] == 0
    assert block["scheme"]["latent_trips"] == 0


def test_latent_cycling_reaches_the_assembled_result(toy_scenario):
    result = assemble_result(run_model(_with_cycle(toy_scenario), use_osm=False))
    assert "latent_cycling" in result["advanced"]
    assert result["advanced"]["latent_cycling"]["scheme"]["latent_trips"] > 0
