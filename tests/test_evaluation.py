import pytest

from imperialtag import evaluation

INDICATOR_KEYS = {"id", "indicator", "unit", "baseline", "target", "source", "frequency"}
METHODS = {"before_after", "difference_in_differences", "control_area"}
DESIGNS = {"before_after", "quasi_experimental", "randomised"}


def _result() -> dict:
    """A compact appraisal result shaped like reporting.assemble_result."""
    return {
        "meta": {"name": "Test scheme", "slug": "test"},
        "kpis": {
            "bcr": 1.8, "npv_m": 120.0, "benefits_m": 300.0, "costs_m": 180.0,
            "trips_scheme_daily": 45000.0, "car_vkm_change_daily": -32000.0,
            "cycle_share_scheme": 0.06, "accessibility_change_pct": 4.2,
            "vfm_rating": "Medium", "monte_carlo_p_bcr_gt_1": 0.72,
        },
        "carbon": {"net_tonnes": -1234.5, "pv_m": {"central": 12.3}},
        "sdi": {
            "groups": ["Low income", "Car-free households"],
            "impacts": ["User benefits", "Affordability"],
            "matrix": [[1, 0], [-2, 1]],
            "equity_flags": [{"severity": "major"}, {"severity": "moderate"}],
        },
        "public_accounts": {"total": {"capex": -180.0, "total": -90.0}},
        "amcb": {"benefits_m": 300.0, "costs_m": 180.0, "npv_m": 120.0, "bcr": 1.67},
        "tee": {"total": {"total": 150.0}},
        "cases": {"strategic": {"objectives": ["Improve access",
                                              "Support housing growth"]}},
        "map": {"zones": [{"id": "z1", "benefit_m": 1.0},
                          {"id": "z2", "benefit_m": -0.5}]},
    }


# ---------------------------------------------------------------------------
# Logic model
# ---------------------------------------------------------------------------
def test_logic_model_chain_and_defaults():
    model = evaluation.logic_model(["Improve accessibility", "Support housing growth"])
    assert set(model) == {"objectives", "inputs", "outputs", "outcomes", "impacts"}
    assert model["outcomes"] == ["Improve accessibility", "Support housing growth"]
    assert model["inputs"] and model["outputs"]
    assert len(model["impacts"]) == 2


def test_logic_model_custom_chain_and_empty():
    model = evaluation.logic_model(["Deliver value for money"], inputs=["Funding"],
                                   outputs=["Services"])
    assert model["inputs"] == ["Funding"]
    assert model["outputs"] == ["Services"]
    assert evaluation.logic_model([])["outcomes"] == []


# ---------------------------------------------------------------------------
# Monitoring indicators
# ---------------------------------------------------------------------------
def test_monitoring_indicators_structure_and_range():
    rows = evaluation.monitoring_indicators(_result())
    assert 8 <= len(rows) <= 15
    assert len({row["id"] for row in rows}) == len(rows)
    for row in rows:
        assert set(row) == INDICATOR_KEYS
        assert row["id"] and row["indicator"] and row["unit"]
        assert row["target"] and row["source"] and row["frequency"]


def test_monitoring_indicators_derived_from_result():
    by_id = {row["id"]: row for row in evaluation.monitoring_indicators(_result())}
    assert by_id["EV-01"]["baseline"] == pytest.approx(1.8)
    assert by_id["EV-04"]["baseline"] == pytest.approx(-32000.0)
    assert by_id["EV-05"]["baseline"] == pytest.approx(4.2)
    assert by_id["EV-07"]["baseline"] == "Medium"
    assert by_id["EV-09"]["baseline"] == pytest.approx(-1234.5)
    assert by_id["EV-11"]["baseline"] == 1
    assert by_id["EV-12"]["baseline"] == 2


def test_monitoring_indicators_handle_missing_result():
    for empty in ({}, {"kpis": {}}, None):
        rows = evaluation.monitoring_indicators(empty)
        assert len(rows) >= 8
        assert all(set(row) == INDICATOR_KEYS for row in rows)
    first = {row["id"]: row for row in evaluation.monitoring_indicators({})}["EV-01"]
    assert first["baseline"] is None


# ---------------------------------------------------------------------------
# Evaluation questions
# ---------------------------------------------------------------------------
def test_evaluation_questions_reference_known_indicators():
    indicator_ids = {row["id"] for row in evaluation.monitoring_indicators({})}
    questions = evaluation.evaluation_questions(
        ["Improve accessibility", "Support housing growth", "Shift trips from car"])
    assert questions
    assert len({question["id"] for question in questions}) == len(questions)
    for question in questions:
        assert set(question) == {"id", "question", "indicators", "method"}
        assert question["indicators"]
        assert set(question["indicators"]) <= indicator_ids
        assert question["method"] in METHODS


# ---------------------------------------------------------------------------
# Evaluation design
# ---------------------------------------------------------------------------
def test_evaluation_design_structure_and_default():
    design = evaluation.evaluation_design(_result())
    assert design["requested"] == "quasi_experimental"
    assert set(design["designs"]) == DESIGNS
    for spec in design["designs"].values():
        assert spec["strengths"] and spec["weaknesses"] and spec["data_needs"]
    assert design["recommended"] in DESIGNS
    assert design["rationale"]


def test_evaluation_design_responds_to_scale():
    small = evaluation.evaluation_design({"kpis": {"npv_m": 5.0}})
    large = evaluation.evaluation_design({"kpis": {"npv_m": 500.0}})
    assert small["scale"]["band"] == "Small"
    assert large["scale"]["band"] == "Large"
    assert small["recommended"] != large["recommended"]


def test_evaluation_design_rejects_unknown_design():
    with pytest.raises(ValueError):
        evaluation.evaluation_design(_result(), design="observational")


# ---------------------------------------------------------------------------
# Full plan
# ---------------------------------------------------------------------------
def test_evaluation_plan_structure():
    result = _result()
    plan = evaluation.evaluation_plan(result)
    assert set(plan) == {"objectives", "logic_model", "indicators", "questions", "design",
                         "milestones", "success_criteria", "data_collection", "reporting"}
    assert [milestone["year_offset"] for milestone in plan["milestones"]] == [0, 1, 3, 5]
    assert plan["indicators"] == evaluation.monitoring_indicators(result)
    assert plan["logic_model"]["outcomes"] == result["cases"]["strategic"]["objectives"]
    indicator_ids = {row["id"] for row in plan["indicators"]}
    for criterion in plan["success_criteria"]:
        assert set(criterion["indicators"]) <= indicator_ids


def test_evaluation_plan_deterministic_and_empty():
    assert evaluation.evaluation_plan(_result()) == evaluation.evaluation_plan(_result())
    plan = evaluation.evaluation_plan({})
    assert plan["objectives"] == list(evaluation.DEFAULT_OBJECTIVES)
    assert plan["design"]["recommended"] == "before_after"
    assert plan["indicators"] and plan["questions"]


def test_evaluation_plan_objectives_override():
    plan = evaluation.evaluation_plan(_result(), objectives=["Only objective"])
    assert plan["logic_model"]["outcomes"] == ["Only objective"]
    assert plan["objectives"] == ["Only objective"]


def test_outputs_are_deterministic():
    assert (evaluation.monitoring_indicators(_result())
            == evaluation.monitoring_indicators(_result()))
    assert (evaluation.evaluation_questions(["A", "B"])
            == evaluation.evaluation_questions(["A", "B"]))
    assert evaluation.evaluation_design(_result()) == evaluation.evaluation_design(_result())


def test_evaluation_plan_is_in_the_report(toy_scenario):
    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result

    result = assemble_result(run_model(toy_scenario, use_osm=False))
    assert result["evaluation"]["indicators"]
    assert "Monitoring and evaluation (TAG E1)" in result["report_markdown"]


def test_design_uses_kpi_costs_when_capex_is_absent():
    out = evaluation.evaluation_design({"kpis": {"npv_m": 20.0, "costs_m": 400.0}})
    assert out["scale"]["band"] == "Large"
    assert out["recommended"] == "randomised"