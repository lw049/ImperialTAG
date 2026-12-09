"""The Research Lab wiring: every standalone module answers through web.py."""
import pytest

from imperialtag.web import ApiError, research_tool


def test_research_abm_returns_matrix_tour_and_vkm():
    data = research_tool("abm", "wlo")
    assert set(data["matrix"]["scores"]) == {"agent", "activities", "facilities",
                                             "location", "time", "resources"}
    assert data["tour"]["saved_g"]
    assert data["rideshare"]["net_vkm"] <= 0
    assert data["av_escort"]["net_vkm"] > 0  # returning to the depot costs VKM


def test_research_bid_rent_clears_the_land_market():
    data = research_tool("bid-rent", "wlo")
    market = data["market"]
    assert market["converged"]
    assert set(market["rents"]) == {zone["id"] for zone in data["zones"]}
    assert all(rent >= 0 for rent in market["rents"].values())


def test_research_flyvbjerg_profiles_and_audits_governance():
    data = research_tool("flyvbjerg", "wlo")
    assert data["transport_mode"] in ("rail", "road")
    assert data["profile"]["ranking"][0] == data["profile"]["top_failure_mode"]
    assert set(data["gaps"]) == {"strategic", "economic", "managerial",
                                 "financial", "commercial"}
    # EAST is a Stage 1 document and is not produced by the appraisal endpoint.
    assert "east" in data["gaps"]["strategic"]["missing"]["stage_1"]


def test_research_sifting_scores_the_scenario():
    data = research_tool("sifting", "wlo")
    assert data["options"]
    assert data["options"][0]["rag"].keys() == {"Strategic", "Economic", "Managerial",
                                               "Financial", "Commercial"}


def test_research_unknown_tool_is_a_404():
    with pytest.raises(ApiError) as excinfo:
        research_tool("teleport", "wlo")
    assert excinfo.value.status == 404
