"""Group-level SDI inputs: profiles, sensitivities and weighted distribution."""

import pytest

from imperialtag.sdi import (SDI_GROUPS, SDI_IMPACTS, SENSITIVITY_BOUNDS,
                             distributional_analysis,
                             distributional_analysis_weighted,
                             group_profiles, group_sensitivities, sdi_a42,
                             sdi_group_report)

ZONES = [
    {"population": 4000, "imd_decile": 2, "car_ownership": 0.25},
    {"population": 6000, "imd_decile": 8, "car_ownership": 0.75},
]


def test_profiles_cover_groups_and_shares_sum_to_one():
    profiles = group_profiles(ZONES)
    assert list(profiles) == SDI_GROUPS
    assert sum(row["share"] for row in profiles.values()) == pytest.approx(1.0)
    for row in profiles.values():
        assert set(row) == {"population", "share", "mean_imd_decile",
                            "car_ownership", "deprivation_weight"}
        assert row["population"] > 0
        assert 0.0 <= row["deprivation_weight"] <= 1.0
        assert 1.0 <= row["mean_imd_decile"] <= 10.0
        assert 0.0 <= row["car_ownership"] <= 1.0


def test_profiles_respond_to_zone_composition():
    deprived = group_profiles([{"population": 1000, "imd_decile": 1,
                                "car_ownership": 0.1}])
    affluent = group_profiles([{"population": 1000, "imd_decile": 10,
                                "car_ownership": 0.9}])
    assert (deprived["Low income"]["deprivation_weight"]
            > affluent["Low income"]["deprivation_weight"])
    assert (deprived["Low income"]["share"]
            > affluent["Low income"]["share"])
    assert (deprived["Car-free households"]["share"]
            > affluent["Car-free households"]["share"])
    assert (deprived["Car-free households"]["car_ownership"]
            < affluent["Car-free households"]["car_ownership"])
    assert deprived["Women"]["mean_imd_decile"] == 1.0
    assert affluent["Women"]["mean_imd_decile"] == 10.0


def test_profiles_tolerate_missing_zone_fields():
    profiles = group_profiles([{"population": 1000}])
    assert sum(row["share"] for row in profiles.values()) == pytest.approx(1.0)
    assert profiles["Low income"]["mean_imd_decile"] == 5.0
    assert profiles["Low income"]["car_ownership"] == 0.0


def test_empty_zones_are_handled():
    profiles = group_profiles([])
    assert list(profiles) == SDI_GROUPS
    for row in profiles.values():
        assert row == {"population": 0.0, "share": 0.0,
                       "mean_imd_decile": None, "car_ownership": None,
                       "deprivation_weight": 0.0}
    sensitivities = group_sensitivities(profiles)
    low, high = SENSITIVITY_BOUNDS
    assert all(low <= value <= high
               for impacts in sensitivities.values() for value in impacts.values())
    report = sdi_group_report([], {impact: 0.0 for impact in SDI_IMPACTS})
    assert report["profiles"] == profiles
    assert report["distributional"]["any_adverse"] is False
    assert report["mitigation"] == []


def test_sensitivities_are_bounded_deterministic_and_ordered():
    profiles = group_profiles(ZONES)
    first = group_sensitivities(profiles)
    assert first == group_sensitivities(profiles)
    assert list(first) == SDI_GROUPS
    low, high = SENSITIVITY_BOUNDS
    for impacts in first.values():
        assert list(impacts) == SDI_IMPACTS
        assert all(low <= value <= high for value in impacts.values())
    assert (first["Low income"]["Affordability"]
            >= first["Women"]["Affordability"])
    assert (first["Car-free households"]["Severance"]
            > first["Women"]["Severance"])


def test_weighted_analysis_flags_low_income_for_affordability():
    profiles = group_profiles(ZONES)
    sensitivities = group_sensitivities(profiles)
    matrix = [[0] * len(SDI_IMPACTS) for _ in SDI_GROUPS]
    column = SDI_IMPACTS.index("Affordability")
    matrix[SDI_GROUPS.index("Low income")][column] = -3
    analysis = distributional_analysis_weighted(
        matrix, profiles=profiles, sensitivities=sensitivities)
    row = analysis["by_impact"]["Affordability"]
    assert "Low income" in row["disproportionate_groups"]
    assert row["worst_group"] == "Low income"
    assert "Affordability" in analysis["impacts_with_disproportionate_effect"]
    assert analysis["groups_most_affected"][0] == "Low income"
    assert analysis["profiles"] == profiles
    assert analysis["sensitivities"] == sensitivities
    assert analysis["method"]
    plain = distributional_analysis(matrix, SDI_GROUPS, SDI_IMPACTS)
    assert set(analysis) == set(plain) | {"profiles", "sensitivities", "method"}


def test_weighted_analysis_defaults_to_uniform_shares():
    matrix = [[0] * len(SDI_IMPACTS) for _ in SDI_GROUPS]
    analysis = distributional_analysis_weighted(matrix)
    assert analysis["profiles"] == {}
    assert analysis["by_impact"]["Affordability"]["mean_score"] == 0.0
    assert analysis["any_adverse"] is False


def test_weighted_analysis_rejects_bad_shape():
    with pytest.raises(ValueError):
        distributional_analysis_weighted([[0, 1]])


def test_sdi_a42_output_keys_unchanged():
    base = {impact: 0.0 for impact in SDI_IMPACTS}
    out = sdi_a42(base)
    assert set(out) == {"unit", "groups", "impacts", "scale", "matrix",
                        "screening", "scoping", "assessment", "distributional",
                        "mitigation", "summary", "casualty_risk"}


def test_group_report_combines_the_blocks():
    profiles = group_profiles(ZONES)
    sensitivities = group_sensitivities(profiles)
    for group in SDI_GROUPS:
        sensitivities[group]["Affordability"] = (
            2.0 if group == "Low income" else 0.5)
    base = {impact: 0.0 for impact in SDI_IMPACTS}
    base["Affordability"] = -1.5
    report = sdi_group_report(ZONES, base, profiles=profiles,
                              sensitivities=sensitivities)
    assert report["profiles"] == profiles
    assert report["sensitivities"] == sensitivities
    assert report["distributional"]["profiles"] == profiles
    assert (report["distributional"]["by_impact"]["Affordability"]
            ["disproportionate_groups"] == ["Low income"])
    assert report["mitigation"][0]["impact"] == "Affordability"
    assert report["summary"]["mitigation_actions"] == len(report["mitigation"])
    assert len(report["matrix"]) == len(SDI_GROUPS)


def test_group_report_is_in_the_appraisal(toy_scenario):
    from imperialtag.model import run_model

    sdi = run_model(toy_scenario, use_osm=False)["appraisal"]["sdi"]
    report = sdi["group_report"]
    assert report["profiles"]
    assert sum(row["share"] for row in report["profiles"].values()) == pytest.approx(1.0)
    assert report["summary"]["mitigation_actions"] >= 0
