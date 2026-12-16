import json
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

from imperialtag.cli import main as app_main
from imperialtag.research_cli import main
from imperialtag.research_web import (Handler, api_abm, api_bid_rent,
                                      api_cycling, api_governance, api_junction,
                                      api_observations, api_safety,
                                      api_validation, meta)
from imperialtag.web import Handler as AppHandler


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def test_cli_abm_json(capsys):
    assert main(["abm", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["matrix"]["scores"]["agent"] > 1.0
    assert payload["tour"]["saved_g"]["nox"] > 0
    assert payload["legs"][0]["purpose"] == "work"


def test_cli_bid_rent_json(capsys):
    assert main(["bid-rent", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["converged"] is True
    assert set(payload["rents"]) == {"city-centre", "inner-suburb", "outer-suburb"}


def test_cli_governance_json(capsys):
    assert main(["governance", "--mode", "road", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["profile"]["ranking"][0] == "trip_generation"
    assert payload["matrix"]["financial"]["items"] == ["pa"]


def test_cli_governance_gap_output(capsys):
    assert main(["governance", "--available", "east", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["gaps"]["strategic"]["complete"] is False
    assert "oar" in payload["gaps"]["strategic"]["missing"]["stage_1"]


def test_cli_validation_json(capsys):
    assert main(["validation", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["counts"]["count"] == 4
    assert payload["bus_delay"]["periods"]["peak"]["forecast"] == 3.0
    # The demo has one over-capacity link, so the combined report fails.
    assert payload["passed"] is False


def test_cli_junction_json(capsys):
    assert main(["junction", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["timing"]["cycle_s"] > 0
    assert set(payload["simulation"]["approaches"]) == {"kw_n", "kw_s", "fish_e"}
    assert payload["bus"]["average_bus_delay_s"] > 0
    assert payload["crossing"]["crossings"]
    assert payload["conflicts"]["ranked"]
    assert payload["conflicts"]["loading_conflicts"]  # kw_n/kw_s share a stage


def test_cli_junction_writes_sumo_documents(tmp_path, capsys):
    assert main(["junction", "--sumo-dir", str(tmp_path), "--json"]) == 0
    for suffix in (".nod.xml", ".edg.xml", ".con.xml", ".tll.xml", ".rou.xml",
                   ".netccfg", ".sumocfg"):
        assert (tmp_path / f"junction{suffix}").is_file(), suffix
    payload = json.loads(capsys.readouterr().out)
    assert payload["timing"]["cycle_s"] > 0


def test_cli_junction_writes_vissim_documents(tmp_path, capsys):
    assert main(["junction", "--vissim-dir", str(tmp_path), "--json"]) == 0
    for suffix in (".xml", ".demand.csv", "_vissim_com.py"):
        assert (tmp_path / f"junction{suffix}").is_file(), suffix
    payload = json.loads(capsys.readouterr().out)
    assert payload["timing"]["cycle_s"] > 0


def test_cli_safety_json(capsys):
    assert main(["safety", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["before_after"]["index_of_effectiveness"] < 1.0
    assert payload["near_misses"]["near_miss_per_collision"] == 2.0
    assert payload["near_miss_before_after"]["rate_ratio"] < 1.0
    assert payload["casualty_risk"]["groups"]["cyclist"]["ksi"] == 2
    assert payload["stats19"]["severity"] == "serious"


def test_cli_invalid_policy_returns_2(capsys):
    assert main(["abm", "--policy", '{"agent": ["nope"]}']) == 2
    assert "error" in capsys.readouterr().err


def test_main_cli_research_passthrough(capsys):
    assert app_main(["research", "abm", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tour"]["saved_g"]["nox"] > 0

    assert app_main(["research", "governance", "--mode", "road", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["profile"]["ranking"][0] == "trip_generation"


# ---------------------------------------------------------------------------
# API functions
# ---------------------------------------------------------------------------
def test_meta_exposes_all_modules():
    m = meta()
    assert len(m["dimensions"]) == 6
    assert {"rail", "road"} <= set(m["failure_modes"])
    assert len(m["governance_items"]) == 15
    assert m["five_cases"] == ["strategic", "economic", "managerial",
                               "financial", "commercial"]


def test_api_abm_tour_emissions():
    legs = [{"purpose": "work", "start_min": 540, "end_min": 1020, "distance_km": 8},
            {"purpose": "shopping", "start_min": 1040, "end_min": 1060, "distance_km": 3},
            {"purpose": "home", "start_min": 1080, "end_min": 1110, "distance_km": 5}]
    payload = api_abm({"policy": {"agent": ["*"]}, "legs": legs})
    assert payload["matrix"]["scores"]["agent"] == pytest.approx(10.0)
    assert payload["tour"]["chained"]["totals_g"]["nox"] < \
        payload["tour"]["independent"]["totals_g"]["nox"]
    assert len(payload["legs"]) == 3


def test_api_bid_rent_clears():
    payload = api_bid_rent({
        "zones": [
            {"id": "a", "accessibility": 2, "supply": 10},
            {"id": "b", "accessibility": 6, "supply": 10},
        ],
        "bidders": [{"id": "hh", "wtp_base": 10, "wtp_access": 4, "demand": 18}],
    })
    assert payload["converged"] is True
    assert payload["rents"]["b"] > payload["rents"]["a"]
    assert "exogenous" in payload


def test_api_bid_rent_rejects_empty():
    with pytest.raises(ValueError):
        api_bid_rent({"zones": [], "bidders": []})


def test_api_governance():
    payload = api_governance({"transport_mode": "rail",
                              "available": ["east", "oar"]})
    assert payload["profile"]["ranking"][0] == "trip_distribution"
    assert payload["matrix"]["managerial"]["by_stage"]["statutory"]
    assert payload["gaps"]["strategic"]["complete"] is False
    assert payload["gaps"]["strategic"]["missing"]["stage_2"] == ["sdi"]
    assert payload["gaps"]["strategic"]["missing"]["statutory"] == ["carbon_tool"]
    assert payload["gaps"]["economic"]["complete"] is False


def test_api_validation_combines_checks():
    payload = api_validation({
        "counts": {"modelled": [100, 200], "observed": [100, 200]},
        "bus_delay": {"modelled_min": {"peak": 3.0, "off_peak": 2.0}},
        "capacities": {"flows": [500], "capacities": [1000]},
    })
    assert payload["counts"]["passed"] is True
    assert payload["bus_delay"]["passed"] is True
    assert payload["capacities"]["overloaded"] == []
    assert payload["tfl_bus_delay_forecast_min"] == {"peak": 3.0, "off_peak": 2.0}
    assert payload["passed"] is True


def test_api_junction_returns_full_analysis():
    payload = api_junction({
        "id": "j",
        "approaches": [
            {"id": "n", "flow_vph": 500, "saturation_vph": 1800, "lanes": 2,
             "bus_share": 0.1, "pedestrian_crossing_m": 10,
             "conflicting_with": ["s"]},
            {"id": "s", "flow_vph": 400, "saturation_vph": 1800, "lanes": 2,
             "pedestrian_crossing_m": 10, "conflicting_with": ["n"]},
        ],
        "stages": [{"id": "ns", "movements": ["n", "s"]}],
    })
    assert payload["timing"]["green_by_stage"]["ns"] > 0
    assert payload["simulation"]["junction_los"] in "ABCDEF"
    assert payload["bus"]["average_bus_delay_s"] > 0
    assert payload["conflicts"]["matrix"]["n"]["s"] > 0
    assert payload["conflicts"]["loading_conflicts"]


def test_api_safety_dispatches_analyses():
    payload = api_safety({
        "before_after": {"site_before": 10, "site_after": 6,
                         "comparison_before": 100, "comparison_after": 110,
                         "spf_before": 10.0, "overdispersion_k": 0.1},
        "casualties": [{"group": "cyclist", "severity": 1}],
        "exposure_by_group": {"cyclist": 1000.0},
    })
    assert payload["before_after"]["reduction_pct"] > 0
    assert payload["casualty_risk"]["groups"]["cyclist"]["ksi"] == 1


def test_api_observations_and_cycling():
    obs = api_observations({"kind": "gps", "records": [
        {"device_id": "g1", "timestamp": "2026-12-10T08:00:00Z",
         "lon": -0.1, "lat": 51.5, "speed_kmh": 12}]})
    assert obs["valid"] == 1 and obs["errors"] == []

    cyc = api_cycling({
        "zones": [{"id": "a", "lon": -0.30, "lat": 51.50},
                  {"id": "b", "lon": -0.28, "lat": 51.50}],
        "pairs": [{"origin": "a", "destination": "b", "cycle_cost": 1.0,
                   "alternative_cost": 3.0, "trips": 100}],
    })
    assert 0 < cyc["latent_trips"] < 100
    assert cyc["met_minutes"] > 0


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.verbose = False
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_http_health_and_static(server):
    r = requests.get(server + "/api/health", timeout=10)
    assert r.status_code == 200 and r.json()["status"] == "ok"

    page = requests.get(server + "/", timeout=10)
    assert page.status_code == 200
    assert "text/html" in page.headers["Content-Type"]
    assert "ImperialTAG Research" in page.text

    css = requests.get(server + "/static/research/research.css", timeout=10)
    assert css.status_code == 200
    assert "--imperial-blue" in css.text

    js = requests.get(server + "/static/research/research.js", timeout=10)
    assert js.status_code == 200
    assert "api/research/abm" in js.text


def test_http_meta(server):
    r = requests.get(server + "/api/research/meta", timeout=10)
    assert r.status_code == 200
    assert len(r.json()["dimensions"]) == 6


def test_http_serves_the_new_research_tools(server):
    page = requests.get(server + "/", timeout=10).text
    for tool in ("validation", "junction", "safety", "observations", "cycling"):
        assert f'id="panel-{tool}"' in page
        assert f'id="input-{tool}"' in page
        assert f'id="run-{tool}"' in page
    js = requests.get(server + "/static/research/research.js", timeout=10).text
    assert "runJsonTool" in js
    assert "/api/research/junction" in js
    assert "/api/research/safety" in js


def test_http_post_routes(server):
    r = requests.post(server + "/api/research/governance",
                      json={"transport_mode": "rail"}, timeout=10)
    assert r.status_code == 200
    assert r.json()["profile"]["ranking"][0] == "trip_distribution"

    r = requests.post(server + "/api/research/abm",
                      json={"policy": {"agent": ["*"]}}, timeout=10)
    assert r.status_code == 200
    assert r.json()["matrix"]["scores"]["agent"] == pytest.approx(10.0)

    r = requests.post(server + "/api/research/validation",
                      json={"counts": {"modelled": [100], "observed": [100]}},
                      timeout=10)
    assert r.status_code == 200
    assert r.json()["counts"]["passed"] is True

    r = requests.post(server + "/api/research/junction",
                      json={"id": "j",
                            "approaches": [{"id": "a", "flow_vph": 100,
                                            "saturation_vph": 1800}],
                            "stages": [{"id": "s", "movements": ["a"]}]},
                      timeout=10)
    assert r.status_code == 200
    assert r.json()["timing"]["cycle_s"] > 0


def test_http_bad_requests(server):
    r = requests.post(server + "/api/research/abm", data="{bad json",
                      headers={"Content-Type": "application/json"}, timeout=10)
    assert r.status_code == 400
    assert requests.post(server + "/api/research/unknown", json={},
                         timeout=10).status_code == 404
    assert requests.get(server + "/api/unknown", timeout=10).status_code == 404


def test_http_static_traversal_blocked(server):
    # Encoded, because clients normalise a literal "/static/../config.py" away.
    r = requests.get(server + "/static/..%2Fconfig.py", timeout=10)
    assert r.status_code == 404


def test_http_ip_literal_host_is_accepted(server):
    r = requests.get(server + "/api/health", timeout=10,
                     headers={"Host": "192.168.1.5:8600"})
    assert r.status_code == 200
    assert requests.get(server + "/api/health", timeout=10,
                        headers={"Host": "evil.example"}).status_code == 403


def test_http_unread_post_body_keeps_the_connection_usable(server):
    # An unread body on a 404 would be parsed as the next request line on keep-alive.
    session = requests.Session()
    try:
        r = session.post(server + "/api/research/not-a-route", json={"junk": 1}, timeout=10)
        assert r.status_code == 404
        health = session.get(server + "/api/health", timeout=10)
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Integration into the main ImperialTAG app
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def app_server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), AppHandler)
    httpd.verbose = False
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_app_serves_research_page_and_api(app_server):
    page = requests.get(app_server + "/research", timeout=10)
    assert page.status_code == 200
    assert "text/html" in page.headers["Content-Type"]
    assert "ImperialTAG Research" in page.text

    meta_response = requests.get(app_server + "/api/research/meta", timeout=10)
    assert meta_response.status_code == 200
    assert len(meta_response.json()["dimensions"]) == 6

    abm = requests.post(app_server + "/api/research/abm",
                        json={"policy": {"agent": ["*"]}}, timeout=10)
    assert abm.status_code == 200
    assert abm.json()["matrix"]["scores"]["agent"] == pytest.approx(10.0)

    governance = requests.post(app_server + "/api/research/governance",
                               json={"transport_mode": "rail"}, timeout=10)
    assert governance.status_code == 200
    assert governance.json()["profile"]["ranking"][0] == "trip_distribution"

    bad = requests.post(app_server + "/api/research/bid-rent",
                        json={"zones": [], "bidders": []}, timeout=10)
    assert bad.status_code == 400


def test_app_index_links_research_lab(app_server):
    page = requests.get(app_server + "/", timeout=10)
    assert page.status_code == 200
    assert 'href="/research"' in page.text


def test_research_server_rejects_chunked_bodies(server):
    def body():
        yield b'{"zones": [], "bidders": []}'

    r = requests.post(server + "/api/research/bid-rent", data=body(), timeout=10)
    assert r.status_code == 400

def test_bid_rent_payload_is_capped():
    from imperialtag.research_web import api_bid_rent

    zone = {"accessibility": 1.0, "supply": 10.0}
    bidder = {"wtp_base": 10.0, "wtp_access": 1.0, "demand": 1.0}
    with pytest.raises(ValueError, match="at most"):
        api_bid_rent({"zones": [zone] * 201, "bidders": [bidder]})
    with pytest.raises(ValueError, match="at most"):
        api_bid_rent({"zones": [zone], "bidders": [bidder] * 201})