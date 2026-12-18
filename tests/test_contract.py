"""Roadmap RES-01: the CIVE70120 contract API is present.

``docs/CIVE70120_CONTRACT.md`` is the shared API contract for curriculum work.
This pins every documented symbol to its module and the documented result keys
to a real run, so a rename or removal breaks a test instead of a student.
"""

import importlib

import pytest

from imperialtag.config import load_scenario
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result

CONTRACT = {
    "distribution": ["CAR_OWNERSHIP_BANDS", "INCOME_STRATA", "household_strata",
                     "category_analysis", "deterrence",
                     "doubly_constrained_gravity_deterrence", "estimate_od_matrix"],
    "generalised_cost": ["composite_cost_gamma"],
    "assignment": ["Link", "bpr_time", "bpr_marginal_time", "path_link_incidence",
                   "network_load", "frank_wolfe", "price_of_anarchy", "build_od_network"],
    "spatial": ["log_sum_accessibility", "cumulative_opportunity"],
    "lutm": ["ManheimState", "manheim_short_term", "spillovers", "land_use_update",
             "run_lutm"],
    "data_pipeline": ["UK_BBOX", "suggest_location", "conditional_mean_imputation",
                      "information_criteria"],
    "cba": ["log_sum_cv", "rule_of_half_comparison", "declining_elasticity",
            "smarter_weights", "ahp_weights", "mcda", "emdss_appraisal",
            "future_mobility_matrix", "stakeholder_alignment"],
}


@pytest.mark.parametrize("module,name",
                         [(module, name) for module, names in CONTRACT.items()
                          for name in names])
def test_contract_symbol_exists(module, name):
    assert hasattr(importlib.import_module(f"imperialtag.{module}"), name), \
        f"{module}.{name} is documented in the contract but missing"


def test_contract_result_keys(project_root):
    scenario = load_scenario(project_root / "scenarios" / "wlo.json")
    run = run_model(scenario, use_osm=False)
    assert {"curriculum", "assignment"} <= set(run)
    assert {"cv", "emdss", "future_mobility", "stakeholders"} <= set(run["appraisal"])
    result = assemble_result(run)
    assert {"cv", "emdss", "future_mobility", "stakeholders", "assignment",
            "curriculum"} <= set(result)
