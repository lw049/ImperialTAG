import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from imperialtag.config import normalise_scenario  # noqa: E402


@pytest.fixture(scope="session")
def project_root() -> Path:
    return ROOT


def _toy_scenario() -> dict:
    zones = []
    stations = []
    names = ["Alpha", "Bravo", "Charlie", "Delta", "Echo"]
    for i, name in enumerate(names):
        zid = f"z{i}"
        zones.append({
            "id": zid, "name": name, "lon": -0.30 + 0.04 * i, "lat": 51.50 + 0.005 * i,
            "population": 40000 + 15000 * i, "employment": 30000 - 3000 * i,
            "car_ownership": 0.25 + 0.05 * i, "imd_decile": 2 + i, "borough": "Test Borough",
        })
        stations.append({"id": f"s{i}", "name": f"{name} Stop",
                         "lon": -0.30 + 0.04 * i, "lat": 51.50 + 0.005 * i, "zone": zid})
    stops = [f"s{i}" for i in range(5)]
    services = [
        {"id": "rail", "name": "Test Rail", "mode": "rail", "stops": stops,
         "headway_min": 10, "speed_kmh": 32, "fare": 2.60, "in_base": True, "in_scheme": True},
        {"id": "bus", "name": "Test Bus", "mode": "bus", "stops": stops,
         "headway_min": 8, "speed_kmh": 17, "fare": 1.75, "in_base": True, "in_scheme": True},
        {"id": "express", "name": "Test Express", "mode": "bus", "stops": ["s0", "s2", "s4"],
         "headway_min": 12, "speed_kmh": 30, "fare": 1.75, "in_base": False,
         "in_scheme": True, "policy_target": True},
    ]
    return normalise_scenario({
        "schema": "imperialtag.scenario/1",
        "name": "Toy Network", "slug": "toy",
        "description": "A five-zone test corridor used by the unit tests.",
        "zones": zones, "stations": stations, "services": services,
        "assumptions": {
            "values": {
                "mode_targets": {"rail": 0.25, "bus": 0.30, "car": 0.45},
                "trips_per_person_day": 1.5,
            },
            "appraisal": {"capex_m": 120.0, "construction_years": 3,
                          "opex_m_per_year": 4.0, "optimism_bias_pct": 40.0,
                          "demand_growth_pct_per_year": 1.0,
                          "land_use_growth": {"population_pct": 5.0, "employment_pct": 6.0}},
        },
    })


@pytest.fixture
def toy_scenario() -> dict:
    return _toy_scenario()
