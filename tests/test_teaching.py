"""Teaching layer: lesson registry, evidence extraction and the local API."""

import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
import requests

from imperialtag import teaching
from imperialtag.web import Handler


def test_catalogue_has_eight_topics_and_three_levels():
    cat = teaching.catalogue()
    assert [level["id"] for level in cat["levels"]] == [
        "foundation", "practitioner", "maths"]
    assert len(cat["topics"]) == 8
    assert len({topic["id"] for topic in cat["topics"]}) == 8
    assert [topic["gap"] for topic in cat["topics"]] == [f"G{i}" for i in range(1, 9)]


def test_every_topic_has_every_level_and_formulas():
    for topic in teaching.TOPICS:
        assert set(topic["levels"]) == {"foundation", "practitioner", "maths"}
        assert topic["formulas"]
        assert topic["question"]


def test_lesson_reads_nested_evidence_by_path():
    result = {"tables": {"mode_share": {"scheme": {"rail": 0.4}}},
              "kpis": {"cycle_share_scheme": 0.03}}
    row = teaching.lesson("choice-set", "foundation", result=result)
    by_path = {item["path"]: item for item in row["evidence"]}
    assert by_path["tables.mode_share.scheme"]["value"] == {"rail": 0.4}
    assert by_path["kpis.cycle_share_scheme"]["available"] is True
    assert by_path["kpis.cycle_km_change_daily"]["available"] is False


def test_lesson_filters_the_trace_to_the_topic():
    trace = {
        "origin": {"id": "a", "name": "A"}, "destination": {"id": "b", "name": "B"},
        "purpose": "commute", "summary": {"pv_m": 1.5},
        "steps": [
            {"n": 2, "id": "generalised_cost", "title": "GC", "formula": "f",
             "result": "r", "units": "GBP"},
            {"n": 3, "id": "nests", "title": "Nests", "formula": "f",
             "result": "r", "units": "utils"},
            {"n": 5, "id": "welfare", "title": "Welfare", "formula": "f",
             "result": "r", "units": "GBP"},
        ],
    }
    row = teaching.lesson("choice-set", "maths", result={}, trace=trace)
    assert [step["id"] for step in row["maths"]] == ["generalised_cost", "nests"]
    assert row["trace"]["available"] is True
    assert row["trace"]["summary"] == {"pv_m": 1.5}


def test_lesson_without_a_trace_is_still_valid():
    row = teaching.lesson("assignment", "foundation", result={})
    assert row["maths"] == []
    assert row["trace"]["available"] is False
    assert all(not item["available"] for item in row["evidence"])


def test_unknown_topic_or_level_raises():
    with pytest.raises(ValueError):
        teaching.lesson("nope")
    with pytest.raises(ValueError):
        teaching.lesson("nests", "expert")


def test_frontend_exposes_the_teaching_tab():
    root = Path(__file__).resolve().parents[1]
    html = (root / "src" / "imperialtag" / "static" / "index.html").read_text(encoding="utf-8")
    js = (root / "src" / "imperialtag" / "static" / "app.js").read_text(encoding="utf-8")
    for marker in ('data-tab="teaching"', 'id="panel-teaching"', 'id="tab-teaching"'):
        assert marker in html, marker
    for marker in ("data-teach-level", "data-teach-topic", "renderTeaching", "Show the Maths"):
        assert marker in js, marker


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.verbose = False
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_api_catalogue_and_lesson(server):
    r = requests.get(server + "/api/teaching", timeout=10)
    assert r.status_code == 200
    assert len(r.json()["topics"]) == 8

    r = requests.get(server + "/api/teaching/nests",
                     params={"scenario": "sl11", "level": "maths"}, timeout=120)
    assert r.status_code == 200
    payload = r.json()
    assert payload["topic"]["id"] == "nests"
    assert payload["level"]["id"] == "maths"
    assert payload["evidence"]
    assert payload["maths"]


def test_api_teaching_requires_a_scenario_and_known_topic(server):
    assert requests.get(server + "/api/teaching/nests", timeout=10).status_code == 400
    r = requests.get(server + "/api/teaching/unknown",
                     params={"scenario": "sl11"}, timeout=120)
    assert r.status_code == 404
