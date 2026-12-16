"""Tests for the reusable export bundle (exports.py)."""

import csv
import io
import json
import zipfile
from html.parser import HTMLParser

from imperialtag import exports

VOID_TAGS = {"meta", "link", "br", "hr", "img", "input"}


class _Balance(HTMLParser):
    """Collect unmatched start/end tags so the document can be checked."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.errors: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        else:
            self.errors.append(tag)


def _result() -> dict:
    return {
        "meta": {"name": "Test scheme", "slug": "test",
                 "description": "A synthetic appraisal for export tests.",
                 "generated_at": "2026-01-02T03:04:05+00:00"},
        "kpis": {"bcr": 1.5, "npv_m": 12.0, "vfm_rating": "Medium"},
        "ast": {"caption": "AST",
                "columns": ["Impact area", "Assessment", "Monetised (£m PV)",
                            "Direction", "Scale"],
                "rows": [["Economy", "Benefits <b>& more</b>", "£1.0m",
                          "Beneficial", "Slight"]]},
        "tee": {"caption": "TEE",
                "columns": ["Line item", "Business", "Commuter", "Leisure", "Total"],
                "rows": [{"line_item": "User benefits", "business": 1.0,
                          "commuter": 2.0, "leisure": 0.5, "total": 3.5}],
                "total": {"business": 1.0, "commuter": 2.0, "leisure": 0.5,
                          "total": 3.5}},
        "public_accounts": {
            "caption": "Public Accounts",
            "columns": ["Account", "Capex", "Opex", "Fare revenue", "Grant", "Total"],
            "rows": [{"account": "Central Government", "capex": -5.0, "opex": -1.0,
                      "fare_revenue": 2.0, "grant": 0.0, "total": -4.0}],
            "total": {"capex": -5.0, "opex": -1.0, "fare_revenue": 2.0,
                      "grant": 0.0, "total": -4.0}},
        "amcb": {"caption": "AMCB",
                 "rows": [{"category": "Business user benefits", "type": "Benefit",
                           "value_m": 4.0},
                          {"category": "Capital costs", "type": "Cost",
                           "value_m": -2.0}],
                 "benefits_m": 4.0, "costs_m": 2.0, "npv_m": 2.0, "bcr": 2.0},
        "sdi": {"groups": ["Group A", "Group B"],
                "impacts": ["Accessibility", "Affordability"],
                "matrix": [[1, -1], [2, 0]]},
        "vfm": {"framework": "2024", "initial_bcr": 1.5, "adjusted_bcr": None,
                "indicative_bcr": None, "level_used": "initial", "category": "Medium",
                "presentation": {"single_bcr": 1.5, "note": "Note text."}},
        "tables": {"annual": [{"year": 1, "discount_factor": 0.97,
                               "user_benefit_m": 1.0},
                              {"year": 2, "discount_factor": 0.94,
                               "user_benefit_m": 0.9}]},
        "carbon": {"enabled": True, "price_base": 2026, "net_tonnes": -10.5,
                   "pv_m": {"central": 0.8, "low": 0.3, "high": 1.4},
                   "notes": ["first note", "second note"]},
        "report_markdown": ("# Test scheme\n\nSome **bold** text & "
                            "<script>alert('x')</script>.\n\n"
                            "| a | b |\n| --- | --- |\n| 1 | 2 |\n"),
        "_run": {"secret": "internal"},
        "nested": {"_hidden": 1, "visible": {"_also_hidden": 2, "kept": 3}},
    }


def _rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text)))


def _balanced(document: str) -> bool:
    checker = _Balance()
    checker.feed(document)
    checker.close()
    return not checker.errors and not checker.stack


# -- csv_bundle ---------------------------------------------------------------
def test_csv_table_names():
    assert list(exports.csv_bundle(_result())) == [
        "ast", "tee", "public_accounts", "amcb", "sdi", "annual", "carbon", "vfm"]


def test_csv_header_rows():
    tables = exports.csv_bundle(_result())
    ast = _rows(tables["ast"])
    assert ast[0] == _result()["ast"]["columns"]
    assert ast[1][0] == "Economy"

    assert _rows(tables["tee"])[0] == ["line_item", "business", "commuter",
                                      "leisure", "total"]
    assert _rows(tables["public_accounts"])[0] == ["account", "capex", "opex",
                                                  "fare_revenue", "grant", "total"]
    assert _rows(tables["amcb"])[0] == ["category", "type", "value_m"]
    sdi = _rows(tables["sdi"])
    assert sdi[0] == ["group", "Accessibility", "Affordability"]
    assert sdi[1] == ["Group A", "1", "-1"]
    assert _rows(tables["annual"])[0] == ["year", "discount_factor", "user_benefit_m"]
    carbon = _rows(tables["carbon"])
    assert carbon[0] == ["metric", "value"]
    assert ["pv_m.central", "0.8"] in carbon
    assert ["notes", "first note; second note"] in carbon
    vfm = _rows(tables["vfm"])
    assert ["presentation.single_bcr", "1.5"] in vfm
    assert ["category", "Medium"] in vfm


def test_csv_uses_lf_endings():
    for text in exports.csv_bundle(_result()).values():
        assert "\r\n" not in text
        assert text.endswith("\n")


def test_csv_skips_missing_blocks():
    assert exports.csv_bundle({"meta": {"name": "Empty"}}) == {}
    empty_ast = {"ast": {"columns": ["a"], "rows": []},
                 "tee": {"rows": []}, "sdi": {"matrix": []}}
    assert exports.csv_bundle(empty_ast) == {}


# -- json_export --------------------------------------------------------------
def test_json_drops_internal_and_report_keys():
    data = json.loads(exports.json_export(_result()))
    assert "report_markdown" not in data
    assert "_run" not in data
    assert "_hidden" not in data["nested"]
    assert "_also_hidden" not in data["nested"]["visible"]
    assert data["nested"]["visible"]["kept"] == 3
    assert data["meta"]["generated_at"] == "2026-01-02T03:04:05+00:00"


def test_json_custom_drop_and_stable_order():
    text = exports.json_export(_result(), drop=("report_markdown", "meta"))
    data = json.loads(text)
    assert "meta" not in data
    assert text.startswith('{\n  "amcb"')  # sort_keys
    assert text == exports.json_export(_result(), drop=("report_markdown", "meta"))
    assert text.endswith("\n")


# -- html_export --------------------------------------------------------------
def test_html_well_formed_and_escaped():
    document = exports.html_export(_result())
    assert document.startswith("<!doctype html>")
    assert '<html lang="en">' in document
    assert '<meta charset="utf-8">' in document
    assert "<title>Test scheme - ImperialTAG export</title>" in document
    assert document.rstrip().endswith("</html>")
    assert _balanced(document)
    # Content is escaped, never injected raw.
    assert "<script>" not in document
    assert "&lt;script&gt;" in document
    assert "&lt;b&gt;&amp; more&lt;/b&gt;" in document
    # One HTML table per CSV table plus the KPI list.
    tables_section = document.split('<section aria-labelledby="tables">')[1].split(
        "</section>")[0]
    assert tables_section.count("<table>") == len(exports.csv_bundle(_result()))
    assert "<dl>" in document
    for title in ("Appraisal Summary Table", "Carbon summary",
                  "Value for Money levels"):
        assert f"<caption>{title}</caption>" in document


def test_html_minimal_result_still_valid():
    document = exports.html_export({"meta": {"name": "Bare"}})
    assert _balanced(document)
    assert "<table>" not in document
    assert "<h1>Bare</h1>" in document


# -- zip_bundle ---------------------------------------------------------------
def test_zip_members_and_round_trip(tmp_path):
    result = _result()
    path = exports.zip_bundle(result, tmp_path / "bundle.zip")
    assert path == tmp_path / "bundle.zip"
    assert path.is_file()
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        assert names == exports.export_manifest(result)["files"]
        assert json.loads(archive.read("result.json")) == json.loads(
            exports.json_export(result))
        assert archive.read("report.md").decode("utf-8") == result["report_markdown"]
        assert archive.read("report.html").decode("utf-8") == exports.html_export(result)
        assert archive.read("ast.csv").decode("utf-8") == exports.csv_bundle(result)["ast"]


def test_zip_extra_members(tmp_path):
    path = exports.zip_bundle(_result(), tmp_path / "out" / "bundle.zip",
                              extra={"chart.svg": b"<svg/>", "note.txt": b"hi"})
    with zipfile.ZipFile(path) as archive:
        assert archive.read("chart.svg") == b"<svg/>"
        assert archive.read("note.txt") == b"hi"


def test_zip_is_deterministic(tmp_path):
    first = exports.zip_bundle(_result(), tmp_path / "a.zip").read_bytes()
    second = exports.zip_bundle(_result(), tmp_path / "b.zip").read_bytes()
    assert first == second


def test_zip_skips_missing_blocks(tmp_path):
    result = {"meta": {"name": "Empty"}, "kpis": {"bcr": 1.0}}
    path = exports.zip_bundle(result, tmp_path / "empty.zip")
    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == ["result.json", "report.md", "report.html"]
        assert archive.read("report.md") == b""


# -- export_manifest ----------------------------------------------------------
def test_export_manifest():
    manifest = exports.export_manifest(_result())
    assert manifest["tables"] == list(exports.csv_bundle(_result()))
    assert manifest["files"][:3] == ["result.json", "report.md", "report.html"]
    assert "carbon.csv" in manifest["files"]
    assert manifest["generated_at"] == "2026-01-02T03:04:05+00:00"
    assert manifest["format_version"] == 1
    assert exports.export_manifest({"meta": {}})["files"] == [
        "result.json", "report.md", "report.html"]


# -- determinism --------------------------------------------------------------
def test_deterministic_across_calls():
    result = _result()
    assert exports.csv_bundle(result) == exports.csv_bundle(_result())
    assert exports.json_export(result) == exports.json_export(_result())
    assert exports.html_export(result) == exports.html_export(_result())
    assert exports.export_manifest(result) == exports.export_manifest(_result())


def test_export_cli_writes_a_bundle(tmp_path, toy_scenario):
    from imperialtag.cli import main

    scenario_path = tmp_path / "toy.json"
    scenario_path.write_text(json.dumps(toy_scenario), encoding="utf-8")
    out = tmp_path / "bundle.zip"
    assert main(["export", "--scenario", str(scenario_path), "--out", str(out)]) == 0
    assert out.exists()
    with zipfile.ZipFile(out) as archive:
        assert "result.json" in archive.namelist()
