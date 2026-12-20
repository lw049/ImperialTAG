"""Teaching layer: lesson registry, evidence extraction and the local API."""

import json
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


def test_buckets_reference_real_topics_and_scenarios():
    from imperialtag.config import resolve_scenario_path

    root = Path(__file__).resolve().parents[1]
    slugs = {json.loads(path.read_text(encoding="utf-8"))["slug"]
             for path in (root / "scenarios").rglob("*.json")}
    topic_ids = {topic["id"] for topic in teaching.TOPICS}
    ids = [bucket["id"] for bucket in teaching.BUCKETS]
    assert len(ids) == len(set(ids))
    for bucket in teaching.BUCKETS:
        assert set(bucket["topics"]) <= topic_ids, bucket["id"]
        assert set(bucket["examples"]) <= slugs, bucket["id"]
        for slug in bucket["examples"]:  # every example must be runnable by slug
            assert resolve_scenario_path(slug).exists(), slug
    assert resolve_scenario_path("wlo").parent == root / "scenarios"  # top level first
    assert [bucket["id"] for bucket in teaching.catalogue()["buckets"]] == ids


def test_frontend_renders_scheme_buckets():
    app = (Path(__file__).resolve().parents[1]
           / "src" / "imperialtag" / "static" / "app.js").read_text(encoding="utf-8")
    assert "function teachBuckets(" in app
    assert "catalogue?.buckets" in app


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


def test_every_topic_registers_three_valid_checkpoints():
    for topic in teaching.TOPICS:
        checkpoints = teaching.CHECKPOINTS[topic["id"]]
        assert len(checkpoints) == 3, topic["id"]
        for checkpoint in checkpoints:
            assert checkpoint["prompt"]
            assert len(checkpoint["options"]) >= 3
            assert 0 <= checkpoint["answer"] < len(checkpoint["options"])
            assert checkpoint["explanation"]


def test_checkpoint_answer_positions_are_mixed():
    positions = {cp["answer"] for rows in teaching.CHECKPOINTS.values() for cp in rows}
    assert positions == {0, 1, 2}


def test_glossary_has_twenty_unique_terms():
    terms = [row["term"] for row in teaching.GLOSSARY]
    assert len(terms) >= 20
    assert len(set(terms)) == len(terms)
    assert all(row["definition"] for row in teaching.GLOSSARY)


def test_catalogue_publishes_the_glossary():
    cat = teaching.catalogue()
    assert len(cat["glossary"]) == len(teaching.GLOSSARY)
    assert cat["glossary"][0]["term"]


def test_lesson_payload_carries_checkpoints_navigation_and_maths_blocks():
    row = teaching.lesson("nests", "maths", result={})
    assert [cp["prompt"] for cp in row["checkpoints"]] == [
        cp["prompt"] for cp in teaching.CHECKPOINTS["nests"]]
    assert row["previous_topic"] == "choice-set"
    assert row["next_topic"] == "demand"
    assert row["next_topics"] == ["demand", "assignment"]
    assert row["maths_blocks"]
    for block in row["maths_blocks"]:
        assert block["id"] and block["title"] and block["formula"]
        assert block["rows"]
        for maths_row in block["rows"]:
            assert maths_row["path"] and maths_row["format"]
            assert maths_row["available"] is False


def test_lesson_navigation_wraps_around_the_registry():
    assert teaching.lesson("choice-set", result={})["previous_topic"] == "appraisal"
    assert teaching.lesson("appraisal", result={})["next_topic"] == "choice-set"


def test_every_topic_registers_well_formed_maths_blocks():
    topics = {topic["id"] for topic in teaching.TOPICS}
    assert set(teaching.MATHS_BLOCKS) == topics
    assert set(teaching.CHECKPOINTS) == topics
    for blocks in teaching.MATHS_BLOCKS.values():
        assert blocks
        for block in blocks:
            assert block["id"] and block["title"] and block["formula"]
            for label, path, fmt in block["rows"]:
                assert label and fmt
                assert "." in path


def test_maths_rows_resolve_live_values_by_path():
    result = {
        "assignment": {"ue": {"gap": 0.002}, "dial": {"theta": 1.5},
                       "price_of_anarchy": {"poa": 1.08}},
        "junction": {"timing": {"cycle_s": 90.0}},
        "safety": {"before_after": {"eb_weight": 0.4}},
        "validation": {"counts": {"count_passing": 3}},
        "cv": {"cv_m_pv": 12.5},
        "advanced": {"nested_logit": {"mu": 0.45}},
        "tables": {"mode_share": {"base": {"rail": 0.4}}},
    }
    expected = {
        "assignment": ("assignment.ue.gap", 0.002),
        "junction": ("junction.timing.cycle_s", 90.0),
        "safety": ("safety.before_after.eb_weight", 0.4),
        "validation": ("validation.counts.count_passing", 3),
        "appraisal": ("cv.cv_m_pv", 12.5),
        "nests": ("advanced.nested_logit.mu", 0.45),
        "choice-set": ("tables.mode_share.base", {"rail": 0.4}),
    }
    for topic_id, (path, value) in expected.items():
        row = teaching.lesson(topic_id, "maths", result=result)
        values = {item["path"]: item for block in row["maths_blocks"] for item in block["rows"]}
        assert values[path]["available"] is True, topic_id
        assert values[path]["value"] == value, topic_id


def test_frontend_exposes_the_learning_features():
    root = Path(__file__).resolve().parents[1]
    js = (root / "src" / "imperialtag" / "static" / "app.js").read_text(encoding="utf-8")
    css = (root / "src" / "imperialtag" / "static" / "styles.css").read_text(encoding="utf-8")
    for marker in ("TEACH_PROGRESS_KEY", "localStorage", "data-teach-check",
                   "teachCheckpoints", "teachGlossary", "teachMathsBlocks",
                   "gapSparkline", "curriculumStochasticAssignment",
                   "previous_topic", "next_topic"):
        assert marker in js, marker
    for marker in (".spark-figure", ".teach-checkpoint", ".teach-progress", ".teach-nav"):
        assert marker in css, marker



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
