"""Observed-data loaders: traffic counts, bus delays and STATS19 records."""

import json

import pytest

from imperialtag.data_pipeline import (DATASETS, ensure_dataset, fallback_bus_delays,
                                      fallback_stats19, fallback_traffic_counts,
                                      is_cached, load_bus_delays, load_dataset,
                                      load_manifest, load_observed_counts,
                                      load_stats19, verify_cache,
                                      verify_observed_data)


@pytest.fixture
def cache_root(tmp_path, monkeypatch):
    monkeypatch.delenv("IMPERIALTAG_DATA", raising=False)
    return tmp_path


def test_observed_datasets_are_registered_with_fallbacks():
    for name in ("traffic_counts", "bus_delays", "stats19"):
        assert name in DATASETS
        assert DATASETS[name]["fetch"] is None
        assert callable(DATASETS[name]["fallback"])


def test_fallbacks_are_deterministic():
    assert fallback_traffic_counts({}) == fallback_traffic_counts({})
    assert fallback_bus_delays({}) == fallback_bus_delays({})
    assert fallback_stats19({}) == fallback_stats19({})


def test_traffic_counts_loader(cache_root):
    entry = ensure_dataset("traffic_counts", root=cache_root)
    assert entry["status"] == "fallback"
    data = load_observed_counts(cache_root)
    assert data["status"] == "fallback"
    assert data["labels"] and len(data["labels"]) == len(data["observed"])
    assert all(count > 0 for count in data["observed"])
    assert all(link["capacity"] > 0 for link in data["links"])


def test_bus_delay_loader(cache_root):
    ensure_dataset("bus_delays", root=cache_root)
    data = load_bus_delays(cache_root)
    assert set(data["modelled_min"]) == {"peak", "off_peak"}
    assert data["modelled_min"]["peak"] == pytest.approx(3.2)
    assert data["forecast_min"]["off_peak"] == pytest.approx(2.0)


def test_stats19_loader_flattens_casualties(cache_root):
    ensure_dataset("stats19", root=cache_root)
    data = load_stats19(cache_root)
    assert data["counts"]["collisions"] == len(data["collisions"])
    assert data["counts"]["casualties"] == len(data["casualties"])
    assert data["counts"]["ksi"] == sum(
        1 for c in data["casualties"] if c["severity"] in ("fatal", "serious"))
    assert all("group" in c and "collision_id" in c for c in data["casualties"])
    # JSON round-trip keeps the nested casualties/vehicles readable.
    raw = load_dataset("stats19", cache_root)
    assert isinstance(raw, list) and isinstance(raw[0]["casualties"], list)


def test_online_without_a_fetch_uses_the_fallback_cleanly(cache_root):
    entry = ensure_dataset("traffic_counts", online=True, root=cache_root)
    assert entry["status"] == "fallback"
    assert entry["error"] is None
    assert "traffic_counts" in load_manifest(cache_root)["datasets"]


def test_observed_manifest_entries_verify(cache_root):
    for name in ("traffic_counts", "bus_delays", "stats19"):
        ensure_dataset(name, root=cache_root)
        assert is_cached(name, cache_root)
    ok, problems = verify_cache(cache_root)
    assert ok, problems


def test_read_only_loading_does_not_write_the_cache(cache_root):
    data = load_observed_counts(cache_root, write_fallback=False)
    assert data["status"] == "fallback"
    assert data["observed"]
    cache = cache_root / "data" / "cache"
    assert not (cache / "traffic_counts.csv").exists()
    assert not (cache / "manifest.json").exists()


def test_model_and_assembled_result_include_observed_data(toy_scenario):
    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result

    run = run_model(toy_scenario, use_osm=False)
    block = run["observed_data"]
    assert block["traffic_counts"]["observed"]
    assert set(block["bus_delays"]["modelled_min"]) == {"peak", "off_peak"}
    assert block["stats19"]["counts"]["collisions"] > 0
    assert block["stats19"]["by_group"]
    assert block["summary"]["count_sites"] == len(block["traffic_counts"]["observed"])
    result = assemble_result(run)
    assert result["observed_data"]["stats19"]["counts"]["ksi"] >= 0
    json.dumps(result)  # the public result stays JSON-safe


def test_verify_observed_data_accepts_fallbacks(cache_root):
    ok, problems = verify_observed_data(cache_root)
    assert ok, problems


def test_verify_observed_data_accepts_cached_files(cache_root):
    for name in ("traffic_counts", "bus_delays", "stats19"):
        ensure_dataset(name, root=cache_root)
    ok, problems = verify_observed_data(cache_root)
    assert ok, problems


def test_verify_observed_data_reports_a_corrupt_cache(cache_root):
    ensure_dataset("bus_delays", root=cache_root)
    path = cache_root / "data" / "cache" / DATASETS["bus_delays"]["filename"]
    path.write_text("period,modelled_min,forecast_min\npeak,not-a-number,3\n",
                    encoding="utf-8")
    ok, problems = verify_observed_data(cache_root)
    assert not ok
    assert any("bus_delays" in problem for problem in problems)


def test_verify_cli_reports_observed_data(cache_root, monkeypatch, capsys):
    from imperialtag.cli import main

    monkeypatch.setenv("IMPERIALTAG_DATA", str(cache_root / "data"))
    assert main(["verify"]) == 0
    assert "Observed data: OK" in capsys.readouterr().out


def test_teaching_topics_read_observed_data(toy_scenario):
    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result
    from imperialtag.teaching import lesson

    result = assemble_result(run_model(toy_scenario, use_osm=False))
    validation = {item["path"]: item for item in
                  lesson("validation", "practitioner", result=result)["evidence"]}
    safety = {item["path"]: item for item in
              lesson("safety", "practitioner", result=result)["evidence"]}
    assert validation["observed_data.traffic_counts"]["available"] is True
    assert validation["observed_data.bus_delays"]["available"] is True
    assert safety["observed_data.stats19"]["available"] is True
