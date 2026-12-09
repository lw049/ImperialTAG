"""Every scenario document normalises to the current ImperialTAG schema."""

from imperialtag.config import SCHEMA, normalise_scenario


def test_normalise_sets_the_current_schema(toy_scenario):
    old = {**toy_scenario, "schema": "old.scenario/1"}
    assert normalise_scenario(old)["schema"] == SCHEMA == "imperialtag.scenario/1"
