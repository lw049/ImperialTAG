"""TAG A4.3 place-based analysis: profiles, benefits, Gini, regeneration, AST rows."""

import pytest

from imperialtag.place_based import (place_accessibility_by_group,
                                    place_based_analysis, place_impacts,
                                    place_profiles)


def _zones() -> list[dict]:
    return [
        {"id": "a1", "name": "Alpha One", "lon": 0.0, "lat": 0.0, "population": 10000,
         "employment": 4000, "car_ownership": 0.2, "imd_decile": 2, "borough": "Alpha"},
        {"id": "a2", "name": "Alpha Two", "lon": 0.0, "lat": 0.0, "population": 20000,
         "employment": 6000, "car_ownership": 0.4, "imd_decile": 4, "borough": "Alpha"},
        {"id": "b1", "name": "Beta One", "lon": 0.0, "lat": 0.0, "population": 30000,
         "employment": 20000, "car_ownership": 0.6, "imd_decile": 8, "borough": "Beta"},
    ]


def test_profiles_group_by_borough_and_preserve_population():
    profiles = place_profiles(_zones())
    assert profiles["n_places"] == 2 and profiles["grouping"] == "borough"
    by_name = {p["name"]: p for p in profiles["places"]}
    assert by_name["Alpha"]["zones"] == ["a1", "a2"]
    assert by_name["Alpha"]["population"] == pytest.approx(30000)
    assert by_name["Alpha"]["employment"] == pytest.approx(10000)
    assert sum(p["population"] for p in profiles["places"]) == pytest.approx(60000)
    assert by_name["Alpha"]["mean_imd_decile"] == pytest.approx(10 / 3, abs=1e-3)
    assert by_name["Alpha"]["car_ownership"] == pytest.approx(
        (0.2 * 10000 + 0.4 * 20000) / 30000, abs=1e-4)
    assert by_name["Alpha"]["deprived_share"] == pytest.approx(1 / 3, abs=1e-4)
    assert by_name["Beta"]["deprived_share"] == 0.0


def test_profiles_custom_grouping_fallback_and_empty():
    assert place_profiles([]) == {"places": [], "n_places": 0, "grouping": "borough"}
    by_decile = place_profiles(_zones(), grouping="imd_decile")
    assert [p["name"] for p in by_decile["places"]] == ["2", "4", "8"]
    lonely = place_profiles([{"id": "x", "name": "Lonely", "population": 100}])
    assert [p["name"] for p in lonely["places"]] == ["Lonely"]
    assert lonely["places"][0]["mean_imd_decile"] == pytest.approx(5.0)


def test_analysis_sums_benefits_and_equal_per_capita_gives_zero_gini():
    analysis = place_based_analysis(_zones(), {"a1": 10.0, "a2": 20.0, "b1": 30.0})
    by_name = {p["name"]: p for p in analysis["places"]}
    assert by_name["Alpha"]["benefit_m"] == pytest.approx(30.0)
    assert by_name["Alpha"]["benefit_per_capita_gbp"] == pytest.approx(1000.0)
    summary = analysis["summary"]
    assert summary["total_benefit_m"] == pytest.approx(60.0)
    assert summary["gini_per_capita_benefit"] == pytest.approx(0.0, abs=1e-9)
    assert summary["population_weighted_mean_benefit_per_capita_gbp"] == pytest.approx(1000.0)


def test_gini_is_positive_when_per_capita_benefits_differ():
    analysis = place_based_analysis(_zones(), {"a1": 1.0, "a2": 1.0, "b1": 30.0})
    assert analysis["summary"]["gini_per_capita_benefit"] > 0.0
    assert analysis["summary"]["most_benefiting_place"] == "Beta"
    assert analysis["summary"]["least_benefiting_place"] == "Alpha"


def test_missing_benefits_default_to_zero():
    analysis = place_based_analysis(_zones(), {"b1": 30.0})
    by_name = {p["name"]: p for p in analysis["places"]}
    assert by_name["Alpha"]["benefit_m"] == 0.0
    assert by_name["Alpha"]["benefit_per_capita_gbp"] == 0.0
    assert analysis["summary"]["most_benefiting_place"] == "Beta"


def test_zero_population_does_not_crash():
    zones = [{"id": "z", "name": "Empty", "population": 0, "employment": 100,
              "imd_decile": 1, "car_ownership": 0.0, "borough": "Nowhere"}]
    place = place_based_analysis(zones, {"z": 5.0})["places"][0]
    assert place["population"] == 0
    assert place["benefit_per_capita_gbp"] == 0.0
    assert 0.0 <= place["regeneration_score"] <= 100.0


def test_regeneration_score_rises_with_deprivation():
    zones = [
        {"id": "d", "name": "Deprived", "population": 10000, "employment": 5000,
         "imd_decile": 1, "borough": "Deprived"},
        {"id": "f", "name": "Affluent", "population": 10000, "employment": 5000,
         "imd_decile": 9, "borough": "Affluent"},
    ]
    by_name = {p["name"]: p for p in place_based_analysis(zones, {})["places"]}
    assert by_name["Deprived"]["regeneration_score"] > by_name["Affluent"]["regeneration_score"]


def test_place_impacts_rows_are_well_formed():
    analysis = place_based_analysis(_zones(), {"a1": -5.0, "b1": 30.0})
    rows = place_impacts(analysis)
    assert len(rows) == 3 * analysis["summary"]["n_places"]
    for row in rows:
        assert set(row) == {"impact", "place", "measure", "value", "direction"}
        assert row["direction"] in {"beneficial", "adverse", "neutral"}
        assert isinstance(row["value"], float)
        assert row["place"] in {"Alpha", "Beta"}
    assert {row["impact"] for row in rows} == {"Economic", "Social", "Environmental"}
    economic = {row["place"]: row["direction"] for row in rows if row["impact"] == "Economic"}
    assert economic == {"Alpha": "adverse", "Beta": "beneficial"}


def test_place_impacts_use_accessibility_for_environment_when_given():
    analysis = place_based_analysis(_zones(), {},
                                    accessibility={"a1": 2.0, "a2": 2.0, "b1": -1.0})
    env = {row["place"]: row for row in place_impacts(analysis)
           if row["impact"] == "Environmental"}
    assert env["Alpha"]["measure"] == "Accessibility change"
    assert env["Alpha"]["value"] == pytest.approx(2.0)
    assert env["Beta"]["direction"] == "adverse"


def test_outputs_are_deterministic():
    benefits = {"a1": 10.0, "a2": 20.0, "b1": 30.0}
    first = place_based_analysis(_zones(), benefits)
    assert first == place_based_analysis(_zones(), benefits)
    reversed_run = place_based_analysis(list(reversed(_zones())), benefits)
    assert [p["name"] for p in reversed_run["places"]] == [p["name"] for p in first["places"]]
    for a, b in zip(first["places"], reversed_run["places"]):
        assert a["population"] == pytest.approx(b["population"])
        assert a["benefit_m"] == pytest.approx(b["benefit_m"])


def test_accessibility_by_group_custom_and_default():
    access = {"a1": 2.0, "a2": 4.0, "b1": -1.0}
    custom = place_accessibility_by_group(_zones(), access,
                                          {"All": ["a1", "a2", "b1"]})
    assert custom["groups"]["All"]["population"] == pytest.approx(60000)
    assert custom["groups"]["All"]["accessibility_delta"] == pytest.approx(70 / 60, abs=1e-4)
    assert custom["overall_accessibility_delta"] == pytest.approx(70 / 60, abs=1e-4)
    assert custom["most_improved_group"] is None  # one group: no spread

    default = place_accessibility_by_group(_zones(), access)
    assert default["groups"]["Low income"]["zones"] == ["a1"]
    assert default["groups"]["Low income"]["accessibility_delta"] == pytest.approx(2.0)
    assert default["groups"]["Car-free households"]["zones"] == ["a1"]

    spread = place_accessibility_by_group(_zones(), access,
                                          {"Deprived": ["a1"], "Affluent": ["b1"]})
    assert spread["most_improved_group"] == "Deprived"
    assert spread["least_improved_group"] == "Affluent"


def test_accessibility_by_group_missing_values_and_empty_zones():
    empty = place_accessibility_by_group([], {})
    assert empty["overall_accessibility_delta"] == 0.0
    assert empty["groups"]["Low income"]["zones"] == []
    assert empty["groups"]["Low income"]["accessibility_delta"] == 0.0
    assert empty["most_improved_group"] is None
    no_access = place_accessibility_by_group(_zones(), {})
    assert no_access["overall_accessibility_delta"] == 0.0
    assert no_access["groups"]["Low income"]["accessibility_delta"] == 0.0


def test_place_based_is_in_the_advanced_appraisal(toy_scenario):
    from imperialtag.model import run_model

    block = run_model(toy_scenario, use_osm=False)["appraisal"]["advanced"]["place_based"]
    assert block["places"]
    assert "gini_per_capita_benefit" in block["summary"]


def test_report_includes_place_based_and_sdi_groups(toy_scenario):
    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result

    md = assemble_result(run_model(toy_scenario, use_osm=False))["report_markdown"]
    assert "Place-based analysis (TAG A4.3)" in md
    assert "Group-level inputs (TAG A4.2)" in md
