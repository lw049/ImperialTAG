"""Observed-data loaders: traffic counts, bus delays and STATS19 records."""

import pytest

from imperialtag.data_pipeline import (DATASETS, ensure_dataset, fallback_bus_delays,
                                      fallback_stats19, fallback_traffic_counts,
                                      is_cached, load_bus_delays, load_dataset,
                                      load_manifest, load_observed_counts,
                                      load_stats19, verify_cache)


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
