import io
import json
import threading
import zipfile
from http.server import ThreadingHTTPServer

import pytest
import requests

from imperialtag.http_common import discard_body
from imperialtag.web import Handler


@pytest.fixture
def no_tile_download(monkeypatch):
    """Fail every tile download: the tests must stay offline and never write the cache."""
    from imperialtag import data_pipeline

    def _fail(*args, **kwargs):
        raise OSError("tile downloads are disabled in tests")

    monkeypatch.setattr(data_pipeline, "_download_tile", _fail)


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


def test_data_status(server):
    r = requests.get(server + "/api/data", timeout=10)
    assert r.status_code == 200
    payload = r.json()
    assert "generated" in payload
    datasets = payload["datasets"]
    assert datasets and all("status" in entry and "source" in entry
                            for entry in datasets.values())


def test_versioned_api_aliases(server):
    assert requests.get(server + "/api/v1/health", timeout=10).json()["status"] == "ok"
    assert requests.get(server + "/api/v1/scenarios", timeout=10).status_code == 200
    # Unversioned paths keep working.
    assert requests.get(server + "/api/health", timeout=10).status_code == 200


def test_openapi_document(server):
    doc = requests.get(server + "/api/v1/openapi.json", timeout=10).json()
    assert doc["openapi"].startswith("3.1")
    assert doc["info"]["title"]
    for path in ("/api/v1/health", "/api/v1/evaluate", "/api/v1/scenarios/{slug}"):
        assert path in doc["paths"], path
    assert "post" in doc["paths"]["/api/v1/evaluate"]


def test_openapi_is_self_consistent():
    from imperialtag.openapi import spec

    doc = spec()
    refs: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                refs.append(value) if key == "$ref" else walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(doc)
    assert refs
    for ref in refs:
        node = doc
        for part in ref.removeprefix("#/").split("/"):
            node = node[part]  # a dangling $ref raises here
    for path, operations in doc["paths"].items():
        assert path.startswith("/api/v1/"), path
        for method, operation in operations.items():
            assert method in {"get", "post", "delete"}, (path, method)
            assert operation["responses"], (path, method)
    # The documented /api/v1 paths exist as aliases of /api routes.
    for path in doc["paths"]:
        if "{" in path or path.endswith("openapi.json"):
            continue
        assert path.replace("/api/v1", "/api") in {
            "/api/health", "/api/data", "/api/scenarios", "/api/evaluate",
            "/api/suggest", "/api/derive", "/api/research/meta", "/api/runs",
            "/api/portfolio"}, path


def test_non_local_host_is_rejected(server):
    r = requests.get(server + "/api/health", timeout=10, headers={"Host": "evil.example"})
    assert r.status_code == 403


def test_ip_literal_host_is_accepted(server):
    # IP literals are allowed so a server bound to another interface stays reachable.
    r = requests.get(server + "/api/health", timeout=10,
                     headers={"Host": "192.168.1.5:8600"})
    assert r.status_code == 200
    # Attacker-controlled names (including rebinding domains) are still rejected.
    assert requests.get(server + "/api/health", timeout=10,
                        headers={"Host": "127.0.0.1.nip.io"}).status_code == 403
    assert requests.get(server + "/api/health", timeout=10).status_code == 200


def test_unread_post_body_keeps_the_connection_usable(server):
    # An unread body on a 404 would be parsed as the next request line on keep-alive.
    session = requests.Session()
    try:
        r = session.post(server + "/api/not-a-route", json={"junk": "x" * 64}, timeout=10)
        assert r.status_code == 404
        health = session.get(server + "/api/health", timeout=10)
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
    finally:
        session.close()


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


def test_evaluate_async_job(server):
    import time

    r = requests.post(server + "/api/evaluate", timeout=120,
                      json={"scenario": "sl11", "async": True})
    assert r.status_code == 202
    job = r.json()["job"]
    assert job["status"] in ("running", "done")
    deadline = time.monotonic() + 120
    while job["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.1)
        job = requests.get(server + f"/api/jobs/{job['id']}", timeout=10).json()
    assert job["status"] == "done"
    assert job["result"]["kpis"]["bcr"] > 0
    # The background result matches the synchronous run.
    sync = requests.get(server + "/api/scenario/sl11", timeout=120).json()["result"]
    assert job["result"]["kpis"]["bcr"] == sync["kpis"]["bcr"]


def test_unknown_job_is_404(server):
    assert requests.get(server + "/api/jobs/does-not-exist", timeout=10).status_code == 404


def test_portfolio_comparison(server):
    r = requests.get(server + "/api/portfolio", timeout=300,
                     params={"scenarios": "wlo,sl11", "budget": 5000})
    assert r.status_code == 200
    payload = r.json()
    assert [option["id"] for option in payload["options"]] == ["wlo", "sl11"]
    assert payload["comparison"]["ranking"]
    assert payload["summary"]["count"] == 2
    assert payload["summary"]["package"]["budget_m"] == 5000
    assert payload["staged"]["recommended"] in ("wlo", "sl11")


def test_portfolio_requires_scenarios(server):
    assert requests.get(server + "/api/portfolio", timeout=10).status_code == 400
    assert requests.get(server + "/api/portfolio?budget=abc&scenarios=wlo",
                        timeout=10).status_code == 400


def test_saved_runs_round_trip(server):
    saved = requests.post(server + "/api/runs", timeout=300,
                          json={"scenario": "sl11", "overrides": {"capex_m": 500},
                                "name": "Costly option"}).json()
    assert saved["name"] == "Costly option"
    listed = requests.get(server + "/api/runs", params={"scenario": "sl11"},
                          timeout=30).json()["runs"]
    assert any(run["id"] == saved["id"] for run in listed)
    loaded = requests.get(server + f"/api/runs/sl11/{saved['id']}", timeout=30).json()
    assert loaded["result"]["kpis"]["bcr"] == saved["kpis"]["bcr"]
    assert requests.delete(server + f"/api/runs/sl11/{saved['id']}",
                           timeout=30).json() == {"deleted": saved["id"]}
    assert requests.get(server + f"/api/runs/sl11/{saved['id']}",
                        timeout=10).status_code == 404


def test_run_ids_reject_traversal(server):
    assert requests.get(server + "/api/runs/sl11/..%2Fconfig",
                        timeout=10).status_code == 400


def test_json_safe_replaces_non_finite_numbers():
    from imperialtag.http_common import json_safe

    payload = {"bcr": float("inf"), "rows": [{"x": float("nan")}, 1.5, "ok"],
               "nested": (float("-inf"),)}
    assert json_safe(payload) == {"bcr": None, "rows": [{"x": None}, 1.5, "ok"],
                                  "nested": [None]}
    assert json_safe(2) == 2 and json_safe("text") == "text" and json_safe(None) is None


def test_security_headers_present(server):
    for path in ("/", "/api/scenarios"):
        r = requests.get(server + path, timeout=10)
        assert r.headers["X-Content-Type-Options"] == "nosniff"
        assert r.headers["X-Frame-Options"] == "DENY"
        assert r.headers["Referrer-Policy"] == "no-referrer"


def test_static_traversal_blocked(server):
    # Encoded, because requests normalises a literal "/static/../config.py" away.
    r = requests.get(server + "/static/..%2Fconfig.py", timeout=10)
    assert r.status_code == 404


def test_tile_route_serves_png(server, no_tile_download):
    from imperialtag.data_pipeline import TILE_BBOX, tiles_for_bbox

    x, y = tiles_for_bbox(TILE_BBOX, 10)[0]
    r = requests.get(server + f"/tiles/10/{x}/{y}.png", timeout=30)
    assert r.status_code == 200
    assert r.headers["Content-Type"] == "image/png"
    assert r.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_tile_route_fallback_and_invalid(server, no_tile_download):
    from imperialtag.data_pipeline import TILE_BBOX, tile_path, tiles_for_bbox

    x, y = tiles_for_bbox(TILE_BBOX, 11)[0]
    r = requests.get(server + f"/tiles/11/{x}/{y}.png", timeout=30)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    # A valid but uncached tile is served from memory, never written on a GET.
    uncached = tile_path(19, 0, 0)
    r = requests.get(server + "/tiles/19/0/0.png", timeout=30)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert not uncached.exists()
    bad = requests.get(server + "/tiles/10/99999/0.png", timeout=10)
    assert bad.status_code == 404


def test_export_zip(server):
    r = requests.get(server + "/api/export/wlo", timeout=180)
    assert r.status_code == 200
    assert r.headers["Content-Type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
    assert any(n.endswith("report.html") for n in names)
    assert any(n.endswith("ast.json") for n in names)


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
                   "result.future_mobility", "result.stakeholders", "result.five_cases",
                   "study_area"]:
        assert marker in js, marker


def test_frontend_surfaces_the_v24_blocks(server):
    js = requests.get(server + "/static/app.js", timeout=10).text
    for marker in ("vfmCard(result.vfm)", "carbonCard(result.carbon)",
                   "placeBasedCard(advanced.place_based)", "evaluationCard("):
        assert marker in js, marker


def test_workspace_research_tab_uses_the_research_api(server):
    html = requests.get(server + "/", timeout=10).text
    for marker in ('data-tab="research"', 'id="panel-research"',
                   'id="research-main"', 'id="research-lab-btn"', 'href="/research"'):
        assert marker in html, marker
    meta = requests.get(server + "/api/research/meta", timeout=10).json()
    assert len(meta["dimensions"]) == 6
    for tool in ("sifting", "switching", "abm", "bid-rent", "flyvbjerg"):
        r = requests.get(server + f"/api/research/{tool}", params={"scenario": "wlo"},
                         timeout=120)
        assert r.status_code == 200, tool
        assert isinstance(r.json(), dict) and r.json(), tool


def test_cross_site_get_side_effects_are_rejected(server):
    headers = {"Sec-Fetch-Site": "cross-site"}
    assert requests.get(server + "/api/export/wlo", headers=headers,
                        timeout=10).status_code == 403
    assert requests.get(server + "/tiles/10/487/292.png", headers=headers,
                        timeout=10).status_code == 403
    # Routes without side effects are unaffected.
    assert requests.get(server + "/api/health", headers=headers, timeout=10).status_code == 200


def test_run_cache_is_bounded_by_bytes_and_pins_the_base():
    from imperialtag import web

    web._CACHE.clear()
    base = web._cache_key("wlo", {})
    try:
        web._CACHE[base] = ({"base": True}, 1_000_000)
        for i in range(web._CACHE_MAX_ENTRIES):
            web._CACHE[f'wlo:1:{{"i": {i}}}'] = ({"x": i}, 10_000_000)
        web._store("wlo", {"capex_m": 1}, {"new": True})
        assert sum(size for _, size in web._CACHE.values()) <= web._CACHE_MAX_BYTES
        assert base in web._CACHE
    finally:
        web._CACHE.clear()

def test_writes_allowed_is_loopback_only():
    from imperialtag.http_common import is_loopback_address, writes_allowed

    assert is_loopback_address("127.0.0.1") and is_loopback_address("::1")
    assert not is_loopback_address("192.168.1.5") and not is_loopback_address("nan")
    assert writes_allowed("127.0.0.1")
    assert not writes_allowed("192.168.1.5")
    assert writes_allowed("192.168.1.5", allow_remote=True)

class _StubHandler:
    def __init__(self, headers, body=b""):
        self.headers = headers
        self.rfile = io.BytesIO(body)
        self.close_connection = False


def test_discard_body_closes_on_chunked():
    handler = _StubHandler({"Transfer-Encoding": "chunked"}, b"0\r\n\r\n")
    discard_body(handler)
    assert handler.close_connection


def test_discard_body_closes_on_bad_length():
    handler = _StubHandler({"Content-Length": "not-a-number"})
    discard_body(handler)
    assert handler.close_connection


def test_discard_body_closes_on_oversize():
    handler = _StubHandler({"Content-Length": "10"}, b"x" * 10)
    discard_body(handler, limit=5)
    assert handler.close_connection


def test_discard_body_reads_a_normal_body():
    handler = _StubHandler({"Content-Length": "4"}, b"abcd")
    discard_body(handler)
    assert handler.rfile.read() == b""
    assert not handler.close_connection

def test_finished_jobs_are_pruned():
    from imperialtag import web

    saved = dict(web._JOBS)
    try:
        web._JOBS.clear()
        for i in range(8):
            web._JOBS[f"job-{i}"] = {"id": f"job-{i}", "status": "done"}
        web._JOBS["running"] = {"id": "running", "status": "running"}
        with web._JOBS_LOCK:
            web._prune_jobs()
        assert len(web._JOBS) == web._JOBS_KEEP_DONE + 1
        assert "running" in web._JOBS       # running jobs are never pruned
        assert "job-7" in web._JOBS         # the newest finished job is kept
        assert "job-0" not in web._JOBS
    finally:
        web._JOBS.clear()
        web._JOBS.update(saved)
