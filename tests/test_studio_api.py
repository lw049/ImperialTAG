"""Scenario Studio API: schema validation, create, clone, delete protection, run."""

import json
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

import imperialtag.web as web
from imperialtag.web import Handler


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.verbose = False
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def studio_env(tmp_path, monkeypatch):
    """Isolate scenario storage and outputs, and clear the in-memory caches."""
    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    monkeypatch.setenv("IMPERIALTAG_SCENARIOS", str(scenarios))
    outputs = tmp_path / "outputs"
    outputs.mkdir()
    monkeypatch.setattr(web, "outputs_dir", lambda: outputs)
    web._CACHE.clear()
    web._SCENARIO_INDEX.clear()
    web._SUGGEST_CACHE.clear()
    return tmp_path


def _payload(toy_scenario, slug, name="Studio Toy"):
    payload = {k: v for k, v in toy_scenario.items() if not k.startswith("_")}
    payload["slug"] = slug
    payload["name"] = name
    return payload


def test_cross_origin_post_is_rejected(server, studio_env):
    blocked = requests.post(server + "/api/scenarios", timeout=30,
                            headers={"Origin": "http://evil.example"},
                            json={"name": "X"})
    assert blocked.status_code == 403
    # A same-origin request passes the guard and reaches the schema validation.
    allowed = requests.post(server + "/api/scenarios", timeout=30, headers={"Origin": server},
                            json={"name": "", "slug": "Bad Slug", "zones": [],
                                  "stations": [], "services": []})
    assert allowed.status_code == 422


def test_create_rejects_invalid_schema(server, studio_env):
    r = requests.post(server + "/api/scenarios", timeout=30,
                      json={"name": "", "slug": "Bad Slug", "zones": [], "stations": [], "services": []})
    assert r.status_code == 422
    errors = r.json()["errors"]
    assert any("name" in e for e in errors)
    assert any("slug" in e for e in errors)
    assert any("zones" in e for e in errors)


def test_create_runs_appraisal_and_writes_twenty_files(server, studio_env, toy_scenario):
    r = requests.post(server + "/api/scenarios", timeout=300,
                      json=_payload(toy_scenario, "studio-toy"))
    assert r.status_code == 201, r.text
    state = r.json()
    assert state["schema"] == "imperialtag.state/1"
    assert state["scenario"]["slug"] == "studio-toy"
    out = studio_env / "outputs" / "studio-toy"
    files = sorted(p.name for p in out.iterdir() if p.is_file())
    assert len(files) == 20, files
    assert {"state.json", "result.json", "monte_carlo_summary.csv", "report.html",
            "tornado.png", "map.svg"} <= set(files)
    assert (studio_env / "scenarios" / "studio-toy.json").is_file()
    with open(out / "state.json", encoding="utf-8") as fh:
        assert json.load(fh)["appraisal"]["monte_carlo"]["draws"] == 1000


def test_list_scenarios_includes_cached_kpis(server, studio_env, toy_scenario):
    requests.post(server + "/api/scenarios", timeout=300,
                  json=_payload(toy_scenario, "studio-kpi"))
    r = requests.get(server + "/api/scenarios", timeout=30)
    assert r.status_code == 200
    entry = next(s for s in r.json()["scenarios"] if s["slug"] == "studio-kpi")
    assert entry["protected"] is False
    assert entry["kpis"]["bcr"] is not None
    assert entry["kpis"]["p50"] is not None
    assert "car" in entry["kpis"]["mode_shift_pp"]


def test_clone_scenario(server, studio_env, toy_scenario):
    requests.post(server + "/api/scenarios", timeout=300,
                  json=_payload(toy_scenario, "studio-source"))
    r = requests.post(server + "/api/scenarios/studio-source/clone", timeout=60,
                      json={"slug": "studio-option-2", "name": "Option 2 / Mitigation"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["slug"] == "studio-option-2"
    assert body["scenario"]["name"] == "Option 2 / Mitigation"
    assert (studio_env / "scenarios" / "studio-option-2.json").is_file()
    again = requests.post(server + "/api/scenarios/studio-source/clone", timeout=60,
                          json={"slug": "studio-option-2"})
    assert again.status_code == 409


def test_delete_protects_benchmarks_and_removes_user_scenarios(server, studio_env, toy_scenario, project_root):
    for benchmark in ("wlo", "sl11"):
        (studio_env / "scenarios" / f"{benchmark}.json").write_text(
            (project_root / "scenarios" / f"{benchmark}.json").read_text(encoding="utf-8"), encoding="utf-8")
        protected = requests.delete(server + f"/api/scenarios/{benchmark}", timeout=30)
        assert protected.status_code == 403
        assert (studio_env / "scenarios" / f"{benchmark}.json").is_file()

    requests.post(server + "/api/scenarios", timeout=300,
                  json=_payload(toy_scenario, "studio-delete-me"))
    deleted = requests.delete(server + "/api/scenarios/studio-delete-me", timeout=30)
    assert deleted.status_code == 200
    assert not (studio_env / "scenarios" / "studio-delete-me.json").exists()
    assert requests.delete(server + "/api/scenarios/studio-delete-me", timeout=30).status_code == 404


def test_delete_rejects_bad_host_and_cross_origin(server):
    bad_host = requests.delete(server + "/api/scenarios/does-not-exist", timeout=10,
                               headers={"Host": "evil.example"})
    assert bad_host.status_code == 403
    cross_origin = requests.delete(server + "/api/scenarios/does-not-exist", timeout=10,
                                   headers={"Origin": "http://evil.example"})
    assert cross_origin.status_code == 403


def test_suggest_returns_naptan_and_boundary_zones(server, studio_env):
    r = requests.get(server + "/api/suggest", params={"lon": -0.12, "lat": 51.5}, timeout=120)
    assert r.status_code == 200
    body = r.json()
    for key in ("msoa", "lsoa", "naptan"):
        assert key in body
    assert body["naptan"]["name"]
    assert body["msoa"]["name"]
    assert body["lsoa"]["name"]
    assert body["naptan"]["distance_m"] >= 0


def test_suggest_uk_place_query_without_coordinates(server, studio_env):
    r = requests.get(server + "/api/suggest", params={"q": "Manchester"}, timeout=120)
    assert r.status_code == 200
    body = r.json()
    assert "Manchester" in body["name"]
    assert body["lon"] is not None and body["lat"] is not None

def test_create_rejects_negative_interchange_penalty(server, studio_env, toy_scenario):
    payload = _payload(toy_scenario, "studio-bad-penalty")
    payload["services"] = [dict(service) for service in payload["services"]]
    payload["services"][0]["interchange_penalty_min"] = -1
    r = requests.post(server + "/api/scenarios", json=payload, timeout=30)
    assert r.status_code == 422
    assert any("interchange_penalty_min" in error for error in r.json()["errors"])


def test_overwrite_updates_user_scenario_but_never_a_benchmark(server, studio_env, toy_scenario, project_root):
    payload = _payload(toy_scenario, "studio-overwrite")
    assert requests.post(server + "/api/scenarios", json=payload, timeout=300).status_code == 201
    payload["assumptions"]["appraisal"]["capex_m"] = 999
    payload["overwrite"] = True
    assert requests.post(server + "/api/scenarios", json=payload, timeout=300).status_code == 201
    saved = json.loads((studio_env / "scenarios" / "studio-overwrite.json").read_text(encoding="utf-8"))
    assert saved["assumptions"]["appraisal"]["capex_m"] == 999

    benchmark = json.loads((project_root / "scenarios" / "wlo.json").read_text(encoding="utf-8"))
    (studio_env / "scenarios" / "wlo.json").write_text(json.dumps(benchmark), encoding="utf-8")
    benchmark["overwrite"] = True
    blocked = requests.post(server + "/api/scenarios", json=benchmark, timeout=60)
    assert blocked.status_code == 403

def test_create_rejects_malformed_shapes_with_422(server, studio_env, toy_scenario):
    bad_shape = {"name": "X", "slug": "studio-x", "zones": {"a": 1},
                 "stations": [], "services": []}
    assert requests.post(server + "/api/scenarios", json=bad_shape, timeout=30).status_code == 422
    bad_assumptions = _payload(toy_scenario, "studio-bad-assumptions")
    bad_assumptions["assumptions"] = 5
    r = requests.post(server + "/api/scenarios", json=bad_assumptions, timeout=30)
    assert r.status_code == 422
    assert any("malformed" in error or "assumptions" in error for error in r.json()["errors"])

def test_create_rejects_non_string_slug(server, studio_env, toy_scenario):
    payload = _payload(toy_scenario, "studio-numeric")
    payload["slug"] = 123
    r = requests.post(server + "/api/scenarios", json=payload, timeout=30)
    assert r.status_code == 422
    assert any("slug" in error for error in r.json()["errors"])


def test_routes_reject_path_traversal(server, studio_env):
    assert requests.get(server + "/api/export/..%2F..%2Fevil", timeout=30).status_code == 404
    assert requests.get(server + "/api/scenario/..%2F..%2Fetc", timeout=30).status_code == 404
    r = requests.get(server + "/api/suggest", timeout=30,
                     params={"lon": -0.12, "lat": 51.5, "scenario": "../wlo"})
    assert r.status_code == 404


UK_CITY_COORDS = [
    ("Manchester", -2.2426, 53.4808),
    ("Leeds", -1.5497, 53.8008),
    ("Birmingham", -1.8904, 52.4862),
]


def test_create_runs_uk_creator_scenario(server, studio_env, toy_scenario):
    """A creator-saved scenario with real UK city coordinates runs end to end."""
    payload = _payload(toy_scenario, "studio-uk-toy", name="UK Toy Network")
    zones = [dict(zone) for zone in payload["zones"]]
    for i, zone in enumerate(zones):
        borough, lon, lat = UK_CITY_COORDS[i % len(UK_CITY_COORDS)]
        zone.update(lon=lon + 0.005 * i, lat=lat + 0.002 * i, borough=borough)
    zone_of = {zone["id"]: zone for zone in zones}
    stations = [dict(station) for station in payload["stations"]]
    for station in stations:
        station.update(lon=zone_of[station["zone"]]["lon"],
                       lat=zone_of[station["zone"]]["lat"])
    payload["zones"], payload["stations"] = zones, stations

    r = requests.post(server + "/api/scenarios", timeout=300, json=payload)
    assert r.status_code == 201, r.text
    state = r.json()
    assert state["schema"] == "imperialtag.state/1"
    assert state["scenario"]["slug"] == "studio-uk-toy"
    out = studio_env / "outputs" / "studio-uk-toy"
    files = [p.name for p in out.iterdir() if p.is_file()]
    assert len(files) == 20, files
    saved = json.loads((studio_env / "scenarios" / "studio-uk-toy.json").read_text(encoding="utf-8"))
    assert {zone["borough"] for zone in saved["zones"]} == {"Manchester", "Leeds", "Birmingham"}


def test_benchmark_slug_is_protected_even_without_its_file(server, studio_env, toy_scenario):
    saved = {name: studio_env / "scenarios" / name for name in ("wlo.json", "sl11.json")}
    backups = {name: path.read_bytes() for name, path in saved.items() if path.exists()}
    for path in saved.values():
        path.unlink(missing_ok=True)
    try:
        r = requests.post(server + "/api/scenarios", timeout=120,
                          json=_payload(toy_scenario, "wlo"))
        assert r.status_code == 403
    finally:
        for name, data in backups.items():
            saved[name].write_bytes(data)