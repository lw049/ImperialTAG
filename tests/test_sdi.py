"""TAG A4.2 SDI workflow: screening, assessment, distribution and mitigation."""

import pytest

from imperialtag.cba import build_sdi
from imperialtag.sdi import (SDI_GROUPS, SDI_IMPACTS, assess_impact, assess_matrix,
                             distributional_analysis, mitigation_actions,
                             scope_sdi, screen_sdi, sdi_a42)


def test_screening_not_required_when_nothing_changes():
    screening = screen_sdi()
    assert screening["required"] is False
    assert screening["triggers"] == []
    assert screening["proportionality"] == "simplified"
    scoping = scope_sdi(screening)
    assert scoping["groups"] == [] and scoping["impacts"] == []
    assert scoping["carried_forward"] is False


def test_screening_triggers_and_proportionality():
    fare = screen_sdi(fare_change_pct=6.0)
    assert fare["required"] and fare["proportionality"] == "full"
    assert any("Fare" in trigger for trigger in fare["triggers"])

    small = screen_sdi(trips_change_pct=1.5)
    assert small["required"] and small["proportionality"] == "simplified"

    flagged = screen_sdi(equity_flags=[{"severity": "major"}])
    assert flagged["required"] and flagged["proportionality"] == "full"
    assert flagged["major_equity_flags"] == 1

    scoping = scope_sdi(fare)
    assert scoping["groups"] == SDI_GROUPS
    assert scoping["impacts"] == SDI_IMPACTS


def test_assess_impact_applies_sensitivity_and_likelihood():
    severe = assess_impact("Accessibility", base_score=2.0, sensitivity=1.5,
                           likelihood=1.0)
    assert severe["adjusted"] == pytest.approx(3.0)
    assert severe["score"] == 3
    assert severe["significance"] == "Large beneficial"
    assert severe["significant"]

    damped = assess_impact("Noise", base_score=1.0, sensitivity=1.0)
    assert damped["likelihood"] == pytest.approx(0.8)
    assert damped["score"] == 1
    assert damped["significant"] is False

    clipped = assess_impact("User benefits", base_score=9.0, sensitivity=2.0)
    assert clipped["score"] == 3


def test_assess_matrix_is_groups_by_impacts():
    base = {impact: 1.0 for impact in SDI_IMPACTS}
    base["Severance"] = -2.0
    assessment = assess_matrix(base)
    assert len(assessment["matrix"]) == len(SDI_GROUPS)
    assert all(len(row) == len(SDI_IMPACTS) for row in assessment["matrix"])
    assert assessment["by_impact"]["Severance"]["base_score"] == -2.0
    assert assessment["by_impact"]["Severance"]["groups"]["Low income"]["score"] < 0


def test_distributional_analysis_flags_disproportionate_groups():
    matrix = [[0] * len(SDI_IMPACTS) for _ in SDI_GROUPS]
    column = SDI_IMPACTS.index("Affordability")
    for row in matrix:
        row[column] = 1
    matrix[0][column] = -3  # Low income carries the whole adverse burden
    analysis = distributional_analysis(matrix, SDI_GROUPS, SDI_IMPACTS)
    row = analysis["by_impact"]["Affordability"]
    assert "Low income" in row["disproportionate_groups"]
    assert row["worst_group"] == "Low income"
    assert "Affordability" in analysis["impacts_with_disproportionate_effect"]
    assert analysis["groups_most_affected"][0] == "Low income"

    actions = mitigation_actions(analysis)
    assert actions and actions[0]["impact"] == "Affordability"
    assert "Fare" in actions[0]["action"]


def test_distributional_analysis_rejects_bad_shape():
    with pytest.raises(ValueError):
        distributional_analysis([[0, 1]], SDI_GROUPS, SDI_IMPACTS)


def test_sdi_a42_full_workflow_keys():
    base = {impact: 0.0 for impact in SDI_IMPACTS}
    base["Affordability"] = -5.0
    base["Accessibility"] = 3.0
    out = sdi_a42(base, fare_change_pct=8.0, access_change_pct=4.0)
    assert out["unit"].startswith("DfT TAG Unit A4.2")
    assert out["screening"]["required"] and out["screening"]["proportionality"] == "full"
    assert out["scoping"]["carried_forward"]
    assert len(out["matrix"]) == len(SDI_GROUPS)
    assert out["distributional"]["by_impact"]
    assert out["summary"]["overall_rating"] in ("adverse", "beneficial", "neutral")
    assert out["summary"]["mitigation_actions"] == len(out["mitigation"])
    assert out["casualty_risk"]["basis"] == "unavailable"


def test_sdi_a42_carries_a_casualty_risk_block():
    base = {impact: 0.0 for impact in SDI_IMPACTS}
    block = {"unit": "TAG A4.2 accidents", "basis": "observed casualty records",
             "groups": {"pedestrian": {"casualties": 2, "ksi": 1}}}
    out = sdi_a42(base, casualty_risk=block)
    assert out["casualty_risk"] is block
    assert out["summary"]["casualty_risk_basis"] == "observed casualty records"
    # The block is additive: the matrix is unchanged by it.
    assert out["matrix"] == sdi_a42(base)["matrix"]


def test_build_sdi_keeps_legacy_contract_and_adds_a42():
    result = build_sdi(1.8, 4.0, 1.0, -5.0, 3.0, [])
    assert len(result["groups"]) == 7
    assert len(result["impacts"]) == 7
    assert len(result["matrix"]) == 7
    assert result["scale"]["-3"] == "Large adverse"
    assert result["scale"]["3"] == "Large beneficial"
    assert result["a42"]["screening"]["required"]
    assert result["a42"]["matrix"] == result["matrix"]
