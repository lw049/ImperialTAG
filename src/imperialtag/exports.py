"""Reusable export bundles: CSV tables, JSON, HTML, ZIP and a PowerPoint deck."""

from __future__ import annotations

import csv
import html
import io
import json
import zipfile
from pathlib import Path

__all__ = ["csv_bundle", "json_export", "html_export", "pptx_export", "zip_bundle",
           "export_formats", "export_manifest"]

TABLE_TITLES = {
    "ast": "Appraisal Summary Table",
    "tee": "Transport Economic Efficiency",
    "public_accounts": "Public Accounts",
    "amcb": "Analysis of Monetised Costs and Benefits",
    "sdi": "Social and Distributional Impacts",
    "annual": "Annual appraisal",
    "carbon": "Carbon summary",
    "vfm": "Value for Money levels",
}

_CSS = """
:root { color-scheme: light; }
body { margin:0; padding:2rem 1rem; background:#fff; color:#232333;
       font-family: system-ui, -apple-system, "Segoe UI", sans-serif; line-height:1.5; }
main { max-width:64rem; margin:0 auto; }
h1 { color:#000080; border-bottom:3px solid #0000CD; padding-bottom:.5rem; }
h2 { color:#0000CD; margin-top:2rem; }
table { width:100%; border-collapse:collapse; margin:1rem 0 2rem; font-size:.875rem; }
caption { text-align:left; font-weight:600; color:#000080; padding:.25rem 0; }
th { background:#000080; color:#fff; text-align:left; padding:.4rem .5rem; }
td { padding:.35rem .5rem; border-bottom:1px solid #ddd; }
tbody tr:nth-child(even) { background:#FBF7DC; }
dl { display:grid; grid-template-columns:max-content 1fr; gap:.25rem 1rem; }
dt { font-weight:600; } dd { margin:0; }
"""


def _block(result: dict, name: str):
    """The named block from the result or its tables section, if present."""
    block = result.get(name)
    if block is None:
        tables = result.get("tables")
        block = tables.get(name) if isinstance(tables, dict) else None
    return block


def _csv_text(header: list, rows: list) -> str:
    """CSV text with \\n line endings, quoted by csv.writer."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue()


def _dict_rows(rows: list[dict]) -> tuple[list[str], list[list]]:
    """Header and rows for a list of dicts, keeping the first row's key order."""
    header = list(rows[0])
    return header, [[row.get(key, "") for key in header] for row in rows]


def _scalar(value) -> str:
    """One CSV cell for any result value."""
    if isinstance(value, (list, tuple)):
        return "; ".join(_scalar(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, sort_keys=True, ensure_ascii=False)
    return "" if value is None else str(value)


def _flat_rows(block: dict) -> list[list[str]]:
    """Metric/value rows for a summary block, expanding nested dicts one level."""
    rows: list[list[str]] = []
    for key, value in block.items():
        if isinstance(value, dict):
            rows += [[f"{key}.{sub}", _scalar(item)] for sub, item in value.items()]
        else:
            rows.append([key, _scalar(value)])
    return rows


def csv_bundle(result: dict) -> dict[str, str]:
    """Table name -> CSV text for every appraisal table present in the result."""
    tables: dict[str, str] = {}
    ast = _block(result, "ast")
    if ast and ast.get("rows"):
        tables["ast"] = _csv_text(ast.get("columns") or list(ast["rows"][0]), ast["rows"])
    for name in ("tee", "public_accounts", "amcb"):
        rows = (_block(result, name) or {}).get("rows") or []
        if rows:
            header, body = _dict_rows(rows)
            tables[name] = _csv_text(header, body)
    sdi = _block(result, "sdi")
    if sdi and sdi.get("matrix"):
        header = ["group"] + list(sdi.get("impacts") or [])
        body = [[group] + list(row)
                for group, row in zip(sdi.get("groups") or [], sdi["matrix"])]
        tables["sdi"] = _csv_text(header, body)
    annual = _block(result, "annual")
    if annual:
        header, body = _dict_rows(annual)
        tables["annual"] = _csv_text(header, body)
    carbon = _block(result, "carbon")
    if carbon:
        tables["carbon"] = _csv_text(["metric", "value"], _flat_rows(carbon))
    vfm = _block(result, "vfm")
    if vfm:
        tables["vfm"] = _csv_text(["metric", "value"], _flat_rows(vfm))
    return tables


def _public(value):
    """Recursively drop internal keys that start with an underscore."""
    if isinstance(value, dict):
        return {key: _public(item) for key, item in value.items()
                if not str(key).startswith("_")}
    if isinstance(value, list):
        return [_public(item) for item in value]
    return value


def json_export(result: dict, drop: tuple[str, ...] = ("report_markdown",)) -> str:
    """Stable, indented JSON of the public result, without internal keys."""
    selected = {key: value for key, value in result.items() if key not in drop}
    return json.dumps(_public(selected), indent=2, sort_keys=True,
                      ensure_ascii=False, default=str) + "\n"


def html_export(result: dict) -> str:
    """Standalone accessible HTML document with KPIs, tables and the report."""
    from .reporting import markdown_to_html

    meta = result.get("meta") or {}
    name = str(meta.get("name") or "Appraisal")
    kpis = result.get("kpis") or {}
    parts = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{html.escape(name)} - ImperialTAG export</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<main>",
        f"<h1>{html.escape(name)}</h1>",
    ]
    if meta.get("description"):
        parts.append(f"<p>{html.escape(str(meta['description']))}</p>")
    if meta.get("generated_at"):
        parts.append(f"<p>Generated {html.escape(str(meta['generated_at']))}</p>")
    if kpis:
        parts += ['<section aria-labelledby="kpis"><h2 id="kpis">Key indicators</h2>', "<dl>"]
        for key, value in kpis.items():
            parts.append(f"<dt>{html.escape(str(key))}</dt>"
                         f"<dd>{html.escape(_scalar(value))}</dd>")
        parts += ["</dl>", "</section>"]
    tables = csv_bundle(result)
    if tables:
        parts += ['<section aria-labelledby="tables"><h2 id="tables">Appraisal tables</h2>']
        for table_name, text in tables.items():
            rows = list(csv.reader(io.StringIO(text)))
            header, body = rows[0], rows[1:]
            title = TABLE_TITLES.get(table_name, table_name)
            parts.append("<table>")
            parts.append(f"<caption>{html.escape(title)}</caption>")
            parts.append("<thead><tr>"
                         + "".join(f'<th scope="col">{html.escape(cell)}</th>'
                                   for cell in header)
                         + "</tr></thead>")
            parts.append("<tbody>")
            for row in body:
                parts.append("<tr>" + "".join(f"<td>{html.escape(cell)}</td>"
                                              for cell in row) + "</tr>")
            parts.append("</tbody></table>")
        parts.append("</section>")
    if result.get("report_markdown"):
        parts += ['<section aria-labelledby="report"><h2 id="report">Report</h2>',
                  markdown_to_html(str(result["report_markdown"])), "</section>"]
    parts += ["</main>", "</body>", "</html>"]
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# PowerPoint deck (optional [deck] extra, python-pptx)
# ---------------------------------------------------------------------------
_DECK_ERROR = ("PowerPoint export needs the [deck] extra: "
               "pip install imperialtag[deck]")
_DECK_FONT = "Arial"
_DECK_BLUE = "0000CD"
_DECK_NAVY = "000080"
_DECK_CREAM = "FBF7DC"
_DECK_CHARCOAL = "232333"
_DECK_SLATE = "708090"
_DECK_WHITE = "FFFFFF"
_DECK_GREY = "F5F5F5"
_DECK_LINE = "D8DCE2"
_DECK_GREEN = "006400"
_DECK_CRIMSON = "DC143C"
_DECK_GREEN_TINT = "E6F0E6"
_DECK_RED_TINT = "FBE6EA"
_DECK_W, _DECK_H = 13.333, 7.5  # 16:9, inches
_DECK_MX = 0.71                # 18 mm side margin


def _pptx_module():
    """The pptx package, or None when the optional [deck] extra is absent."""
    try:
        import pptx
    except ImportError:
        return None
    return pptx


def _pptx_available() -> bool:
    return _pptx_module() is not None


def _has_appraisal(result: dict) -> bool:
    """True when the result carries appraisal content, not just a metadata stub."""
    return any(result.get(key) for key in ("appraisal", "cases", "amcb"))


def _first(*values):
    """The first value that is not None."""
    for value in values:
        if value is not None:
            return value
    return None


def _deck_money(value, dp: int = 1) -> str:
    return "n/m" if value is None else f"£{float(value):,.{dp}f}m"


def _deck_num(value, dp: int = 1) -> str:
    return "n/m" if value is None else f"{float(value):,.{dp}f}"


def _deck_pct(value, dp: int = 1, sign: bool = False) -> str:
    if value is None:
        return "n/m"
    return f"{float(value):+.{dp}f}%" if sign else f"{float(value):.{dp}f}%"


def _deck_prob(value) -> str:
    return "n/m" if value is None else f"{float(value):.0%}"


def _deck_rgb(hex_color: str):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(hex_color.replace("#", "").upper())


def _stable_zip(data: bytes) -> bytes:
    """Rewrite a ZIP with fixed member timestamps so equal input gives equal bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, \
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for entry in source.infolist():
            info = zipfile.ZipInfo(entry.filename, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = entry.compress_type
            info.external_attr = entry.external_attr
            target.writestr(info, source.read(entry.filename))
    return out.getvalue()


def _deck_slide(prs, background: str = _DECK_WHITE):
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # blank layout
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = _deck_rgb(background)
    return slide


def _deck_rect(slide, x, y, w, h, fill=_DECK_WHITE, line=None):
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Inches
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y),
                                  Inches(w), Inches(h))
    shape.shadow.inherit = False
    shape.fill.solid()
    shape.fill.fore_color.rgb = _deck_rgb(fill)
    if line:
        shape.line.color.rgb = _deck_rgb(line)
    else:
        shape.line.fill.background()
    return shape


def _deck_text(slide, x, y, w, h, value, size=12, bold=False,
               color=_DECK_CHARCOAL, align="left", anchor="top",
               italic=False, spacing=None):
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = {"top": MSO_ANCHOR.TOP, "middle": MSO_ANCHOR.MIDDLE,
                             "bottom": MSO_ANCHOR.BOTTOM}[anchor]
    alignments = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER,
                  "right": PP_ALIGN.RIGHT}
    for i, line in enumerate(str(value).split("\n")):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.alignment = alignments[align]
        if spacing:
            paragraph.line_spacing = spacing
        run = paragraph.add_run()
        run.text = line
        font = run.font
        font.size = Pt(size)
        font.bold = bold
        font.italic = italic
        font.name = _DECK_FONT
        font.color.rgb = _deck_rgb(color)
    return box


def _deck_table(slide, rows, x, y, w, col_widths=None, font_size=9,
                header_size=9, header_fill=_DECK_NAVY, row_height=0.3,
                header_height=0.32, aligns=None, cell_colours=None,
                cell_fills=None, zebra=True):
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt
    nrows, ncols = len(rows), len(rows[0])
    shape = slide.shapes.add_table(
        nrows, ncols, Inches(x), Inches(y), Inches(w),
        Inches(header_height + row_height * (nrows - 1)))
    table = shape.table
    table.first_row = table.horz_banding = False
    table.first_col = table.last_row = table.last_col = False
    for i, width in enumerate(col_widths or [w / ncols] * ncols):
        table.columns[i].width = Inches(width)
    alignments = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER,
                  "right": PP_ALIGN.RIGHT}
    for r in range(nrows):
        table.rows[r].height = Inches(header_height if r == 0 else row_height)
        for c in range(ncols):
            cell = table.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.06)
            cell.margin_top = cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            if r == 0:
                fill, colour, bold, size = header_fill, _DECK_WHITE, True, header_size
            else:
                fill = _DECK_GREY if (zebra and r % 2 == 0) else _DECK_WHITE
                colour, bold, size = _DECK_CHARCOAL, False, font_size
            if cell_fills and (r, c) in cell_fills:
                fill = cell_fills[(r, c)]
            if cell_colours and (r, c) in cell_colours:
                colour = cell_colours[(r, c)]
            cell.fill.solid()
            cell.fill.fore_color.rgb = _deck_rgb(fill)
            paragraph = cell.text_frame.paragraphs[0]
            if aligns:
                paragraph.alignment = alignments.get(aligns[c], PP_ALIGN.LEFT)
            run = paragraph.add_run()
            run.text = str(rows[r][c])
            font = run.font
            font.size = Pt(size)
            font.bold = bold
            font.name = _DECK_FONT
            font.color.rgb = _deck_rgb(colour)
    return shape


def _deck_header(slide, title, kicker=None):
    if kicker:
        _deck_text(slide, _DECK_MX, 0.4, 10.5, 0.22, kicker.upper(), size=8.5,
                   bold=True, color=_DECK_BLUE)
    _deck_text(slide, _DECK_MX, 0.62, 11.9, 0.55, title, size=22, bold=True,
               color=_DECK_NAVY)
    _deck_rect(slide, _DECK_MX, 1.2, 1.1, 0.045, _DECK_BLUE)


def _deck_footer(slide, name, number, total, date=""):
    _deck_rect(slide, _DECK_MX, 7.0, _DECK_W - 2 * _DECK_MX, 0.012, _DECK_LINE)
    _deck_text(slide, _DECK_MX, 7.08, 8.2, 0.2, f"ImperialTAG · {name}",
               size=7.5, color=_DECK_SLATE)
    stamp = f"{date} · {number}/{total}" if date else f"{number}/{total}"
    _deck_text(slide, _DECK_W - _DECK_MX - 2.5, 7.08, 2.5, 0.2, stamp,
               size=7.5, color=_DECK_SLATE, align="right")


def _deck_kpi(slide, x, y, w, h, label, value, accent=_DECK_BLUE, note=None):
    _deck_rect(slide, x, y, w, h, _DECK_WHITE, line=_DECK_LINE)
    _deck_rect(slide, x, y, 0.06, h, accent)
    _deck_text(slide, x + 0.16, y + 0.08, w - 0.24, 0.2, label.upper(),
               size=7.5, bold=True, color=_DECK_SLATE)
    _deck_text(slide, x + 0.16, y + 0.3, w - 0.24, 0.36, value, size=17,
               bold=True, color=accent)
    if note:
        _deck_text(slide, x + 0.16, y + h - 0.22, w - 0.24, 0.16, note,
                   size=7, color=_DECK_SLATE)


def _deck_kpis(result: dict) -> dict:
    """Headline values from the result, falling back across its blocks."""
    kpis = result.get("kpis") or {}
    amcb = result.get("amcb") or {}
    vfm = result.get("vfm") or {}
    tables = result.get("tables") or {}
    demand = tables.get("demand") or {}
    accessibility = tables.get("accessibility") or {}
    monte_carlo = result.get("monte_carlo") or {}
    return {
        "bcr": _first(kpis.get("bcr"), amcb.get("bcr")),
        "npv_m": _first(kpis.get("npv_m"), amcb.get("npv_m")),
        "benefits_m": _first(kpis.get("benefits_m"), amcb.get("benefits_m")),
        "costs_m": _first(kpis.get("costs_m"), amcb.get("costs_m")),
        "trips": _first(kpis.get("trips_scheme_daily"), demand.get("trips_scheme_daily")),
        "car_km": _first(kpis.get("car_vkm_change_daily"),
                         (tables.get("car_vkm") or {}).get("change_daily")),
        "access": _first(kpis.get("accessibility_change_pct"),
                         accessibility.get("change_pct")),
        "p_bcr": _first(kpis.get("monte_carlo_p_bcr_gt_1"),
                        monte_carlo.get("prob_bcr_gt_1")),
        "vfm": _first(kpis.get("vfm_rating"), vfm.get("category")),
    }


def _deck_title_slide(prs, result, kpis, name, date, total):
    slide = _deck_slide(prs, _DECK_CREAM)
    _deck_text(slide, _DECK_MX, 0.8, 9.0, 0.24, "IMPERIALTAG · APPRAISAL EXPORT",
               size=9, bold=True, color=_DECK_BLUE)
    _deck_text(slide, _DECK_MX, 1.1, 11.9, 1.15, name, size=38, bold=True,
               color=_DECK_NAVY)
    _deck_rect(slide, _DECK_MX, 2.45, 1.4, 0.06, _DECK_BLUE)
    description = str((result.get("meta") or {}).get("description") or "")
    if description:
        _deck_text(slide, _DECK_MX, 2.7, 11.4, 0.5, description, size=13)
    _deck_text(slide, _DECK_MX, 3.2, 11.4, 0.25,
               f"Generated {date or 'date not recorded'} · DfT Five Case appraisal"
               " · Imperial College London", size=10, color=_DECK_SLATE)
    cards = [
        ("Benefit-cost ratio", _deck_num(kpis["bcr"], 2), _DECK_BLUE),
        ("Value for money", str(kpis["vfm"] or "n/m"), _DECK_NAVY),
        ("Net present value", _deck_money(kpis["npv_m"]), _DECK_SLATE),
    ]
    width, gap = 3.7, 0.2
    for i, (label, value, accent) in enumerate(cards):
        _deck_kpi(slide, _DECK_MX + i * (width + gap), 4.3, width, 1.05,
                  label, value, accent)
    _deck_text(slide, _DECK_MX, 5.85, 11.9, 0.3,
               "Editable deck · native text boxes and tables · Arial fallback for Imperial Sans",
               size=8.5, color=_DECK_SLATE)
    _deck_footer(slide, name, 1, total, date)


def _deck_kpi_slide(prs, kpis, name, date, total):
    slide = _deck_slide(prs)
    _deck_header(slide, "Key indicators", "01 · The appraisal in numbers")
    tiles = [
        ("Benefit-cost ratio", _deck_num(kpis["bcr"], 2), _DECK_BLUE, "central case"),
        ("Net present value", _deck_money(kpis["npv_m"]), _DECK_NAVY, "benefits less costs"),
        ("PV benefits", _deck_money(kpis["benefits_m"]), _DECK_GREEN, "monetised"),
        ("PV costs", _deck_money(kpis["costs_m"]), _DECK_CRIMSON, "capex and opex"),
        ("Daily trips · scheme", _deck_num(kpis["trips"], 0), _DECK_SLATE, "all purposes"),
        ("Car vehicle-km change", _deck_num(kpis["car_km"], 0), _DECK_BLUE, "per day"),
        ("Accessibility change", _deck_pct(kpis["access"], sign=True), _DECK_GREEN,
         "Hansen index"),
        ("P(BCR > 1)", _deck_prob(kpis["p_bcr"]), _DECK_NAVY, "Monte Carlo FRA"),
    ]
    width, gap, height = 2.87, 0.15, 1.15
    for i, (label, value, accent, note) in enumerate(tiles):
        row, col = divmod(i, 4)
        _deck_kpi(slide, _DECK_MX + col * (width + gap),
                  1.65 + row * (height + 0.25), width, height, label, value, accent, note)
    _deck_text(slide, _DECK_MX, 4.55, 11.9, 0.5,
               "n/m means the indicator is not monetised or not available in this result. "
               "Monetary values are present value £m in the appraisal price base.",
               size=9, color=_DECK_SLATE)
    _deck_rect(slide, _DECK_MX, 5.2, 11.9, 1.15, _DECK_CREAM, line="EDE6C4")
    _deck_text(slide, _DECK_MX + 0.2, 5.35, 11.5, 0.22, "VALUE FOR MONEY",
               size=8, bold=True, color=_DECK_BLUE)
    _deck_text(slide, _DECK_MX + 0.2, 5.62, 11.5, 0.55,
               f"{kpis['vfm'] or 'n/m'} value for money at a central BCR of "
               f"{_deck_num(kpis['bcr'], 2)}; P(BCR > 1) = {_deck_prob(kpis['p_bcr'])}.",
               size=14, color=_DECK_NAVY)
    _deck_footer(slide, name, 2, total, date)


def _deck_cases_slide(prs, result, kpis, name, date, total):
    slide = _deck_slide(prs)
    _deck_header(slide, "The Five Cases", "02 · Business case summary")
    cases = result.get("cases") or {}
    rows = [["Case", "Headline", "Summary"]]
    for key in ("strategic", "economic", "commercial", "financial", "management"):
        payload = cases.get(key) or {}
        if not payload:
            continue
        if key == "economic":
            headline = f"BCR {_deck_num(_first(payload.get('bcr'), kpis['bcr']), 2)}"
        elif key == "financial":
            headline = _deck_money(payload.get("capex_m"))
        elif key == "management":
            headline = f"{len(payload.get('risks') or [])} risks"
        elif key == "strategic":
            headline = "Problem · objectives · options"
        else:
            headline = "Procurement · deliverability"
        rows.append([key.title(), headline, str(payload.get("summary") or "")])
    if len(rows) == 1:
        _deck_text(slide, _DECK_MX, 1.7, 11.9, 0.4,
                   "No Five Cases summary in this result.", size=11, color=_DECK_SLATE)
    else:
        _deck_table(slide, rows, _DECK_MX, 1.55, 11.9,
                    col_widths=[1.55, 2.45, 7.9], font_size=9, header_size=9,
                    row_height=0.82, header_height=0.34,
                    aligns=["left", "left", "left"])
    _deck_footer(slide, name, 3, total, date)


def _deck_distribution_slide(prs, result, name, date, total):
    slide = _deck_slide(prs)
    _deck_header(slide, "Distributional impacts", "03 · Social and distributional")
    sdi = result.get("sdi") or {}
    groups = list(sdi.get("groups") or [])
    impacts = list(sdi.get("impacts") or [])
    matrix = sdi.get("matrix") or []
    flat = [value for row in matrix for value in row]
    if groups and impacts and matrix:
        rows = [["Group"] + impacts]
        colours, fills = {}, {}
        for r, group in enumerate(groups):
            scores = list(matrix[r])[:len(impacts)] if r < len(matrix) else []
            scores += [0] * (len(impacts) - len(scores))
            rows.append([group] + [(f"{int(v):+d}" if v else "0") for v in scores])
            for c, score in enumerate(scores):
                if score > 0:
                    colours[(r + 1, c + 1)] = _DECK_GREEN
                    fills[(r + 1, c + 1)] = _DECK_GREEN_TINT
                elif score < 0:
                    colours[(r + 1, c + 1)] = _DECK_CRIMSON
                    fills[(r + 1, c + 1)] = _DECK_RED_TINT
        _deck_table(slide, rows, _DECK_MX, 1.55, 7.9,
                    col_widths=[1.5] + [(7.9 - 1.5) / len(impacts)] * len(impacts),
                    font_size=7.5, header_size=7, row_height=0.36,
                    header_height=0.42,
                    aligns=["left"] + ["center"] * len(impacts),
                    cell_colours=colours, cell_fills=fills)
        _deck_text(slide, _DECK_MX, 2.12 + 0.36 * len(groups), 7.9, 0.45,
                   "Scale: -3 large adverse · -2 moderate adverse · -1 slight adverse · "
                   "0 neutral · +1 slight beneficial · +2 moderate beneficial · "
                   "+3 large beneficial.", size=7.5, color=_DECK_SLATE, italic=True)
    else:
        _deck_text(slide, _DECK_MX, 1.7, 7.9, 0.4,
                   "No SDI matrix in this result.", size=11, color=_DECK_SLATE)
    x, width = 8.9, 3.72
    good = sum(1 for value in flat if value > 0)
    bad = sum(1 for value in flat if value < 0)
    neutral = sum(1 for value in flat if not value)
    flags = sdi.get("equity_flags") or []
    _deck_rect(slide, x, 1.55, width, 1.4, _DECK_CREAM, line="EDE6C4")
    _deck_text(slide, x + 0.18, 1.68, width - 0.36, 0.22, "SDI VERDICT",
               size=8, bold=True, color=_DECK_BLUE)
    _deck_text(slide, x + 0.18, 1.95, width - 0.36, 0.9,
               f"{good} beneficial · {bad} adverse · {neutral} neutral group-impact "
               f"scores. {len(flags)} equity flag(s) raised.",
               size=10.5, spacing=1.05)
    place = (result.get("advanced") or {}).get("place_based") or {}
    summary = place.get("summary") or {}
    if place.get("places"):
        _deck_rect(slide, x, 3.15, width, 1.75, _DECK_WHITE, line=_DECK_LINE)
        _deck_text(slide, x + 0.18, 3.28, width - 0.36, 0.22,
                   "PLACE-BASED (TAG A4.3)", size=8, bold=True, color=_DECK_BLUE)
        _deck_text(slide, x + 0.18, 3.55, width - 0.36, 1.2,
                   f"Gini of per-capita benefits "
                   f"{float(summary.get('gini_per_capita_benefit') or 0):.3f}.\n"
                   f"Most benefiting: {summary.get('most_benefiting_place') or 'n/m'}.\n"
                   f"Least benefiting: {summary.get('least_benefiting_place') or 'n/m'}.",
                   size=9.5, spacing=1.1)
    _deck_footer(slide, name, 4, total, date)


def _deck_carbon_vfm_slide(prs, result, name, date, total):
    slide = _deck_slide(prs)
    _deck_header(slide, "Carbon and value for money levels",
                 "04 · Environmental and economic")
    carbon = result.get("carbon") or {}
    pv = carbon.get("pv_m") or {}
    rows = [["Carbon metric", "Value"]]
    if carbon.get("enabled"):
        rows += [
            ["Net CO2e change (t)", f"{float(carbon.get('net_tonnes') or 0):,.1f}"],
            ["PV central (£m)", f"{float(pv.get('central') or 0):,.2f}"],
            ["PV low / high (£m)",
             f"{float(pv.get('low') or 0):,.2f} / {float(pv.get('high') or 0):,.2f}"],
            ["Price base", str(carbon.get("price_base") or "n/m")],
        ]
        for label, key in (("Weighted carbon cost (£/t)", "wacc_gbp_per_tonne"),
                           ("Non-carbon NPV (£m)", "non_carbon_npv_m")):
            if carbon.get(key) is not None:
                rows.append([label, f"{float(carbon[key]):,.2f}"])
    else:
        rows.append(["Status", "Carbon appraisal not enabled"])
    _deck_text(slide, _DECK_MX, 1.55, 5.9, 0.22, "CARBON SUMMARY", size=8,
               bold=True, color=_DECK_BLUE)
    _deck_table(slide, rows, _DECK_MX, 1.82, 5.9, col_widths=[3.5, 2.4],
                font_size=9, header_height=0.32, row_height=0.34,
                aligns=["left", "right"])
    notes = [str(note) for note in (carbon.get("notes") or [])]
    if notes:
        notes_y = 1.82 + 0.32 + 0.34 * (len(rows) - 1) + 0.2
        _deck_text(slide, _DECK_MX, notes_y, 5.9, 1.4,
                   "\n".join(f"•  {note}" for note in notes), size=8.5,
                   color=_DECK_SLATE, spacing=1.05)

    vfm = result.get("vfm") or {}
    x, width = 6.95, 5.67

    def level(value) -> str:
        return "-" if value is None else f"{float(value):.2f}"

    _deck_text(slide, x, 1.55, width, 0.22, "VALUE FOR MONEY LEVELS", size=8,
               bold=True, color=_DECK_BLUE)
    rows = [["Level", "BCR"],
            ["Initial", level(vfm.get("initial_bcr"))],
            ["Adjusted", level(vfm.get("adjusted_bcr"))],
            ["Indicative", level(vfm.get("indicative_bcr"))]]
    _deck_table(slide, rows, x, 1.82, width, col_widths=[3.2, 2.47], font_size=9,
                header_height=0.32, row_height=0.34, aligns=["left", "right"])
    _deck_rect(slide, x, 3.4, width, 1.05, _DECK_NAVY)
    _deck_text(slide, x + 0.2, 3.53, width - 0.4, 0.22, "FINAL CATEGORY", size=8,
               bold=True, color=_DECK_CREAM)
    _deck_text(slide, x + 0.2, 3.78, width - 0.4, 0.5,
               str(vfm.get("category") or "n/m"), size=20, bold=True,
               color=_DECK_WHITE)
    _deck_text(slide, x, 4.6, width, 0.3,
               f"Level used: {vfm.get('level_used') or 'n/m'} · framework "
               f"{vfm.get('framework') or 'n/m'}.", size=9, color=_DECK_SLATE)
    presentation = vfm.get("presentation") or {}
    if presentation:
        _deck_rect(slide, x, 5.05, width, 1.2, _DECK_CREAM, line="EDE6C4")
        _deck_text(slide, x + 0.18, 5.18, width - 0.36, 0.22,
                   "SINGLE BCR PRESENTATION", size=8, bold=True, color=_DECK_BLUE)
        _deck_text(slide, x + 0.18, 5.42, width - 0.36, 0.75,
                   f"{level(presentation.get('single_bcr'))} - "
                   f"{presentation.get('note') or ''}", size=9, spacing=1.05)
    _deck_footer(slide, name, 5, total, date)


def _deck_method_slide(prs, result, name, date, total):
    slide = _deck_slide(prs)
    _deck_header(slide, "Method and limitations", "05 · How to read this deck")
    meta = result.get("meta") or {}
    segments = (meta.get("discount") or {}).get("segments") or []
    if segments:
        parts, start = [], 1
        for end, rate in segments:
            parts.append(f"{float(rate) * 100:g}% for years {start}-{int(end)}")
            start = int(end) + 1
        discount_text = ("Discounting: " + " and ".join(parts)
                         + " (HM Treasury Green Book).")
    else:
        discount_text = "Discounting follows the scenario's HM Treasury Green Book schedule."
    method = [
        "Framework: DfT Five Case Model (strategic, economic, commercial, financial, "
        "management) with a WebTAG-compatible appraisal.",
        f"Price base {meta.get('price_base') or 'n/m'}; appraisal horizon "
        f"{meta.get('horizon_years') or 'n/m'} years; values are present value.",
        discount_text,
        "Demand: doubly constrained gravity model with logit mode choice; assignment "
        "on generalised cost.",
        "Uncertainty: Monte Carlo financial risk analysis and one-at-a-time tornado "
        "switching values.",
        "Distribution: TAG A4.2 SDI matrix and TAG A4.3 place-based analysis where the "
        "data allow.",
    ]
    limitations = [
        "Static, partial-equilibrium appraisal: land-use response is exogenous, not solved.",
        "Sketch network: no crowding, reliability or station capacity constraints.",
        "Forecasts and costs are uncertain; read the BCR with P(BCR > 1) and the tornado range.",
        "Distributional results depend on zone-level population, car ownership and IMD data.",
        "Carbon values cover car tailpipe emissions only, where the carbon module is enabled.",
        "Decision support only: outputs do not replace engineering design or the full "
        "business case.",
    ]
    for x, title, items in ((_DECK_MX, "Method", method),
                            (6.95, "Limitations", limitations)):
        _deck_text(slide, x, 1.55, 5.67, 0.25, title.upper(), size=8.5, bold=True,
                   color=_DECK_BLUE)
        _deck_text(slide, x, 1.9, 5.67, 4.6,
                   "\n".join(f"•  {item}" for item in items), size=9.5, spacing=1.12)
    _deck_footer(slide, name, 6, total, date)


def pptx_export(result: dict) -> bytes:
    """A six-slide editable 16:9 deck for an appraisal result.

    The optional ``[deck]`` extra (python-pptx) is required; without it a
    RuntimeError is raised. The deck has a title slide, key indicators, the Five
    Cases, distributional impacts, carbon and VfM levels, and method notes.
    """
    pptx = _pptx_module()
    if pptx is None:
        raise RuntimeError(_DECK_ERROR)
    from pptx.util import Inches

    meta = result.get("meta") or {}
    name = str(meta.get("name") or "Appraisal")
    date = str(meta.get("generated_at") or "")[:10]
    kpis = _deck_kpis(result)
    prs = pptx.Presentation()
    prs.slide_width = Inches(_DECK_W)
    prs.slide_height = Inches(_DECK_H)
    props = prs.core_properties
    props.author = "ImperialTAG"
    props.last_modified_by = "ImperialTAG"
    props.title = f"{name} - ImperialTAG appraisal"
    props.subject = "DfT Five Case appraisal export"
    total = 6
    _deck_title_slide(prs, result, kpis, name, date, total)
    _deck_kpi_slide(prs, kpis, name, date, total)
    _deck_cases_slide(prs, result, kpis, name, date, total)
    _deck_distribution_slide(prs, result, name, date, total)
    _deck_carbon_vfm_slide(prs, result, name, date, total)
    _deck_method_slide(prs, result, name, date, total)
    buffer = io.BytesIO()
    prs.save(buffer)
    return _stable_zip(buffer.getvalue())


def export_formats() -> dict:
    """Availability of each export format; pptx needs the optional [deck] extra."""
    return {"csv": True, "json": True, "html": True, "zip": True,
            "pptx": _pptx_available()}


def zip_bundle(result: dict, path: str | Path,
               extra: dict[str, bytes] | None = None) -> Path:
    """Write result.json, report.md, report.html, one CSV per table and (with the
    [deck] extra) the PowerPoint deck to a ZIP."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    members: dict[str, str | bytes] = {
        "result.json": json_export(result),
        "report.md": str(result.get("report_markdown") or ""),
        "report.html": html_export(result),
    }
    members.update({f"{name}.csv": text for name, text in csv_bundle(result).items()})
    if _pptx_available() and _has_appraisal(result):
        members["presentation.pptx"] = pptx_export(result)
    members.update({name: extra[name] for name in sorted(extra or {})})
    # Fixed entry timestamps keep the archive bytes deterministic.
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in members.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, payload)
    return target


def export_manifest(result: dict) -> dict:
    """Describe the bundle members, the result timestamp, formats and version."""
    tables = list(csv_bundle(result))
    files = (["result.json", "report.md", "report.html"]
             + [f"{name}.csv" for name in tables])
    if _pptx_available() and _has_appraisal(result):
        files.append("presentation.pptx")
    return {
        "tables": tables,
        "files": files,
        "generated_at": (result.get("meta") or {}).get("generated_at"),
        "format_version": 1,
        "formats": export_formats(),
    }
