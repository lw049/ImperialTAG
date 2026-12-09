import json
import threading
from http.server import ThreadingHTTPServer

import pytest
import requests

from imperialtag.cli import main as app_main
from imperialtag.research_cli import main
from imperialtag.research_web import (Handler, api_abm, api_bid_rent,
                                      api_governance, meta)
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


def test_http_post_routes(server):
    r = requests.post(server + "/api/research/governance",
                      json={"transport_mode": "rail"}, timeout=10)
    assert r.status_code == 200
    assert r.json()["profile"]["ranking"][0] == "trip_distribution"

    r = requests.post(server + "/api/research/abm",
                      json={"policy": {"agent": ["*"]}}, timeout=10)
    assert r.status_code == 200
    assert r.json()["matrix"]["scores"]["agent"] == pytest.approx(10.0)


def test_http_bad_requests(server):
    r = requests.post(server + "/api/research/abm", data="{bad json",
                      headers={"Content-Type": "application/json"}, timeout=10)
    assert r.status_code == 400
    assert requests.post(server + "/api/research/unknown", json={},
                         timeout=10).status_code == 404
    assert requests.get(server + "/api/unknown", timeout=10).status_code == 404


def test_http_static_traversal_blocked(server):
    r = requests.get(server + "/static/../config.py", timeout=10)
    assert r.status_code == 404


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
