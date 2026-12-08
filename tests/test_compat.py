"""Backwards compatibility with the former ``londontag`` package name."""

from imperialtag.config import SCHEMA as IMPERIAL_SCHEMA
from imperialtag.config import normalise_scenario


def test_londontag_shim_imports_imperialtag():
    import imperialtag
    import londontag
    from londontag.config import SCHEMA

    assert londontag.__version__ == imperialtag.__version__
    assert SCHEMA == IMPERIAL_SCHEMA == "imperialtag.scenario/1"


def test_normalise_accepts_legacy_londontag_schema(toy_scenario):
    legacy = {**toy_scenario, "schema": "londontag.scenario/1"}
    scenario = normalise_scenario(legacy)
    assert scenario["schema"] == "imperialtag.scenario/1"
