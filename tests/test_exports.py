"""Tests for the reusable export bundle (exports.py)."""

import csv
import io
import json
import zipfile
from html.parser import HTMLParser

import pytest

from imperialtag import exports

try:  # the [deck] extra is optional
    import pptx
except ImportError:
    pptx = None

requires_pptx = pytest.mark.skipif(pptx is None, reason="python-pptx ([deck] extra) not installed")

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


# -- pptx_export --------------------------------------------------------------
def _deck_result() -> dict:
    return dict(
        _result(),
        cases={
            "strategic": {"summary": "Strategic summary text."},
            "economic": {"summary": "Economic summary text.", "bcr": 1.5},
            "commercial": {"summary": "Commercial summary text."},
            "financial": {"summary": "Financial summary text.", "capex_m": 5.0},
            "management": {"summary": "Management summary text.",
                           "risks": ["Risk one."]},
        },
        advanced={"place_based": {
            "places": [{"name": "North", "benefit_m": 2.0}],
            "summary": {"gini_per_capita_benefit": 0.21,
                        "most_benefiting_place": "North",
                        "least_benefiting_place": "South"}}})


def _slide_texts(data: bytes) -> list[str]:
    prs = pptx.Presentation(io.BytesIO(data))
    texts = []
    for slide in prs.slides:
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if shape.has_table:
                for row in shape.table.rows:
                    parts.extend(cell.text for cell in row.cells)
        texts.append("\n".join(parts))
    return texts


@requires_pptx
def test_pptx_export_is_an_editable_deck():
    data = exports.pptx_export(_deck_result())
    assert isinstance(data, bytes)
    assert data[:2] == b"PK"
    prs = pptx.Presentation(io.BytesIO(data))
    assert len(prs.slides) == 6
    assert prs.slide_width > prs.slide_height  # 16:9
    texts = _slide_texts(data)
    assert all(text.strip() for text in texts)  # every slide carries a title/text
    assert "Test scheme" in texts[0]
    assert "2026-01-02" in texts[0]
    assert "1.50" in texts[0]  # BCR on the title slide
    assert "1.50" in texts[1]  # and in the KPI tiles
    assert "Medium" in texts[1]
    assert "Economic summary text." in texts[2]
    assert "North" in texts[3]  # place-based headline
    assert "Medium" in texts[4]  # VfM category
    assert "Method and limitations" in texts[5]


@requires_pptx
def test_pptx_export_is_deterministic():
    assert exports.pptx_export(_result()) == exports.pptx_export(_result())


def test_pptx_missing_extra_raises(monkeypatch):
    monkeypatch.setattr(exports, "_pptx_module", lambda: None)
    with pytest.raises(RuntimeError, match=r"\[deck\]"):
        exports.pptx_export(_result())
    assert exports.export_formats()["pptx"] is False


def test_export_formats():
    assert exports.export_formats() == {
        "csv": True, "json": True, "html": True, "zip": True,
        "pptx": pptx is not None, "docx": True, "pdf": True,
    }


# -- docx_export --------------------------------------------------------------
def _docx_part(data: bytes, name: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return archive.read(name).decode("utf-8")


def test_docx_is_a_valid_package():
    import xml.etree.ElementTree as ET

    data = exports.docx_export(_result())
    assert data[:2] == b"PK"
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        assert names[0] == "[Content_Types].xml"
        for part in names:
            if part.endswith((".xml", ".rels")):
                ET.fromstring(archive.read(part))  # every part is well-formed XML
    document = _docx_part(data, "word/document.xml")
    assert "Test scheme" in document
    assert "&lt;script&gt;" in document  # report text is escaped, never injected
    assert "<script>" not in document


def test_docx_tables_and_report():
    document = _docx_part(exports.docx_export(_result()), "word/document.xml")
    # the KPI table plus one table per CSV export
    assert document.count("<w:tbl>") == 1 + len(exports.csv_bundle(_result()))
    assert "Appraisal Summary Table" in document
    assert "Some bold text" in document


def test_docx_minimal_and_deterministic():
    bare = exports.docx_export({"meta": {"name": "Bare"}})
    assert "<w:tbl>" not in _docx_part(bare, "word/document.xml")
    assert exports.docx_export(_result()) == exports.docx_export(_result())


# -- pdf_export ---------------------------------------------------------------
def _pdf_xref_valid(data: bytes) -> bool:
    """Every xref entry points at its object header."""
    xref = int(data.rsplit(b"startxref", 1)[1].split()[0])
    if data[xref:xref + 4] != b"xref":
        return False
    lines = data[xref:].split(b"\n")
    count = int(lines[1].split()[1])
    # entry 0 is the free-list head; entries 1..count-1 are the objects
    for number, line in enumerate(lines[3:3 + count - 1], start=1):
        offset = int(line.split()[0])
        header = f"{number} 0 obj".encode()
        if data[offset:offset + len(header)] != header:
            return False
    return True


def test_pdf_structure_and_text():
    data = exports.pdf_export(_result())
    assert data.startswith(b"%PDF-1.4")
    assert data.rstrip().endswith(b"%%EOF")
    assert b"/Type /Catalog" in data
    assert b"/BaseFont /Helvetica" in data and b"/BaseFont /Courier" in data
    assert b"(Test scheme)" in data
    assert _pdf_xref_valid(data)


def test_pdf_escapes_strings():
    data = exports.pdf_export({"meta": {"name": "A (B) \\ C"}})
    assert b"A \\(B\\) \\\\ C" in data


def test_pdf_paginates_long_input():
    result = {"meta": {"name": "Long"},
              "report_markdown": "\n\n".join(["paragraph " * 40] * 80)}
    data = exports.pdf_export(result)
    assert data.count(b"/Type /Page ") > 1
    assert _pdf_xref_valid(data)


def test_pdf_minimal_and_deterministic():
    bare = exports.pdf_export({"meta": {"name": "Bare"}})
    assert b"(Bare)" in bare
    assert exports.pdf_export(_result()) == exports.pdf_export(_result())


@pytest.mark.parametrize("fmt,suffix,magic", [("docx", ".docx", b"PK"),
                                              ("pdf", ".pdf", b"%PDF-1.4")])
def test_export_cli_writes_document(tmp_path, toy_scenario, fmt, suffix, magic):
    from imperialtag.cli import main

    scenario_path = tmp_path / "toy.json"
    scenario_path.write_text(json.dumps(toy_scenario), encoding="utf-8")
    out = tmp_path / f"report{suffix}"
    assert main(["export", "--scenario", str(scenario_path), "--format", fmt,
                 "--out", str(out)]) == 0
    assert out.read_bytes().startswith(magic)


def test_manifest_reports_formats():
    manifest = exports.export_manifest(_result())
    assert manifest["formats"] == exports.export_formats()
    assert manifest["format_version"] == 1
    if pptx is None:
        assert "presentation.pptx" not in manifest["files"]
    else:
        assert "presentation.pptx" in manifest["files"]


@requires_pptx
def test_zip_includes_pptx_with_appraisal(tmp_path):
    path = exports.zip_bundle(_result(), tmp_path / "bundle.zip")
    with zipfile.ZipFile(path) as archive:
        assert "presentation.pptx" in archive.namelist()
        assert archive.read("presentation.pptx") == exports.pptx_export(_result())


def test_zip_omits_pptx_without_appraisal(tmp_path):
    path = exports.zip_bundle({"meta": {"name": "Bare"}}, tmp_path / "bare.zip")
    with zipfile.ZipFile(path) as archive:
        assert "presentation.pptx" not in archive.namelist()


@requires_pptx
def test_export_cli_writes_a_pptx(tmp_path, toy_scenario):
    from imperialtag.cli import main

    scenario_path = tmp_path / "toy.json"
    scenario_path.write_text(json.dumps(toy_scenario), encoding="utf-8")
    out = tmp_path / "deck.pptx"
    assert main(["export", "--scenario", str(scenario_path), "--format", "pptx",
                 "--out", str(out)]) == 0
    assert out.read_bytes().startswith(b"PK")


def test_pdf_splits_a_block_longer_than_a_page():
    # One paragraph of ~4,000 words cannot fit on a page: it must be split.
    data = exports.pdf_export({"meta": {"name": "Long"},
                               "report_markdown": " ".join(["word"] * 4000)})
    assert data.count(b"/Type /Page ") > 1
    assert _pdf_xref_valid(data)
