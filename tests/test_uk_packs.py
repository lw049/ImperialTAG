"""Every committed UK policy pack must load and validate."""

from pathlib import Path

import pytest

from imperialtag.config import load_scenario, validate_scenario

PACKS = sorted((Path(__file__).resolve().parents[1] / "scenarios" / "uk_packs").glob("*.json"))


@pytest.mark.parametrize("path", PACKS, ids=lambda p: p.stem)
def test_uk_pack_validates(path):
    scenario = load_scenario(path)
    assert validate_scenario(scenario) == []
    assert scenario["zones"] and scenario["stations"] and scenario["services"]


def test_uk_pack_library_has_twelve_packs():
    assert len(PACKS) >= 12


def test_uk_pack_slugs_are_unique():
    slugs = [load_scenario(path)["slug"] for path in PACKS]
    assert len(slugs) == len(set(slugs))
