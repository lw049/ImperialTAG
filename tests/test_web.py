import io
import json
import threading
import zipfile
from http.server import ThreadingHTTPServer

import pytest
import requests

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


def test_health(server):
    r = requests.get(server + "/api/health", timeout=10)
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_non_local_host_is_rejected(server):
    r = requests.get(server + "/api/health", timeout=10, headers={"Host": "evil.example"})
    assert r.status_code == 403


def test_scenarios_listed(server):
    r = requests.get(server + "/api/scenarios", timeout=10)
    assert r.status_code == 200
    slugs = {s["slug"] for s in r.json()["scenarios"]}
    assert {"wlo", "sl11"} <= slugs


def test_scenario_result(server):
    r = requests.get(server + "/api/scenario/wlo", timeout=120)
    assert r.status_code == 200
    payload = r.json()
    assert payload["scenario"]["slug"] == "wlo"
    assert payload["result"]["kpis"]["bcr"] > 0
    assert payload["result"]["tee"]["rows"]


def test_evaluate_with_overrides(server):
    base = requests.get(server + "/api/scenario/sl11", timeout=120).json()["result"]
    r = requests.post(server + "/api/evaluate", timeout=120,
                      json={"scenario": "sl11", "overrides": {"capex_m": 500}})
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["kpis"]["bcr"] < base["kpis"]["bcr"]


def test_evaluate_bad_request(server):
    assert requests.post(server + "/api/evaluate", json={}, timeout=10).status_code == 400
    assert requests.post(server + "/api/evaluate", data="{bad json",
                          headers={"Content-Type": "application/json"},
                          timeout=10).status_code == 400


def test_static_frontend_served(server):
    r = requests.get(server + "/", timeout=10)
    assert r.status_code == 200
    assert "text/html" in r.headers["Content-Type"]
    assert "ImperialTAG" in r.text


def test_static_traversal_blocked(server):
    r = requests.get(server + "/static/../config.py", timeout=10)
    assert r.status_code == 404


def test_tile_route_serves_png(server):
    from imperialtag.data_pipeline import TILE_BBOX, tiles_for_bbox

    x, y = tiles_for_bbox(TILE_BBOX, 10)[0]
    r = requests.get(server + f"/tiles/10/{x}/{y}.png", timeout=30)
    assert r.status_code == 200
    assert r.headers["Content-Type"] == "image/png"
    assert r.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_tile_route_fallback_and_invalid(server):
    from imperialtag.data_pipeline import TILE_BBOX, tile_path, tiles_for_bbox

    x, y = tiles_for_bbox(TILE_BBOX, 11)[0]
    r = requests.get(server + f"/tiles/11/{x}/{y}.png", timeout=30)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    # A valid but uncached tile is served from memory, never written on a GET.
    uncached = tile_path(19, 0, 0)
    if uncached.exists():
        uncached.unlink()
    r = requests.get(server + "/tiles/19/0/0.png", timeout=30)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert not uncached.exists()
    bad = requests.get(server + "/tiles/10/99999/0.png", timeout=10)
    assert bad.status_code == 404


def test_export_zip(server, project_root):
    r = requests.get(server + "/api/export/wlo", timeout=180)
    assert r.status_code == 200
    assert r.headers["Content-Type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
    assert any(n.endswith("report.html") for n in names)
    assert any(n.endswith("ast.json") for n in names)
    assert (project_root / "outputs" / "wlo" / "state.json").is_file()


JUNCTION = {
    "id": "monument", "lost_time_s": 5.0,
    "approaches": [
        {"id": "kw_n", "flow_vph": 650, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.08, "pedestrian_crossing_m": 12.0,
         "conflicting_with": ["kw_s"]},
        {"id": "kw_s", "flow_vph": 600, "saturation_vph": 1800, "lanes": 2,
         "bus_share": 0.10, "pedestrian_crossing_m": 12.0,
         "conflicting_with": ["kw_n"]},
    ],
    "stages": [{"id": "kw", "movements": ["kw_n", "kw_s"], "min_green_s": 12}],
}


@pytest.fixture
def junction_scenario(tmp_path, monkeypatch, toy_scenario):
    """A scenario with a junction block in an isolated scenarios directory."""
    scenarios = tmp_path / "scenarios"
    scenarios.mkdir()
    monkeypatch.setenv("IMPERIALTAG_SCENARIOS", str(scenarios))
    payload = {k: v for k, v in toy_scenario.items() if not k.startswith("_")}
    payload.update(slug="junction-toy", name="Junction Toy", junction=JUNCTION)
    (scenarios / "junction-toy.json").write_text(json.dumps(payload), encoding="utf-8")
    plain = {k: v for k, v in toy_scenario.items() if not k.startswith("_")}
    plain.update(slug="plain-toy", name="Plain Toy")
    (scenarios / "plain-toy.json").write_text(json.dumps(plain), encoding="utf-8")
    return "junction-toy"


@pytest.mark.parametrize("fmt,expected", [
    ("sumo", {"junction.nod.xml", "junction.edg.xml", "junction.con.xml",
              "junction.tll.xml", "junction.rou.xml", "junction.netccfg",
              "junction.sumocfg"}),
    ("vissim", {"junction.xml", "junction.demand.csv", "junction_vissim_com.py"}),
])
def test_junction_export_route_returns_documents(server, junction_scenario, fmt, expected):
    r = requests.get(server + "/api/junction/export", timeout=30,
                     params={"scenario": junction_scenario, "format": fmt})
    assert r.status_code == 200, r.text
    assert r.headers["Content-Type"] == "application/zip"
    names = {name.split("/", 1)[1] for name in zipfile.ZipFile(io.BytesIO(r.content)).namelist()}
    assert names == expected


def test_junction_export_route_rejects_bad_requests(server, junction_scenario):
    assert requests.get(server + "/api/junction/export", timeout=30).status_code == 400
    assert requests.get(server + "/api/junction/export", timeout=30,
                        params={"scenario": junction_scenario,
                                "format": "quadrature"}).status_code == 400
    assert requests.get(server + "/api/junction/export", timeout=30,
                        params={"scenario": "plain-toy", "format": "sumo"}).status_code == 404
    assert requests.get(server + "/api/junction/export", timeout=30,
                        params={"scenario": "..%2Fwlo", "format": "sumo"}).status_code == 404


# ---------------------------------------------------------------------------
# CIVE70120 curriculum: API plumbing and frontend views
# ---------------------------------------------------------------------------
def test_evaluate_with_curriculum_overrides(server):
    overrides = {"curriculum": {
        "lutm_enabled": True, "lutm_years": 2, "deterrence": "power",
        "accessibility": "cumulative", "access_threshold_min": 25,
        "mcda_mode": "expert",
    }}
    r = requests.post(server + "/api/evaluate", timeout=180,
                      json={"scenario": "sl11", "overrides": overrides})
    assert r.status_code == 200
    result = r.json()["result"]

    curriculum = result["curriculum"]
    assert curriculum["settings"]["deterrence"] == "power"
    assert curriculum["accessibility_method"] == "cumulative"
    assert curriculum["accessibility"]["method"] == "cumulative"
    assert curriculum["lutm"]["summary"]["years"] == 2

    assignment = result["assignment"]
    assert assignment["enabled"] is True
    assert assignment["ue"]["total_time"] > 0
    assert assignment["price_of_anarchy"]["poa"] >= 1.0

    emdss = result["emdss"]
    assert emdss["mcda"]["mode"] == "expert"
    assert emdss["mcda"]["basic"]["pairwise_ahp"]["weights"]
    assert emdss["mcda"]["expert"]["consistency"]["consistency_ratio"] >= 0
    assert emdss["fra"]["prob_bcr_gt_1"] is not None

    assert result["cv"]["by_purpose"]
    assert result["future_mobility"]["matrix"]["Hybrid Work"]
    assert result["stakeholders"]["rows"]
    assert result["five_cases"]["management"]


def test_evaluate_curriculum_assignment_off_and_log_sum(server):
    r = requests.post(server + "/api/evaluate", timeout=180,
                      json={"scenario": "sl11",
                            "overrides": {"curriculum": {"assignment": "off",
                                                         "accessibility": "log_sum"}}})
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["assignment"]["enabled"] is False
    assert result["curriculum"]["accessibility"]["method"] == "log_sum"
    assert result["curriculum"]["accessibility"]["base_mean"] is not None


def test_frontend_curriculum_controls_and_views(server):
    html = requests.get(server + "/", timeout=10).text
    for control in ['id="cur-lutm"', 'id="cur-lutm-years"', 'id="cur-deterrence"',
                    'id="cur-accessibility"', 'id="cur-threshold"', 'id="cur-mcda"',
                    'data-tab="curriculum"', 'id="panel-curriculum"']:
        assert control in html, control
    js = requests.get(server + "/static/app.js", timeout=10).text
    for marker in ["data-curriculum", "renderCurriculum", "curriculumAssignment",
                   "curriculumWelfare", "curriculumEmdss", "curriculumFuture",
                   "curriculumStakeholders", "curriculumFiveCases",
                   "result.future_mobility", "result.stakeholders", "result.five_cases"]:
        assert marker in js, marker
