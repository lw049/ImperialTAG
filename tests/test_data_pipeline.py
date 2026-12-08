import json

import networkx as nx
import pytest

from imperialtag.data_pipeline import (DATASETS, ensure_dataset, fallback_boroughs,
                                      fallback_census, fallback_imd, is_cached,
                                      load_manifest, verify_cache)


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


def test_tile_math_roundtrip():
    from imperialtag.data_pipeline import lonlat_to_tile, tile_lonlat

    for z, x, y in [(10, 511, 338), (12, 2045, 1361), (14, 8183, 5446)]:
        lon0, lat0, lon1, lat1 = tile_lonlat(z, x, y)
        fx, fy = lonlat_to_tile((lon0 + lon1) / 2, (lat0 + lat1) / 2, z)
        assert int(fx) == x and int(fy) == y
        assert lon0 < lon1 and lat0 < lat1


def test_tile_zoom_budget():
    from imperialtag.data_pipeline import TILE_BBOX, choose_tile_zoom, tiles_for_bbox

    z = choose_tile_zoom(TILE_BBOX, max_tiles=48)
    assert 10 <= z <= 14
    assert len(tiles_for_bbox(TILE_BBOX, z)) <= 48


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


def test_tile_cache_covers_required_london_extent(project_root):
    from imperialtag.data_pipeline import load_tile_manifest, tile_path

    manifest = load_tile_manifest(project_root)
    if not manifest:
        pytest.skip("no tile cache yet")
    assert manifest["bbox"] == [-0.52, 51.28, 0.34, 51.7]
    assert manifest["zooms"] == [10, 11, 12, 13, 14]
    assert manifest["tile_size"] == 256
    z, x, y = (int(v) for v in next(iter(manifest["tiles"])).split("/"))
    path = tile_path(z, x, y, project_root)
    header = path.read_bytes()[:24]
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    width = int.from_bytes(header[16:20], "big")
    height = int.from_bytes(header[20:24], "big")
    assert (width, height) == (256, 256)
