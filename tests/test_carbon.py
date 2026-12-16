"""TAG A3 carbon appraisal: value path, emissions and Carbon Summary Table."""

import copy

import numpy as np
import pytest

from imperialtag.carbon import (carbon_price, carbon_summary, carbon_value,
                                emissions_tonnes)
from imperialtag.cba import discount_factors
from imperialtag.model import run_model


def test_carbon_value_uses_the_published_table():
    assert carbon_value(2026) == pytest.approx(298.00)
    assert carbon_value(2026, "low") == pytest.approx(149.00)
    assert carbon_value(2026, "high") == pytest.approx(447.00)
    assert carbon_value(2035) == pytest.approx(341.42)


def test_carbon_value_extends_outside_the_published_window():
    assert carbon_value(2040) / carbon_value(2035) == pytest.approx(1.015 ** 5)
    assert carbon_value(2020) < carbon_value(2025)
    assert carbon_value(2030) < carbon_value(2031)
    with pytest.raises(ValueError):
        carbon_value(2030, "bogus")


def test_carbon_price_rebases_to_2026_prices():
    assert carbon_price(2026) == pytest.approx(298.00 * 1.101075)
    assert carbon_price(2026, "low") == pytest.approx(149.00 * 1.101075)


def test_emissions_tonnes():
    assert emissions_tonnes(1_000_000) == pytest.approx(137.0)
    assert emissions_tonnes(-1_000_000) == pytest.approx(-137.0)


def test_carbon_summary_signs_and_periods():
    years = list(range(2026, 2086))
    saved = np.full(60, 1_000_000.0)  # a million car-km saved per year
    out = carbon_summary(saved, years, discount_factors(), npv_m=100.0)
    assert out["enabled"] and out["price_base"] == 2026
    # TAG table convention: negative = net emissions saving.
    assert out["net_tonnes"] == pytest.approx(-137.0 * 60, rel=1e-6)
    assert sum(out["by_period_tonnes"].values()) == pytest.approx(
        out["net_tonnes"], abs=1e-3)
    assert 0 < out["pv_m"]["low"] < out["pv_m"]["central"] < out["pv_m"]["high"]
    assert out["wacc_gbp_per_tonne"] > 0
    assert out["non_carbon_npv_m"] == pytest.approx(
        100.0 - out["pv_m"]["central"], abs=1e-3)


def test_carbon_summary_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        carbon_summary([1.0], [2026, 2027], discount_factors())


def test_appraisal_uses_carbon_and_can_be_disabled(toy_scenario):
    ap = run_model(toy_scenario, use_osm=False)["appraisal"]
    assert ap["carbon"]["enabled"]
    assert ap["carbon"]["pv_m"]["central"] == pytest.approx(
        ap["externality_m"]["ghg"], abs=0.001)

    off = copy.deepcopy(toy_scenario)
    off["assumptions"]["appraisal"]["carbon_enabled"] = False
    ap_off = run_model(off, use_osm=False)["appraisal"]
    assert ap_off["carbon"] == {"enabled": False,
                                "reason": "appraisal.carbon_enabled is false"}


def test_carbon_summary_rejects_an_empty_horizon():
    from imperialtag.carbon import carbon_summary

    with pytest.raises(ValueError):
        carbon_summary([], [], [])