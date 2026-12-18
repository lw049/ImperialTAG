import json
from statistics import pstdev

import networkx as nx
import pytest

from imperialtag.data_pipeline import (DATASETS, ensure_dataset, fallback_boroughs,
                                      fallback_census, fallback_imd, is_cached,
                                      load_dataset, load_manifest,
                                      sha256_file_normalised, verify_cache)


def test_fallbacks_are_deterministic():
    assert json.dumps(fallback_boroughs({})) == json.dumps(fallback_boroughs({}))
    assert fallback_census({}) == fallback_census({})
    assert fallback_imd({}) == fallback_imd({})


def test_fallback_content_is_london_calibrated():
    gj = fallback_boroughs({})
    assert len(gj["features"]) == 33
    names = {f["properties"]["name"] for f in gj["features"]}
    assert "Hounslow" in names and "Barnet" in names and "Greenwich" in names
    rows = fallback_census({})
    assert len(rows) == 33
    assert all(0 <= r["car_owning_households_pct"] <= 100 for r in rows)
    assert all(r["usual_residents"] > 0 for r in rows)


def test_corrupt_manifest_is_tolerated(tmp_path):
    cache = tmp_path / "data" / "cache"
    cache.mkdir(parents=True)
    (cache / "manifest.json").write_text("{not json", encoding="utf-8")
    assert load_manifest(tmp_path)["datasets"] == {}


def test_census_car_totals_count_one_car_households():
    from imperialtag.data_pipeline import _census_car_totals

    rows = [
        {"GEOGRAPHY_CODE": "E1", "C2021_CARS_5": "0", "OBS_VALUE": "100"},
        {"GEOGRAPHY_CODE": "E1", "C2021_CARS_5": "1", "OBS_VALUE": "30"},
        {"GEOGRAPHY_CODE": "E1", "C2021_CARS_5": "2", "OBS_VALUE": "50"},
        {"GEOGRAPHY_CODE": "E1", "C2021_CARS_5": "3", "OBS_VALUE": "15"},
        {"GEOGRAPHY_CODE": "E1", "C2021_CARS_5": "4", "OBS_VALUE": "5"},
        {"GEOGRAPHY_CODE": "E9", "C2021_CARS_5": "1", "OBS_VALUE": "100"},
    ]
    households, car_owning, cars_total = _census_car_totals(rows, {"E1"})
    assert households == {"E1": 100}
    # Category 1 means no car, so 70 of 100 households own one.
    assert car_owning == {"E1": 70.0}
    assert cars_total == {"E1": 50 + 2 * 15 + 3 * 5}


def test_ensure_dataset_offline_writes_manifest_and_verifies(tmp_path):
    entry = ensure_dataset("boroughs", online=False, root=tmp_path)
    assert entry["status"] == "fallback"
    assert entry["sha256"]
    assert is_cached("boroughs", tmp_path)
    ok, problems = verify_cache(tmp_path)
    assert ok, problems
    manifest = load_manifest(tmp_path)
    assert "boroughs" in manifest["datasets"]


def test_tampered_cache_is_detected(tmp_path):
    ensure_dataset("census", online=False, root=tmp_path)
    path = tmp_path / "data" / "cache" / DATASETS["census"]["filename"]
    path.write_text("tampered\n", encoding="utf-8")
    assert not is_cached("census", tmp_path)
    ok, problems = verify_cache(tmp_path)
    assert not ok and problems


def test_crlf_working_copy_matches_lf_manifest(tmp_path):
    from imperialtag.data_pipeline import (dataset_path, ensure_dataset, is_cached,
                                           verify_cache)

    ensure_dataset("stats19", root=tmp_path)
    path = dataset_path("stats19", tmp_path)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert is_cached("stats19", tmp_path)
    ok, problems = verify_cache(tmp_path)
    assert ok, problems


def test_graphml_fallback_roundtrip(tmp_path):
    entry = ensure_dataset("osm_walk", online=False, root=tmp_path,
                           ctx={"bbox": (-0.10, 51.50, -0.05, 51.52)})
    assert entry["records"] > 0
    g = nx.read_graphml(tmp_path / "data" / "cache" / "osm_walk.graphml")
    assert g.number_of_nodes() > 0
    assert g.number_of_edges() > 0


def test_real_cache_verifies(project_root):
    if not (project_root / "data" / "cache" / "manifest.json").exists():
        pytest.skip("no data cache yet")
    ok, problems = verify_cache(project_root)
    assert ok, problems


def test_crlf_cache_file_is_used_not_replaced(project_root, tmp_path):
    src = project_root / "data" / "cache" / DATASETS["census"]["filename"]
    if not src.exists():
        pytest.skip("no data cache yet")
    cache = tmp_path / "data" / "cache"
    cache.mkdir(parents=True)
    dest = cache / DATASETS["census"]["filename"]
    # Native checkouts have CRLF; the manifest records the LF hash.
    lf = src.read_bytes().replace(b"\r\n", b"\n")
    dest.write_bytes(lf.replace(b"\n", b"\r\n"))
    (cache / "manifest.json").write_text(
        json.dumps({"datasets": {"census": {"sha256": sha256_file_normalised(dest)}}}),
        encoding="utf-8")
    before = dest.read_bytes()
    assert is_cached("census", tmp_path)
    rows = load_dataset("census", tmp_path)
    assert rows
    assert dest.read_bytes() == before


def test_ensure_dataset_keeps_concurrent_manifest_entries(tmp_path, monkeypatch):
    from imperialtag import data_pipeline

    original = data_pipeline._write_dataset

    def write_and_simulate_other_process(name, path, data):
        records = original(name, path, data)
        manifest = data_pipeline.load_manifest(tmp_path)
        manifest["datasets"]["other"] = {"sha256": "0" * 64}
        data_pipeline.save_manifest(manifest, tmp_path)
        return records

    monkeypatch.setattr(data_pipeline, "_write_dataset", write_and_simulate_other_process)
    ensure_dataset("census", online=False, root=tmp_path)
    assert set(load_manifest(tmp_path)["datasets"]) == {"census", "other"}


def test_tile_math_roundtrip():
    from imperialtag.data_pipeline import lonlat_to_tile, tile_lonlat

    for z, x, y in [(10, 511, 338), (12, 2045, 1361), (14, 8183, 5446)]:
        lon0, lat0, lon1, lat1 = tile_lonlat(z, x, y)
        fx, fy = lonlat_to_tile((lon0 + lon1) / 2, (lat0 + lat1) / 2, z)
        assert int(fx) == x and int(fy) == y
        assert lon0 < lon1 and lat0 < lat1


def test_tile_zoom_budget():
    from imperialtag.data_pipeline import UK_BBOX, UK_METROS, choose_tile_zoom, tiles_for_bbox

    # The 48-tile budget is a metro-detail budget: the whole UK bbox is far too
    # big for z10+, so only the national overview zooms apply to it.
    bbox = UK_METROS["Manchester"]
    z = choose_tile_zoom(bbox, max_tiles=48)
    assert 10 <= z <= 14
    assert len(tiles_for_bbox(bbox, z)) <= 48
    assert len(tiles_for_bbox(UK_BBOX, 6)) <= 48


def test_tiles_offline_cache_and_verify(tmp_path):
    from imperialtag.data_pipeline import verify_tiles

    entry = ensure_dataset("tiles", online=False, root=tmp_path,
                           ctx={"bbox": (-0.2, 51.45, -0.15, 51.50)})
    assert entry["records"] > 0
    assert entry["status"] == "fallback"
    ok, problems, stats = verify_tiles(tmp_path)
    assert ok, problems
    assert stats["fallback"] == stats["total"]
    ok_all, problems_all = verify_cache(tmp_path)
    assert ok_all, problems_all


def test_tampered_tile_is_detected(tmp_path):
    from imperialtag.data_pipeline import load_tile_manifest, tile_path, verify_tiles

    ensure_dataset("tiles", online=False, root=tmp_path,
                   ctx={"bbox": (-0.2, 51.45, -0.15, 51.50)})
    manifest = load_tile_manifest(tmp_path)
    z, x, y = (int(v) for v in next(iter(manifest["tiles"])).split("/"))
    tile_path(z, x, y, tmp_path).write_bytes(b"not a png")
    ok, problems, _ = verify_tiles(tmp_path)
    assert not ok
    assert any("mismatch" in p for p in problems)


def test_missing_tile_is_repaired(tmp_path):
    from imperialtag.data_pipeline import load_tile_manifest, tile_path, verify_tiles

    ctx = {"bbox": (-0.2, 51.45, -0.15, 51.50)}
    ensure_dataset("tiles", online=False, root=tmp_path, ctx=ctx)
    manifest = load_tile_manifest(tmp_path)
    z, x, y = (int(v) for v in next(iter(manifest["tiles"])).split("/"))
    tile_path(z, x, y, tmp_path).unlink()
    assert not is_cached("tiles", tmp_path)
    ensure_dataset("tiles", online=False, root=tmp_path, ctx=ctx)
    ok, problems, _ = verify_tiles(tmp_path)
    assert ok, problems


def test_tile_cache_covers_required_uk_extent(project_root):
    from imperialtag.data_pipeline import UK_BBOX, UK_METROS, load_tile_manifest, tile_path

    manifest = load_tile_manifest(project_root)
    if not manifest:
        pytest.skip("no tile cache yet")
    assert manifest["schema"] == "imperialtag.tiles/1"
    assert manifest["bbox"] == list(UK_BBOX)
    assert manifest["zooms"] == [6, 7, 8, 11, 12, 13]
    assert manifest["tile_size"] == 256
    assert len(manifest["metros"]) == 8
    assert sorted(manifest["metros"]) == sorted(UK_METROS)
    z, x, y = (int(v) for v in next(iter(manifest["tiles"])).split("/"))
    path = tile_path(z, x, y, project_root)
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width = int.from_bytes(header[16:20], "big")
    height = int.from_bytes(header[20:24], "big")
    assert (width, height) == (256, 256)


def _png_stats(raw: bytes):
    from io import BytesIO

    from PIL import Image

    img = Image.open(BytesIO(raw)).convert("RGB")
    pixels = img.tobytes()
    colours = len(set(zip(pixels[0::3], pixels[1::3], pixels[2::3], strict=True)))
    stddev = [pstdev(pixels[c::3]) for c in range(3)]
    return img.size, colours, stddev


def test_fallback_tiles_are_uk_rendered_not_flat():
    from imperialtag.data_pipeline import fallback_tile_png, lonlat_to_tile

    samples = {
        "UK land (London)": (-0.1276, 51.5072, 6),
        "UK sea/overview (North Sea)": (1.5, 55.0, 6),
        "arbitrary ocean (Atlantic)": (-30.0, 30.0, 8),
    }
    for label, (lon, lat, z) in samples.items():
        fx, fy = lonlat_to_tile(lon, lat, z)
        size, colours, stddev = _png_stats(fallback_tile_png(z, int(fx), int(fy)))
        assert size == (256, 256), label
        assert colours > 32, f"{label}: only {colours} colours"
        assert all(sd > 5 for sd in stddev), f"{label}: channel stddev {stddev}"


def test_cached_tiles_are_not_solid_grey(project_root):
    from imperialtag.data_pipeline import load_tile_manifest, tile_path

    manifest = load_tile_manifest(project_root)
    if not manifest:
        pytest.skip("no tile cache yet")
    for key in sorted(manifest["tiles"])[:4]:
        z, x, y = (int(v) for v in key.split("/"))
        _, _, stddev = _png_stats(tile_path(z, x, y, project_root).read_bytes())
        assert max(stddev) > 0, f"{key} is a solid colour"


def test_suggest_location_by_uk_place_name():
    from imperialtag.data_pipeline import suggest_location

    body = suggest_location(None, None, q="Manchester")
    assert "Manchester" in (body["name"] or "")
    assert body["lon"] is not None and body["lat"] is not None
    assert body["matches"] and body["matches"][0]["name"].startswith("Manchester")


def test_suggest_location_nearest_uk_lad_and_stop():
    from imperialtag.data_pipeline import suggest_location

    body = suggest_location(-2.2426, 53.4808)
    assert body["lad"] and "Manchester" in body["lad"]["name"]
    assert body["naptan"] and body["naptan"]["distance_m"] >= 0


def test_ensure_all_isolates_one_dataset_failure(monkeypatch, tmp_path):
    from imperialtag import data_pipeline

    def fake_ensure(name, **kwargs):
        if name == "census":
            raise OSError("disk full")
        return {"name": name, "status": "fallback", "records": 1, "source": "test"}

    monkeypatch.setattr(data_pipeline, "ensure_dataset", fake_ensure)
    out = data_pipeline.ensure_all(names=["census", "imd"], root=tmp_path)
    assert out["datasets"]["census"]["status"] == "error"
    assert "disk full" in out["datasets"]["census"]["error"]
    assert out["datasets"]["imd"]["status"] == "fallback"


def test_force_refresh_keeps_a_valid_cache_when_fetch_fails(monkeypatch, tmp_path):
    from imperialtag import data_pipeline

    ensure_dataset("boroughs", online=False, root=tmp_path)
    cache_file = tmp_path / "data" / "cache" / "boroughs.geojson"
    before = cache_file.read_bytes()

    def fail(ctx):
        raise RuntimeError("source offline")

    monkeypatch.setitem(data_pipeline.DATASETS["boroughs"], "fetch", fail)
    kept = ensure_dataset("boroughs", online=True, force=True, root=tmp_path)
    assert "source offline" in kept["refresh_error"]
    assert cache_file.read_bytes() == before
    assert is_cached("boroughs", tmp_path)


def test_tiles_present_rejects_a_corrupt_tile(tmp_path):
    from imperialtag.data_pipeline import _tiles_present, sha256_file, tile_path

    path = tile_path(10, 0, 0, tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"real tile")
    manifest = {"tiles": {"10/0/0": {"sha256": sha256_file(path)}}}
    assert _tiles_present(manifest, tmp_path)
    path.write_bytes(b"corrupt")
    assert not _tiles_present(manifest, tmp_path)


def test_place_entries_precompute_lowercase_names():
    from imperialtag.data_pipeline import _place_entries

    entries = _place_entries()
    assert entries
    for _, low, name, _, _, _ in entries:
        assert low == str(name).lower()

def test_atomic_write_does_not_reuse_a_predictable_tmp_file(tmp_path):
    from imperialtag.data_pipeline import _atomic_write_text

    target = tmp_path / "x.txt"
    trap = tmp_path / "x.txt.tmp"
    trap.write_text("keep", encoding="utf-8")
    _atomic_write_text(target, "new")
    assert target.read_text(encoding="utf-8") == "new"
    assert trap.read_text(encoding="utf-8") == "keep"

def test_lsoa_fallback_works_with_real_msoa_boundaries():
    from imperialtag.data_pipeline import fallback_lsoa

    out = fallback_lsoa({})
    assert out["features"]
    assert all(f["properties"]["population"] >= 0 for f in out["features"])