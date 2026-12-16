"""Reusable export bundles: CSV tables, JSON, standalone HTML and ZIP."""

from __future__ import annotations

import csv
import html
import io
import json
import zipfile
from pathlib import Path

__all__ = ["csv_bundle", "json_export", "html_export", "zip_bundle", "export_manifest"]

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


def zip_bundle(result: dict, path: str | Path,
               extra: dict[str, bytes] | None = None) -> Path:
    """Write result.json, report.md, report.html and one CSV per table to a ZIP."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    members: dict[str, str | bytes] = {
        "result.json": json_export(result),
        "report.md": str(result.get("report_markdown") or ""),
        "report.html": html_export(result),
    }
    members.update({f"{name}.csv": text for name, text in csv_bundle(result).items()})
    members.update({name: extra[name] for name in sorted(extra or {})})
    # Fixed entry timestamps keep the archive bytes deterministic.
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in members.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, payload)
    return target


def export_manifest(result: dict) -> dict:
    """Describe the bundle members, the result timestamp and the format version."""
    tables = list(csv_bundle(result))
    return {
        "tables": tables,
        "files": ["result.json", "report.md", "report.html"]
                 + [f"{name}.csv" for name in tables],
        "generated_at": (result.get("meta") or {}).get("generated_at"),
        "format_version": 1,
    }
