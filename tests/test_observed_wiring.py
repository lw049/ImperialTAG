"""Observed-data ingestion, live fetchers and auto-wiring into the appraisal.

Every HTTP call is monkeypatched: the suite never touches the network.
"""

import json

import pytest

from imperialtag import data_pipeline
from imperialtag.config import ScenarioError, normalise_scenario, validate_scenario
from imperialtag.data_pipeline import (DATASETS, ensure_dataset, load_bus_delays,
                                      load_observed_counts, load_stats19)
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result
from imperialtag.teaching import lesson

JUNCTION = {
    "id": "test-junction",
    "lost_time_s": 5.0,
    "approaches": [
        {"id": "north", "flow_vph": 700, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.10, "pedestrian_crossing_m": 12.0, "conflicting_with": ["south"]},
        {"id": "south", "flow_vph": 650, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.12, "pedestrian_crossing_m": 12.0, "conflicting_with": ["north"]},
    ],
    "stages": [
        {"id": "ns", "movements": ["north", "south"], "min_green_s": 12},
    ],
}


def _scenario_with(toy_scenario, **blocks):
    scenario = dict(toy_scenario)
    scenario.update(blocks)
    return scenario


# ---------------------------------------------------------------------------
# Scenario-driven ingestion and precedence
# ---------------------------------------------------------------------------
def test_scenario_counts_records_take_precedence(tmp_path):
    ensure_dataset("traffic_counts", root=tmp_path)  # cached deterministic fallback
    cached = load_observed_counts(tmp_path)
    assert cached["status"] == "fallback"

    scenario = {"observed": {"traffic_counts": [
        {"link_id": "z0->z1", "label": "north arm", "observed_flow": 120, "capacity": 200},
    ]}}
    data = load_observed_counts(tmp_path, scenario=scenario)
    assert data["status"] == "scenario"
    assert data["observed"] == [120.0]
    assert data["links"][0]["link_id"] == "z0->z1"


def test_scenario_counts_file_path_resolves_against_scenario(tmp_path):
    (tmp_path / "counts.csv").write_text(
        "link_id,label,observed_flow,capacity\nz0->z1,north,120,200\n", encoding="utf-8")
    scenario = {"_path": str(tmp_path / "scenario.json"),
                "observed": {"traffic_counts": {"path": "counts.csv"}}}
    data = load_observed_counts(tmp_path, scenario=scenario)
    assert data["status"] == "scenario"
    assert data["observed"] == [120.0]


def test_adopted_cache_beats_the_fallback(tmp_path):
    cache = tmp_path / "data" / "cache"
    cache.mkdir(parents=True)
    (cache / DATASETS["traffic_counts"]["filename"]).write_text(
        "link_id,label,observed_flow,capacity\nX,real,55,100\n", encoding="utf-8")
    data = load_observed_counts(tmp_path)
    assert data["status"] == "adopted"
    assert data["observed"] == [55.0]


def test_scenario_bus_and_stats19_ingestion(tmp_path):
    buses = load_bus_delays(tmp_path, scenario={"observed": {"bus_delays": [
        {"period": "peak", "modelled_min": 2.4, "forecast_min": 3.0}]}})
    assert buses["status"] == "scenario"
    assert buses["modelled_min"] == {"peak": 2.4}

    (tmp_path / "stats.json").write_text(json.dumps([
        {"collision_id": "S1", "date": "2025-01-02", "severity": "serious",
         "lon": -0.08, "lat": 51.51,
         "casualties": [{"group": "Cyclist", "severity": "serious"},
                        {"group": "Pedestrian", "severity": "slight"}]},
    ]), encoding="utf-8")
    stats = load_stats19(tmp_path, scenario={
        "_path": str(tmp_path / "scenario.json"),
        "observed": {"stats19": {"path": "stats.json"}}})
    assert stats["status"] == "scenario"
    assert stats["counts"] == {"collisions": 1, "casualties": 2, "ksi": 1}
    assert {c["group"] for c in stats["casualties"]} == {"Cyclist", "Pedestrian"}


def test_scenario_validation_of_the_observed_block(toy_scenario):
    valid = _scenario_with(toy_scenario, observed={
        "traffic_counts": [{"link_id": "z0->z1", "observed_flow": 10}],
        "bus_delays": {"records": [{"period": "peak", "modelled_min": 3.0}]},
        "stats19": {"path": "stats.json"},
        "exposure_by_group": {"Cyclist": 1000},
        "_note": "ignored",
    })
    assert validate_scenario(valid) == []

    cases = [
        ([], "'observed' must be an object"),
        ({"nope": []}, "not a recognised observed-data key"),
        ({"traffic_counts": {"records": [], "path": "x.csv"}}, "not both"),
        ({"traffic_counts": {"path": ""}}, "non-empty string"),
        ({"traffic_counts": [1, 2]}, "list of objects"),
        ({"exposure_by_group": {"Cyclist": -1}}, "must be >= 0"),
    ]
    for observed, expected in cases:
        errors = validate_scenario(_scenario_with(toy_scenario, observed=observed))
        assert any(expected in error for error in errors), (observed, errors)

    bad = _scenario_with(toy_scenario, observed={"traffic_counts": {"path": ""}})
    with pytest.raises(ScenarioError):
        normalise_scenario(bad)


# ---------------------------------------------------------------------------
# Auto-wiring into run_model
# ---------------------------------------------------------------------------
def test_count_id_matching_reports_unmatched(toy_scenario):
    scenario = _scenario_with(toy_scenario, observed={"traffic_counts": [
        {"link_id": " Z0 => Z1 ", "label": "north arm", "observed_flow": 100},
        {"link_id": "not-a-link", "label": "orphan", "observed_flow": 50},
    ]})
    block = run_model(scenario, use_osm=False)["observed_data"]["validation"]["counts"]
    assert block["matched"] == [" Z0 => Z1 "]
    assert block["unmatched"] == ["not-a-link"]
    assert block["count"] == 1 and len(block["rows"]) == 1
    assert block["rows"][0]["label"] == "north arm"


def test_no_matching_links_is_reported_not_raised(toy_scenario):
    scenario = _scenario_with(toy_scenario, observed={"traffic_counts": [
        {"link_id": "A1", "observed_flow": 100}]})
    block = run_model(scenario, use_osm=False)["observed_data"]["validation"]["counts"]
    assert block["status"] == "skipped"
    assert block["unmatched"] == ["A1"]
    assert "rows" not in block


def test_junction_bus_delay_and_stats19_casualty_risk_are_wired(toy_scenario):
    scenario = _scenario_with(
        toy_scenario, junction=JUNCTION,
        observed={
            "bus_delays": [{"period": "off_peak", "modelled_min": 1.6,
                            "forecast_min": 2.0}],
            "stats19": [{"collision_id": "C1", "severity": "serious",
                         "casualties": [{"group": "Cyclist", "severity": "serious"},
                                        {"group": "Pedestrian", "severity": "slight"}]}],
            "exposure_by_group": {"Cyclist": 1000.0},
        })
    observed = run_model(scenario, use_osm=False)["observed_data"]
    bus = observed["validation"]["bus_delay"]
    assert bus["junction_supplied_peak"] is True
    assert bus["modelled_min"]["peak"] == bus["junction_peak_min"] > 0
    assert bus["modelled_min"]["off_peak"] == pytest.approx(1.6)
    assert set(bus["benchmark"]["periods"]) == {"peak", "off_peak"}

    risk = observed["casualty_risk"]
    assert set(risk["groups"]) >= {"Cyclist", "Pedestrian"}
    assert risk["groups"]["Cyclist"]["exposure"] == pytest.approx(1000.0)
    assert observed["exposure"]["overridden"] == ["Cyclist"]


def test_assembled_result_ast_and_teaching_expose_observed_blocks(toy_scenario):
    scenario = _scenario_with(toy_scenario, observed={
        "traffic_counts": [{"link_id": "z0->z1", "label": "north arm",
                            "observed_flow": 100, "capacity": 200}],
    })
    result = assemble_result(run_model(scenario, use_osm=False))
    assert result["observed_data"]["validation"]["counts"]["count"] == 1
    areas = {row[0] for row in result["ast"]["rows"]}
    assert "Management - Observed counts (GEH)" in areas
    assert "Social - Bus delay benchmark" in areas
    assert "Social - Casualty risk (STATS19)" in areas
    for topic, path in (("validation", "observed_data.validation.counts"),
                        ("validation", "observed_data.validation.bus_delay"),
                        ("safety", "observed_data.casualty_risk"),
                        ("safety", "observed_data.exposure")):
        evidence = {item["path"]: item for item in
                    lesson(topic, "practitioner", result=result)["evidence"]}
        assert evidence[path]["available"] is True, (topic, path)
    json.dumps(result)


# ---------------------------------------------------------------------------
# Offline guarantees
# ---------------------------------------------------------------------------
def test_fallbacks_are_deterministic_and_never_touch_the_network(
        tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("observed-data loading must not use the network")

    monkeypatch.setattr(data_pipeline, "_http_get", no_network)
    monkeypatch.setenv("IMPERIALTAG_DATA", str(tmp_path / "data"))

    first = load_observed_counts(write_fallback=False)
    second = load_observed_counts(write_fallback=False)
    assert first == second
    assert first["status"] == "fallback" and first["observed"]
    assert load_bus_delays(write_fallback=False)["modelled_min"]
    assert load_stats19(write_fallback=False)["counts"]["collisions"] > 0

    run = run_model(normalise_scenario({
        "name": "Offline", "slug": "offline",
        "zones": [{"id": "a", "name": "A", "lon": -0.3, "lat": 51.5,
                   "population": 1000, "employment": 900, "car_ownership": 0.3,
                   "imd_decile": 5},
                  {"id": "b", "name": "B", "lon": -0.2, "lat": 51.5,
                   "population": 1200, "employment": 1100, "car_ownership": 0.3,
                   "imd_decile": 5}],
        "stations": [{"id": "sa", "name": "A stop", "lon": -0.3, "lat": 51.5, "zone": "a"},
                     {"id": "sb", "name": "B stop", "lon": -0.2, "lat": 51.5, "zone": "b"}],
        "services": [{"id": "bus", "name": "Bus", "mode": "bus",
                      "stops": ["sa", "sb"], "headway_min": 10,
                      "speed_kmh": 20, "fare": 1.8}],
    }), use_osm=False)
    assert run["observed_data"]["traffic_counts"]["status"] == "fallback"


# ---------------------------------------------------------------------------
# Live fetchers (HTTP layer monkeypatched)
# ---------------------------------------------------------------------------
def test_fetch_traffic_counts_parses_aadf(monkeypatch):
    calls = []

    def fake_get(url, params=None, **kwargs):
        calls.append(url)
        return (
            "Count_point_id,Road_name,All_motor_vehicles,Latitude,Longitude\n"
            "1,A1,1000,51.50,-0.10\n"
            "2,A2,500,53.40,-2.20\n"
        ).encode()

    monkeypatch.setattr(data_pipeline, "_http_get", fake_get)
    rows = data_pipeline.fetch_traffic_counts({"bbox": (-0.2, 51.45, -0.05, 51.55)})
    assert calls == [data_pipeline.DFT_AADF_URL]
    assert len(rows) == 1
    assert rows[0]["link_id"] == "A1@1"
    assert rows[0]["observed_flow"] == 1000
    assert rows[0]["capacity"] == 1250


def test_fetch_bus_delays_parses_datastore_csv(monkeypatch):
    csv_url = "https://data.london.gov.uk/files/bus-performance.csv"

    def fake_get(url, params=None, **kwargs):
        if url == data_pipeline.LONDON_DATASTORE_CKAN_URL:
            assert params == {"q": data_pipeline.TFL_BUS_PERFORMANCE_QUERY}
            return json.dumps({"result": {"results": [
                {"resources": [{"format": "CSV", "url": csv_url}]}]}}).encode()
        assert url == csv_url
        return ("Period,Route,Excess Wait Time Min\n"
                "AM Peak,17,2.5\nOff Peak,17,1.1\n").encode()

    monkeypatch.setattr(data_pipeline, "_http_get", fake_get)
    rows = data_pipeline.fetch_bus_delays({})
    assert rows == [{"period": "peak", "route": "17", "modelled_min": 2.5},
                    {"period": "off_peak", "route": "17", "modelled_min": 1.1}]


def test_fetch_bus_delays_raises_without_a_csv(monkeypatch):
    monkeypatch.setattr(data_pipeline, "_http_get",
                        lambda url, params=None, **kwargs:
                        json.dumps({"result": {"results": []}}).encode())
    with pytest.raises(RuntimeError):
        data_pipeline.fetch_bus_delays({})


def test_fetch_stats19_joins_collisions_and_casualties(monkeypatch):
    def fake_get(url, params=None, **kwargs):
        if url == data_pipeline.STATS19_COLLISION_URL:
            return (
                "collision_index,date,collision_severity,longitude,latitude\n"
                "K1,01/04/2024,2.0,-0.086,51.510\n"
                "K2,02/04/2024,3,1.50,55.00\n"
            ).encode()
        assert url == data_pipeline.STATS19_CASUALTY_URL
        return (
            "collision_index,casualty_class,casualty_type,casualty_severity\n"
            "K1,3.0,0,2\n"
            "K1,1,1,3\n"
            "K9,1,9,1\n"
        ).encode()

    monkeypatch.setattr(data_pipeline, "_http_get", fake_get)
    rows = data_pipeline.fetch_stats19({"bbox": (-0.2, 51.45, -0.05, 51.55)})
    assert len(rows) == 1
    record = rows[0]
    assert record["collision_id"] == "K1"
    assert record["date"] == "2024-04-01"
    assert record["severity"] == "serious"
    assert [c["group"] for c in record["casualties"]] == ["Pedestrian", "Cyclist"]
    assert [c["severity"] for c in record["casualties"]] == ["serious", "slight"]


def test_observed_online_fetch_success_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setitem(data_pipeline.OBSERVED_FETCHERS, "traffic_counts",
                        lambda ctx: [{"link_id": "L1", "label": "live",
                                      "observed_flow": 10, "capacity": 20}])
    entry = ensure_dataset("traffic_counts", online=True, observed_online=True,
                           root=tmp_path, force=True)
    assert entry["status"] == "online"
    assert load_observed_counts(tmp_path)["observed"] == [10.0]

    def broken(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setitem(data_pipeline.OBSERVED_FETCHERS, "traffic_counts", broken)
    entry = ensure_dataset("traffic_counts", online=True, observed_online=True,
                           root=tmp_path, force=True)
    assert entry["status"] == "fallback"
    assert "network down" in (entry["error"] or "")
    assert load_observed_counts(tmp_path)["observed"]
