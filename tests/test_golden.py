"""Golden appraisal fixtures (roadmap ENG-08).

The benchmark BCRs may not drift silently: any change to the maths must show up
here as a failing test with a justified new value, not as a quiet new number.
"""

import pytest

from imperialtag.config import load_scenario
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result

# GBP m PV in 2026 prices, captured from v2.6.0 with the deterministic network.
GOLDEN = {
    "wlo": {"bcr": 13.4329, "npv_m": 26767.8194,
            "benefits_m": 28920.8, "costs_m": 2152.9806},
    "sl11": {"bcr": 2.3281, "npv_m": 327.7804,
             "benefits_m": 574.582, "costs_m": 246.8016},
}


@pytest.mark.parametrize("slug", sorted(GOLDEN))
def test_golden_appraisal_values(slug, project_root):
    scenario = load_scenario(project_root / "scenarios" / f"{slug}.json")
    amcb = assemble_result(run_model(scenario, use_osm=False))["amcb"]
    for key, expected in GOLDEN[slug].items():
        assert amcb[key] == pytest.approx(expected, abs=1e-4), key


def test_benchmark_run_is_deterministic(project_root):
    scenario = load_scenario(project_root / "scenarios" / "sl11.json")
    first = assemble_result(run_model(scenario, use_osm=False))["amcb"]
    second = assemble_result(run_model(scenario, use_osm=False))["amcb"]
    assert first == second
