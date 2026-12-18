#!/usr/bin/env python3
"""Build the 12-slide Imperial DfT Five-Case presentation for an ImperialTAG run.

Usage
-----
    python scripts/build_deck.py --scenario wlo \
        --out outputs/wlo/wlo_presentation.pptx

    python scripts/build_deck.py --scenario wlo --compare sl11 other_slug \
        --out outputs/wlo/wlo_presentation.pptx

The deck is fully editable (native text boxes and PowerPoint tables). It reads
``outputs/<slug>/state.json`` plus the exported ``map.png``, ``tornado.png`` and
``monte_carlo.png``; nothing under ``src/`` or ``tests/`` is imported.

Design follows the Imperial College London brand authority: Imperial Navy
#000080, Imperial Blue #0000CD, warm cream #FBF7DC, Imperial Sans (Arial
fallback), 16:9 with 18 mm side margins and 14/12 mm top/bottom margins.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

# --------------------------------------------------------------------------- #
# Brand tokens (DESIGN_SPEC.md / Design authority)
# --------------------------------------------------------------------------- #
BLUE = "0000CD"        # Imperial Blue
NAVY = "000080"        # Imperial Navy
CREAM = "FBF7DC"       # Imperial Cream
CREAM_ALT = "F8F3C6"
LIGHT_GREY = "F5F5F5"
CHARCOAL = "232333"
SLATE = "708090"
WHITE = "FFFFFF"
CRIMSON = "DC143C"
DARK_GREEN = "006400"
MAGENTA = "C71585"
TEAL = "008080"
ORANGE_RED = "FF4500"
GREY_TINT = "EDEFF2"
BLUE_TINT = "E6E6F5"
GREEN_TINT = "E6F0E6"
RED_TINT = "FBE6EA"
KHAKI = "F0E68C"

FONT = "Arial"  # official fallback when Imperial Sans is not embedded
TODAY = _dt.date.today().strftime("%d/%m/%Y")

SW, SH = 13.333, 7.5          # 16:9 slide, inches
MX = 0.71                     # 18 mm side margin
RIGHT = SW - MX
CONTENT_TOP = 1.42
FOOTER_Y = 7.05

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOGO = HERE / "assets" / "IMPERIAL_logo_RGB_Blue_2024.png"

VFM_STYLE = {
    "Very High": (DARK_GREEN, GREEN_TINT),
    "High": (BLUE, BLUE_TINT),
    "Medium": (CHARCOAL, KHAKI),
    "Low": (CHARCOAL, "FFE7CC"),
    "Poor": (CRIMSON, RED_TINT),
}


# --------------------------------------------------------------------------- #
# Formatting helpers
# --------------------------------------------------------------------------- #
def rgb(hex_str: str) -> RGBColor:
    return RGBColor.from_string(hex_str.replace("#", "").upper())


def money(value: float | None, dp: int = 1, sign: bool = False) -> str:
    if value is None:
        return "n/m"
    body = f"£{abs(value):,.{dp}f}m"
    if value < 0:
        return "-" + body
    if sign and value > 0:
        return "+" + body
    return body


def num(value: float, dp: int = 1) -> str:
    return f"{value:,.{dp}f}"


def pct(value: float, dp: int = 1, sign: bool = False) -> str:
    return f"{value:+.{dp}f}%" if sign else f"{value:.{dp}f}%"


def fare_pct(value: float) -> str:
    """Two decimals for near-zero fare changes, one when the change is material."""
    return f"{value:+.1f}%" if abs(value) >= 0.5 else f"{value:+.2f}%"


def thousands(value: float) -> str:
    return f"{value:,.0f}"


def latest_share_table(state: dict) -> dict:
    return state["demand"]["mode_share_scheme"]


# --------------------------------------------------------------------------- #
# PowerPoint primitives
# --------------------------------------------------------------------------- #
def new_slide(prs: Presentation, background: str = WHITE):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(background)
    return slide


def rect(slide, x, y, w, h, fill=WHITE, line=None, line_w=0.75,
         shape=MSO_SHAPE.RECTANGLE, radius=None):
    shp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    shp.shadow.inherit = False
    shp.fill.solid()
    shp.fill.fore_color.rgb = rgb(fill)
    if line:
        shp.line.color.rgb = rgb(line)
        shp.line.width = Pt(line_w)
    else:
        shp.line.fill.background()
    if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        shp.adjustments[0] = radius
    return shp


def text(slide, x, y, w, h, value, size=12, bold=False, color=CHARCOAL,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, italic=False,
         line_spacing=None, space_after=0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    lines = value.split("\n") if isinstance(value, str) else list(value)
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if line_spacing:
            p.line_spacing = line_spacing
        if space_after:
            p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = line
        f = run.font
        f.size = Pt(size)
        f.bold = bold
        f.italic = italic
        f.name = FONT
        f.color.rgb = rgb(color)
    return box


def rich(slide, x, y, w, h, lines, size=12, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, line_spacing=None, space_after=0):
    """lines: list of paragraphs; each paragraph is a list of (text, colour, bold)."""
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, para in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if line_spacing:
            p.line_spacing = line_spacing
        if space_after:
            p.space_after = Pt(space_after)
        for chunk in para:
            chunk_text, colour, bold = chunk
            run = p.add_run()
            run.text = chunk_text
            f = run.font
            f.size = Pt(size)
            f.bold = bold
            f.name = FONT
            f.color.rgb = rgb(colour)
    return box


def bullets(slide, x, y, w, h, items, size=11, color=CHARCOAL, gap=4,
            bullet_color=BLUE, line_spacing=1.05):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        p.line_spacing = line_spacing
        dot = p.add_run()
        dot.text = "•  "
        dot.font.size = Pt(size)
        dot.font.name = FONT
        dot.font.color.rgb = rgb(bullet_color)
        dot.font.bold = True
        if isinstance(item, tuple):
            lead, rest = item
            r1 = p.add_run()
            r1.text = lead
            r1.font.size = Pt(size)
            r1.font.bold = True
            r1.font.name = FONT
            r1.font.color.rgb = rgb(color)
            r2 = p.add_run()
            r2.text = rest
            r2.font.size = Pt(size)
            r2.font.name = FONT
            r2.font.color.rgb = rgb(color)
        else:
            r = p.add_run()
            r.text = item
            r.font.size = Pt(size)
            r.font.name = FONT
            r.font.color.rgb = rgb(color)
    return box


def chip(slide, x, y, w, h, label, fg=WHITE, bg=BLUE, size=9):
    rect(slide, x, y, w, h, fill=bg, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.18)
    text(slide, x, y, w, h, label, size=size, bold=True, color=fg,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)


def kpi(slide, x, y, w, h, label, value, unit="", accent=BLUE, note=None):
    rect(slide, x, y, w, h, fill=WHITE, line=GREY_TINT)
    rect(slide, x, y, 0.06, h, fill=accent)
    text(slide, x + 0.14, y + 0.07, w - 0.2, 0.18, label.upper(), size=7.5,
         bold=True, color=SLATE)
    rich(slide, x + 0.14, y + 0.24, w - 0.2, h - 0.28,
         [[(value, accent, True), (unit, SLATE, False)]], size=17)
    if note:
        text(slide, x + 0.14, y + h - 0.2, w - 0.2, 0.16, note, size=7, color=SLATE)


def add_table(slide, rows, x, y, w, col_widths=None, font_size=9,
              header_size=8.5, row_height=0.27, header_height=0.3,
              aligns=None, header=True, signed=False, bold_first_col=False,
              cell_colors=None, cell_fills=None, header_fill=NAVY,
              zebra=True, valign=MSO_ANCHOR.MIDDLE):
    nrows, ncols = len(rows), len(rows[0])
    height = header_height + row_height * (nrows - 1 if header else nrows)
    shape = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y),
                                  Inches(w), Inches(height))
    tbl = shape.table
    tbl.first_row = False
    tbl.horz_banding = False
    tbl.first_col = False
    tbl.last_row = False
    tbl.last_col = False
    widths = col_widths or [w / ncols] * ncols
    if len(widths) != ncols:
        raise ValueError(f"expected {ncols} column widths, got {len(widths)}")
    for i, cw in enumerate(widths):
        tbl.columns[i].width = Inches(cw)
    for r in range(nrows):
        tbl.rows[r].height = Inches(header_height if (header and r == 0) else row_height)
        for c in range(ncols):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.055)
            cell.margin_top = cell.margin_bottom = Inches(0.02)
            cell.vertical_anchor = valign
            if header and r == 0:
                fill, colour, bold, size = header_fill, WHITE, True, header_size
            else:
                fill = (WHITE if (not zebra or r % 2 == 1) else LIGHT_GREY)
                colour = CHARCOAL
                bold = bold_first_col and c == 0
                size = font_size
            if cell_fills and (r, c) in cell_fills:
                fill = cell_fills[(r, c)]
            if cell_colors and (r, c) in cell_colors:
                colour = cell_colors[(r, c)]
            value = str(rows[r][c])
            if signed and not (header and r == 0):
                if value.strip().startswith("-"):
                    colour = CRIMSON
                elif value.strip().startswith("+"):
                    colour = DARK_GREEN
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(fill)
            tf = cell.text_frame
            tf.word_wrap = True
            for j, part in enumerate(value.split("\n")):
                p = tf.paragraphs[0] if j == 0 else tf.add_paragraph()
                if aligns:
                    p.alignment = aligns[c]
                run = p.add_run()
                run.text = part
                f = run.font
                f.size = Pt(size)
                f.bold = bold
                f.name = FONT
                f.color.rgb = rgb(colour)
    return shape


def add_image(slide, path: Path, x, y, max_w, max_h, caption=None):
    if not path.exists():
        rect(slide, x, y, max_w, max_h, fill=LIGHT_GREY, line=GREY_TINT)
        text(slide, x, y + max_h / 2 - 0.15, max_w, 0.3,
             f"{path.name} not found - run the appraisal export first",
             size=10, color=SLATE, align=PP_ALIGN.CENTER)
        return None
    from PIL import Image
    with Image.open(path) as im:
        iw, ih = im.size
    scale = min(max_w / iw, max_h / ih)
    w, h = iw * scale, ih * scale
    left, top = x + (max_w - w) / 2, y + (max_h - h) / 2
    pic = slide.shapes.add_picture(str(path), Inches(left), Inches(top),
                                  Inches(w), Inches(h))
    if caption:
        text(slide, x, top + h + 0.05, max_w, 0.18, caption, size=7.5,
             color=SLATE, italic=True)
    return pic


def header(slide, title, kicker=None):
    if kicker:
        text(slide, MX, 0.4, 9.0, 0.2, kicker.upper(), size=8.5, bold=True,
             color=BLUE)
    text(slide, MX, 0.62, 10.1, 0.52, title, size=21, bold=True, color=NAVY)
    rect(slide, MX, 1.2, 1.1, 0.045, fill=BLUE)
    if LOGO.exists():
        slide.shapes.add_picture(str(LOGO), Inches(10.98), Inches(0.5),
                                 width=Inches(1.62))


def footer(slide, name, number, total=12):
    rect(slide, MX, 7.0, RIGHT - MX, 0.012, fill="D8DCE2")
    text(slide, MX, 7.08, 8.2, 0.18,
         f"ImperialTAG · CIVE70120 Coursework 2 · {name}", size=7.5, color=SLATE)
    text(slide, RIGHT - 2.4, 7.08, 2.4, 0.18, f"{TODAY} · {number}/{total}",
         size=7.5, color=SLATE, align=PP_ALIGN.RIGHT)


def section_label(slide, x, y, label, w=3.0):
    text(slide, x, y, w, 0.18, label.upper(), size=8, bold=True, color=BLUE)


# --------------------------------------------------------------------------- #
# Deck context
# --------------------------------------------------------------------------- #
class Ctx:
    def __init__(self, state: dict, slug: str, run_dir: Path,
                 compare: list[dict] | None = None,
                 compare_slugs: list[str] | None = None):
        self.state = state
        self.slug = slug
        self.run_dir = run_dir
        self.compare = compare or []
        self.compare_slugs = compare_slugs or []
        self.scenario = state["scenario"]
        self.network = state["network"]
        self.demand = state["demand"]
        self.appraisal = state["appraisal"]
        self.assumptions = self.scenario["assumptions"]
        self.values = self.assumptions["values"]
        self.params = self.assumptions["appraisal"]
        self.zones = self.network["zones"]
        self.stations = self.network["stations"]
        self.services = self.network["services"]
        self.name = self.scenario["name"]
        self.npv = self.appraisal["npv"]
        self.vfm = self.appraisal["vfm"]
        self.mc = self.appraisal["monte_carlo"]
        self.tornado = self.appraisal["tornado"]
        self.sdi = self.appraisal["sdi"]
        self.boroughs = sorted({z["borough"] for z in self.zones})
        self.scheme_only = [s for s in self.services
                            if s.get("in_scheme") and not s.get("in_base")]
        self.base_only = [s for s in self.services
                          if s.get("in_base") and not s.get("in_scheme")]
        self.retained = [s for s in self.services
                         if s.get("in_base") and s.get("in_scheme")]
        self.new_stops = [s for s in self.stations
                          if s.get("scheme") and not s.get("base")]
        self.population = sum(z["population"] for z in self.zones)
        self.car_ownership = sum(z["car_ownership"] for z in self.zones) / len(self.zones)
        self.imds = sorted({z["imd_decile"] for z in self.zones})
        self.access = state["accessibility"]
        self.equity = state["equity"]
        self.headways = [s["headway_min"] for s in self.services]
        self.fares = [s["fare"] for s in self.services]
        self.station_modes = sorted({m for s in self.stations for m in s.get("modes", [])})
        self.days = self.assumptions.get("days_per_year", 300)
        self.horizon = self.assumptions["discount"]["horizon_years"]

    def image(self, name: str) -> Path:
        return self.run_dir / name


# --------------------------------------------------------------------------- #
# Slide 1 - Title and executive verdict
# --------------------------------------------------------------------------- #
def slide_title(prs, ctx: Ctx):
    s = new_slide(prs, CREAM)
    if LOGO.exists():
        s.shapes.add_picture(str(LOGO), Inches(MX), Inches(0.62), width=Inches(2.9))
    text(s, MX, 1.55, 9.0, 0.22, "CIVE70120 · COURSEWORK 2 · PANEL PRESENTATION",
         size=9, bold=True, color=BLUE)
    text(s, MX, 1.85, 11.6, 0.85, ctx.name, size=40, bold=True, color=NAVY)
    rect(s, MX, 2.8, 1.4, 0.06, fill=BLUE)
    text(s, MX, 3.0, 11.0, 0.3,
         "DfT Five-Case appraisal and EM-DSS synthesis · Imperial College London",
         size=13.5, color=CHARCOAL)
    text(s, MX, 3.32, 11.0, 0.24,
         "Department of Civil and Environmental Engineering · ImperialTAG",
         size=10, color=SLATE)

    rect(s, MX, 3.85, RIGHT - MX, 1.82, fill=WHITE, line="E2E4E8")
    rect(s, MX, 3.85, 0.09, 1.82, fill=BLUE)
    text(s, MX + 0.28, 3.98, 8.0, 0.2, "EXECUTIVE VERDICT", size=8.5, bold=True,
         color=SLATE)
    rich(s, MX + 0.28, 4.2, 11.4, 0.5,
         [[(f"{ctx.vfm} value for money", NAVY, True),
           (f" at a central BCR of {ctx.npv['bcr']:.2f}", CHARCOAL, False)]],
         size=23)
    text(s, MX + 0.28, 4.75, 11.3, 0.62,
         f"NPV {money(ctx.npv['net_m'])} · benefits {money(ctx.npv['benefits_m'])} "
         f"against costs {money(ctx.npv['costs_m'])} · P(BCR>1) "
         f"{ctx.mc['prob_bcr_gt_1']:.0%} · Hansen accessibility "
         f"{pct(ctx.access['change_pct'], sign=True)} · daily trips "
         f"{thousands(ctx.demand['totals']['trips_delta_daily'])} "
         f"({pct(ctx.appraisal['trips_change_pct'], sign=True)})",
         size=10.5, color=CHARCOAL, line_spacing=1.1)

    cards = [
        ("Benefit-cost ratio", f"{ctx.npv['bcr']:.2f}", "", BLUE),
        ("Net present value", money(ctx.npv["net_m"]), "", NAVY),
        ("Value for money", ctx.vfm, "",
         VFM_STYLE.get(ctx.vfm, (BLUE, BLUE_TINT))[0]),
        ("P(BCR > 1) · FRA", f"{ctx.mc['prob_bcr_gt_1']:.0%}", "", TEAL),
    ]
    cw, gap = 2.87, 0.15
    for i, (label, value, unit, accent) in enumerate(cards):
        kpi(s, MX + i * (cw + gap), 5.98, cw, 0.78, label, value, unit, accent)

    text(s, MX, 7.08, 6.0, 0.18, "ImperialTAG · CIVE70120 Coursework 2", size=7.5,
         color=SLATE)
    text(s, RIGHT - 2.4, 7.08, 2.4, 0.18, TODAY, size=7.5, color=SLATE,
         align=PP_ALIGN.RIGHT)
    return s


# --------------------------------------------------------------------------- #
# Slide 2 - Strategic problem and Manheim A/T/F diagnosis
# --------------------------------------------------------------------------- #
def slide_manheim(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Strategic problem and Manheim diagnosis", "01 · Strategic case")
    footer(s, ctx.name, 2)

    section_label(s, MX, CONTENT_TOP, "The problem")
    text(s, MX, CONTENT_TOP + 0.26, 5.35, 1.0,
         f"{thousands(ctx.population)} residents across {len(ctx.zones)} zones in "
         f"{len(ctx.boroughs)} boroughs. Car ownership averages "
         f"{ctx.car_ownership:.0%}; IMD deciles span {ctx.imds[0]}–{ctx.imds[-1]}.",
         size=10.5, color=CHARCOAL, line_spacing=1.12)
    bullets(s, MX, CONTENT_TOP + 1.12, 5.35, 2.0, [
        ("Base demand ", f"{ctx.demand['totals']['trips_base_daily']/1e6:.2f}m daily trips; "
         f"car share {ctx.demand['mode_share_base']['car']:.1%} in the do-minimum."),
        ("The gap ", f"{len(ctx.scheme_only)} scheme services and {len(ctx.new_stops)} new "
         "stops are missing from the orbital network, so cross-radial trips route via the centre."),
        ("Accessibility ", f"Hansen index averages {num(ctx.access['hansen_base_mean'],0)} "
         f"in the do-minimum; the scheme lifts it to {num(ctx.access['hansen_scheme_mean'],0)} "
         f"({pct(ctx.access['change_pct'], sign=True)})."),
        ("Car-km ", f"the mode-shift effect changes daily car-km by "
         f"{thousands(ctx.appraisal['car_vkm']['change_daily'])} "
         f"({pct(ctx.appraisal['car_vkm']['change_pct'], 2, sign=True)})."),
    ], size=10)

    rect(s, MX, 5.55, 5.35, 1.3, fill=CREAM, line="EDE6C4")
    text(s, MX + 0.18, 5.65, 5.0, 0.2, "WHAT CHANGES IN THE SCHEME CASE", size=8,
         bold=True, color=BLUE)
    text(s, MX + 0.18, 5.9, 5.0, 0.85,
         f"Do-something package: {', '.join(s['name'] for s in ctx.scheme_only)}. "
         f"Land-use drivers applied: population "
         f"+{ctx.params['land_use_growth']['population_pct']:.0f}%, employment "
         f"+{ctx.params['land_use_growth']['employment_pct']:.0f}%; demand growth "
         f"{ctx.params['demand_growth_pct_per_year']:.1f}%/yr.",
         size=9, color=CHARCOAL, line_spacing=1.08)

    cards = [
        ("A · Activity system", BLUE,
         f"{len(ctx.zones)} zones · population {thousands(ctx.population)} · "
         f"average car ownership {ctx.car_ownership:.0%} · IMD {ctx.imds[0]}–{ctx.imds[-1]}.",
         f"Exogenous drivers: population +{ctx.params['land_use_growth']['population_pct']:.0f}%, "
         f"employment +{ctx.params['land_use_growth']['employment_pct']:.0f}%."),
        ("T · Transport system", MAGENTA,
         f"{len(ctx.services)} services ({sum(1 for x in ctx.services if x['mode']=='rail')} rail, "
         f"{sum(1 for x in ctx.services if x['mode']=='bus')} bus) · headways "
         f"{min(ctx.headways):.0f}–{max(ctx.headways):.0f} min · fares "
         f"£{min(ctx.fares):.2f}–£{max(ctx.fares):.2f} · {len(ctx.stations)} stations, "
         f"{len(ctx.new_stops)} new in the scheme.",
         f"Modes served: {', '.join(ctx.station_modes)}."),
        ("F · Flows", TEAL,
         f"Daily trips {ctx.demand['totals']['trips_base_daily']/1e6:.2f}m → "
         f"{ctx.demand['totals']['trips_scheme_daily']/1e6:.2f}m "
         f"({pct(ctx.appraisal['trips_change_pct'], sign=True)}). Rail "
         f"{ctx.demand['mode_share_base']['rail']:.1%}→{ctx.demand['mode_share_scheme']['rail']:.1%}, "
         f"bus {ctx.demand['mode_share_base']['bus']:.1%}→{ctx.demand['mode_share_scheme']['bus']:.1%}, "
         f"car {ctx.demand['mode_share_base']['car']:.1%}→{ctx.demand['mode_share_scheme']['car']:.1%}.",
         f"Consumer surplus {money(ctx.demand['totals']['consumer_surplus_gbp_day']/1e6, 2)}/day "
         "(Rule of a Half on the log-sum composite cost)."),
    ]
    x, w, y0, h, gap = 6.35, 6.27, CONTENT_TOP, 1.5, 0.12
    for i, (title, accent, body, footnote) in enumerate(cards):
        y = y0 + i * (h + gap)
        rect(s, x, y, w, h, fill=WHITE, line=GREY_TINT)
        rect(s, x, y, 0.07, h, fill=accent)
        text(s, x + 0.2, y + 0.1, w - 0.3, 0.25, title, size=12, bold=True,
             color=accent)
        text(s, x + 0.2, y + 0.4, w - 0.35, 0.7, body, size=9, color=CHARCOAL,
             line_spacing=1.06)
        text(s, x + 0.2, y + h - 0.32, w - 0.35, 0.24, footnote, size=8,
             color=SLATE, italic=True)
    text(s, 6.35, 6.5, 6.27, 0.35,
         "Manheim equilibrium: A ⇄ T ⇄ F. This appraisal fixes A (exogenous growth) "
         "and solves F on a static OD matrix - the induced-development channel is the "
         "principal boundary (see panel guide, section c).",
         size=8, color=SLATE, italic=True, line_spacing=1.05)
    return s


# --------------------------------------------------------------------------- #
# Slide 3 - Stage 1 option long-list and sifting
# --------------------------------------------------------------------------- #
def slide_sifting(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Stage 1 option long-list and sifting", "02 · Options")
    footer(s, ctx.name, 3)

    text(s, MX, CONTENT_TOP - 0.02, 8.0, 0.3,
         "Long-list = every service in the scenario network. The sift retains the "
         "do-minimum, carries scheme-only options forward and records why.",
         size=9.5, color=CHARCOAL)

    rows = [["Option", "Mode", "Headway", "Fare", "Base", "Scheme", "Sift outcome"]]
    for svc in ctx.services:
        if svc.get("in_base") and svc.get("in_scheme"):
            outcome = "Retained · do-minimum"
        elif svc.get("in_scheme"):
            outcome = "Carried forward · scheme"
        elif svc.get("in_base"):
            outcome = "Screened out"
        else:
            outcome = "Not in appraisal"
        rows.append([
            svc["name"], svc["mode"].title(), f"{svc['headway_min']:.0f} min",
            f"£{svc['fare']:.2f}", "●" if svc.get("in_base") else "–",
            "●" if svc.get("in_scheme") else "–", outcome,
        ])
    add_table(s, rows, MX, CONTENT_TOP + 0.4, 7.55,
              col_widths=[2.45, 0.62, 0.72, 0.62, 0.55, 0.68, 1.91],
              font_size=8.5, header_size=8, row_height=0.31, header_height=0.3,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.CENTER, PP_ALIGN.RIGHT,
                      PP_ALIGN.RIGHT, PP_ALIGN.CENTER, PP_ALIGN.CENTER,
                      PP_ALIGN.LEFT])

    # Sift funnel
    x = 8.55
    section_label(s, x, CONTENT_TOP + 0.35, "Sift funnel", w=3.9)
    funnel = [
        ("Long-list", str(len(ctx.services)), BLUE),
        ("Do-minimum retained", str(len(ctx.retained)), NAVY),
        ("Scheme options", str(len(ctx.scheme_only)), MAGENTA),
        ("Do-something package", "1", TEAL),
    ]
    for i, (label, value, accent) in enumerate(funnel):
        y = CONTENT_TOP + 0.65 + i * 0.62
        rect(s, x, y, 4.05, 0.5, fill=WHITE, line=GREY_TINT)
        rect(s, x, y, 0.06, 0.5, fill=accent)
        text(s, x + 0.16, y + 0.12, 2.7, 0.25, label, size=9.5, color=CHARCOAL)
        text(s, x + 3.2, y + 0.08, 0.7, 0.3, value, size=14, bold=True,
             color=accent, align=PP_ALIGN.RIGHT)

    # Comparison when --compare is supplied
    y = CONTENT_TOP + 3.25
    section_label(s, x, y, "Cross-option comparison", w=3.9)
    if ctx.compare:
        rows = [["Option", "BCR", "NPV £m", "VfM", "Access Δ"]]
        for label, st in [(ctx.name, ctx.state)] + [
                (c["scenario"]["name"], c) for c in ctx.compare]:
            rows.append([
                label[:26], f"{st['appraisal']['npv']['bcr']:.2f}",
                f"{st['appraisal']['npv']['net_m']:,.0f}",
                st["appraisal"]["vfm"],
                pct(st["accessibility"]["change_pct"], sign=True),
            ])
        add_table(s, rows, x, y + 0.25, 4.05,
                  col_widths=[1.55, 0.55, 0.75, 0.7, 0.5],
                  font_size=8, header_size=7.5, row_height=0.28,
                  aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT,
                          PP_ALIGN.LEFT, PP_ALIGN.RIGHT])
    else:
        rect(s, x, y + 0.25, 4.05, 0.9, fill=LIGHT_GREY, line=GREY_TINT)
        text(s, x + 0.15, y + 0.38, 3.75, 0.65,
             "Single-option run. Add --compare <slug2> <slug3> to place three "
             "options side by side on this slide.", size=8.5, color=SLATE,
             italic=True)

    text(s, MX, 6.35, 11.9, 0.45,
         f"Sift result: {len(ctx.retained)} do-minimum services retained, "
         f"{len(ctx.scheme_only)} scheme options carried forward, "
         f"{len(ctx.base_only)} options screened out. The do-something package is "
         f"appraised as one network against the do-minimum.",
         size=8.5, color=SLATE, italic=True)
    return s


# --------------------------------------------------------------------------- #
# Slide 4 - Corridor alignment and log-sum accessibility
# --------------------------------------------------------------------------- #
def slide_accessibility(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Corridor alignment and log-sum accessibility", "03 · Accessibility")
    footer(s, ctx.name, 4)

    add_image(s, ctx.image("map.png"), MX, CONTENT_TOP, 8.3, 3.55,
              caption="map.png - network and corridor alignment, do-something case")

    # Corridor facts under the map
    scheme_names = ", ".join(f"{x['name']} ({x['mode']}, {x['headway_min']:.0f} min)"
                             for x in ctx.scheme_only)
    text(s, MX, 5.35, 8.3, 0.55,
         f"Scheme services: {scheme_names}. {len(ctx.new_stops)} new stops, "
         f"{len(ctx.stations)} stations and {len(ctx.services)} services in the network.",
         size=9, color=CHARCOAL, line_spacing=1.08)
    rect(s, MX, 6.0, 8.3, 0.8, fill=CREAM, line="EDE6C4")
    text(s, MX + 0.15, 6.1, 8.0, 0.2, "LOG-SUM COMPOSITE COST", size=8, bold=True,
         color=BLUE)
    text(s, MX + 0.15, 6.32, 8.0, 0.4,
         f"C_ij = -(1/β) ln Σ_k exp(-λ c_ijk), with β = {ctx.values['logsum_beta']} "
         f"and λ = {ctx.values['logit_lambda']}. Hansen accessibility uses "
         f"β = {ctx.values['hansen_beta']}.",
         size=8.5, color=CHARCOAL)

    # Right column KPIs
    x, w = 9.3, 3.32
    stats = [
        ("Hansen · do-minimum", num(ctx.access["hansen_base_mean"], 0), ""),
        ("Hansen · do-something", num(ctx.access["hansen_scheme_mean"], 0), ""),
        ("Accessibility change", pct(ctx.access["change_pct"], sign=True), ""),
    ]
    for i, (label, value, unit) in enumerate(stats):
        kpi(s, x, CONTENT_TOP + i * 0.72, w, 0.64, label, value, unit,
            accent=BLUE if i < 2 else DARK_GREEN)

    section_label(s, x, CONTENT_TOP + 2.3, "Top zones by monetised benefit", w=w)
    ranked = sorted(ctx.zones, key=lambda z: z["benefit_m"], reverse=True)[:6]
    rows = [["Zone", "Benefit £m", "Hansen Δ"]]
    for z in ranked:
        delta = ((z["hansen_scheme"] / z["hansen_base"] - 1) * 100
                 if z["hansen_base"] else 0.0)
        rows.append([z["name"][:18], f"{z['benefit_m']:,.1f}", pct(delta, 0, sign=True)])
    add_table(s, rows, x, CONTENT_TOP + 2.55, w,
              col_widths=[1.62, 0.95, 0.75], font_size=8, header_size=7.5,
              row_height=0.27,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])
    text(s, x, 6.55, w, 0.3,
         "Percentage access changes are unstable where the base index is near zero; "
         "Hansen ratios and monetised benefits are the robust ranking.",
         size=7.5, color=SLATE, italic=True, line_spacing=1.0)
    return s


# --------------------------------------------------------------------------- #
# Slide 5 - Demand engine
# --------------------------------------------------------------------------- #
def slide_demand(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Demand engine: category analysis, mode shift and WP1/WP2",
           "04 · Demand")
    footer(s, ctx.name, 5)

    totals = ctx.demand["totals"]
    cards = [
        ("Trips · do-minimum", f"{totals['trips_base_daily']/1e6:.2f}m", BLUE),
        ("Trips · do-something", f"{totals['trips_scheme_daily']/1e6:.2f}m", NAVY),
        ("Daily change", f"+{thousands(totals['trips_delta_daily'])}", TEAL),
        ("Consumer surplus", f"{money(totals['consumer_surplus_gbp_day']/1e6, 2)}/day", MAGENTA),
    ]
    cw = 2.87
    for i, (label, value, accent) in enumerate(cards):
        kpi(s, MX + i * (cw + 0.15), CONTENT_TOP, cw, 0.64, label, value, accent=accent)

    # Category (purpose) analysis
    section_label(s, MX, CONTENT_TOP + 0.85, "Category analysis by purpose", w=6.4)
    rows = [["Purpose", "Base trips", "Scheme", "Δ %", "CS £/day"]]
    for purpose, data in ctx.demand["purposes"].items():
        delta = (data["trips_scheme"] / data["trips_base"] - 1) * 100
        rows.append([purpose.title(), thousands(data["trips_base"]),
                     thousands(data["trips_scheme"]), pct(delta, sign=True),
                     f"{data['consumer_surplus_gbp_day']:,.0f}"])
    add_table(s, rows, MX, CONTENT_TOP + 1.1, 6.45,
              col_widths=[1.25, 1.4, 1.25, 0.85, 1.7], font_size=8.5,
              header_size=8, row_height=0.28,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT,
                      PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])
    text(s, MX, CONTENT_TOP + 2.3, 6.45, 0.3,
         "Trip totals scale with the land-use growth applied to origin totals; the "
         "logit moves shares, not the OD total.", size=7.5, color=SLATE, italic=True)

    # Mode shift
    section_label(s, 7.55, CONTENT_TOP + 0.85, "Mode shift (aggregate)", w=5.0)
    rows = [["Mode", "Base share", "Scheme share", "Δ pp"]]
    for mode in ctx.demand["modes"]:
        b = ctx.demand["mode_share_base"][mode]
        h = latest_share_table(ctx.state)[mode]
        rows.append([mode.title(), f"{b:.1%}", f"{h:.1%}", f"{(h - b) * 100:+.2f}"])
    add_table(s, rows, 7.55, CONTENT_TOP + 1.1, 5.07,
              col_widths=[1.3, 1.25, 1.35, 1.17], font_size=8.5, header_size=8,
              row_height=0.28,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT],
              signed=True)
    text(s, 7.55, CONTENT_TOP + 2.3, 5.07, 0.45,
         "Aggregate shares are composition-sensitive: the scheme OD matrix carries "
         "land-use growth, so a share can move against the conditional logit effect. "
         "The conditional shift is P1/P0 per OD cell (M2.1).",
         size=7.5, color=SLATE, italic=True, line_spacing=1.0)

    # WP1 / WP2
    max_err = max(e for p in ctx.demand["purposes"].values()
                  for e in p["furness_error"].values())
    max_iter = max(i for p in ctx.demand["purposes"].values()
                   for i in p["furness_iterations"].values())
    shares = ctx.values["purpose_shares"]
    purposes_txt = ", ".join(f"{k} {v:.0%}" for k, v in shares.items())

    cards = [
        ("WP1 · Demand estimation", "Doubly constrained gravity with log-sum "
         f"impedance (λg = {ctx.values['gravity_lambda']}); Furness IPF converges to "
         f"max error {max_err:.1e} within {max_iter} iterations; purpose shares {purposes_txt}.",
         "Outputs: O/D matrices, mode shares, consumer surplus"),
        ("WP2 · Network assignment", "Generalised cost c = money + VoT × (in-vehicle "
         "+ 2×walk + 2×wait + 8×interchange). M2.1 incremental logit ΔP ∝ P0·exp(-λΔc), "
         f"λ = {ctx.values['logit_lambda']}, normalised to sum to one.",
         "Outputs: Δ costs, Δ mode shares, Δ car-km, user benefits"),
    ]
    y, h = 4.45, 1.75
    for i, (title, body, foot) in enumerate(cards):
        x, w = MX + i * (6.0 + 0.15), 6.0
        rect(s, x, y, w, h, fill=WHITE, line=GREY_TINT)
        rect(s, x, y, 0.07, h, fill=BLUE if i == 0 else MAGENTA)
        text(s, x + 0.2, y + 0.12, w - 0.3, 0.25, title, size=12, bold=True,
             color=BLUE if i == 0 else MAGENTA)
        text(s, x + 0.2, y + 0.45, w - 0.35, 0.95, body, size=9, color=CHARCOAL,
             line_spacing=1.08)
        text(s, x + 0.2, y + h - 0.32, w - 0.35, 0.22, foot, size=8, color=SLATE,
             italic=True)
    return s


# --------------------------------------------------------------------------- #
# Slide 6 - Economic case: AST, TEE, AMCB
# --------------------------------------------------------------------------- #
def slide_economic(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Economic case: AST, TEE and AMCB", "05 · Economic case")
    footer(s, ctx.name, 6)

    app = ctx.appraisal
    ext = app["externality_m"]
    env_total = ext["ghg"] + ext["air_quality"] + ext["noise"]
    road_total = ext["congestion"] + ext["accidents"]
    pa_total = app["public_accounts"]["total"]["total"]
    sdi_scores = [v for row in ctx.sdi["matrix"] for v in row]
    pos = sum(1 for v in sdi_scores if v > 0)
    neg = sum(1 for v in sdi_scores if v < 0)
    exchequer_fill = CRIMSON if pa_total < 0 else DARK_GREEN
    _ = exchequer_fill  # colour is carried by the signed table rule

    # AST (condensed from state.json appraisal fields)
    section_label(s, MX, CONTENT_TOP, "Appraisal Summary Table (AST)", w=6.2)
    rows = [
        ["Impact area", "Assessment", "£m PV"],
        ["Economy · business users", "Lower generalised costs incl. working time",
         f"+{app['user_benefits_m']['business']:,.1f}"],
        ["Social · commuting & other", "Commuter and leisure user benefits",
         f"+{app['user_benefits_m']['commute'] + app['user_benefits_m']['leisure']:,.1f}"],
        ["Environment · GHG/air/noise", "From car vehicle-km", f"+{env_total:,.1f}"],
        ["Environment · congestion/accidents", "Road externalities", f"+{road_total:,.1f}"],
        ["Accessibility · affordability · severance",
         f"Hansen {pct(ctx.access['change_pct'], sign=True)} · fare "
         f"{fare_pct(app['fare_change_pct'])} · {len(ctx.equity['flags'])} flags",
         "n/m"],
        ["Public accounts · Exchequer", "Fares, opex and capital grant", f"{pa_total:,.1f}"],
        ["Distributional impacts", f"{pos} beneficial, {neg} adverse SDI scores", "n/m"],
    ]
    add_table(s, rows, MX, CONTENT_TOP + 0.25, 6.0,
              col_widths=[1.95, 2.85, 1.2], font_size=7.5, header_size=7.5,
              row_height=0.28, header_height=0.28, signed=True,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT])

    # TEE
    section_label(s, 6.95, CONTENT_TOP, "Transport Economic Efficiency (TEE)", w=5.7)
    tee = app["tee"]
    rows = [["Line item", "Business", "Commuter", "Leisure", "Total"]]
    for row in tee["rows"]:
        rows.append([row["line_item"], f"{row['business']:,.1f}",
                     f"{row['commuter']:,.1f}", f"{row['leisure']:,.1f}",
                     f"{row['total']:,.1f}"])
    t = tee["total"]
    rows.append(["Total", f"{t['business']:,.1f}", f"{t['commuter']:,.1f}",
                 f"{t['leisure']:,.1f}", f"{t['total']:,.1f}"])
    add_table(s, rows, 6.95, CONTENT_TOP + 0.25, 5.67,
              col_widths=[1.95, 0.9, 0.98, 0.9, 0.94], font_size=7.5,
              header_size=7.5, row_height=0.3, header_height=0.28,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT,
                      PP_ALIGN.RIGHT, PP_ALIGN.RIGHT], signed=True)

    # AMCB
    section_label(s, MX, 4.28, "Analysis of Monetised Costs and Benefits (AMCB)",
                  w=8.0)
    amcb = app["amcb"]["rows"]
    half = (len(amcb) + 1) // 2
    rows = [["AMCB line", "£m PV", "AMCB line", "£m PV"]]
    for i in range(half):
        left = amcb[i]
        right = amcb[i + half] if i + half < len(amcb) else None
        rows.append([left["category"], f"{left['value_m']:,.1f}",
                     right["category"] if right else "",
                     f"{right['value_m']:,.1f}" if right else ""])
    add_table(s, rows, MX, 4.52, 11.91,
              col_widths=[3.85, 1.15, 3.85, 1.15], font_size=8,
              header_size=7.5, row_height=0.26, header_height=0.26,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT],
              signed=True)

    rect(s, MX, 6.28, 11.91, 0.52, fill=NAVY)
    text(s, MX + 0.2, 6.38, 11.5, 0.32,
         f"PV benefits {money(ctx.npv['benefits_m'])}  -  PV costs "
         f"{money(ctx.npv['costs_m'])}  =  NPV {money(ctx.npv['net_m'])}     "
         f"BCR {ctx.npv['bcr']:.2f}     Value for money: {ctx.vfm}",
         size=11, bold=True, color=WHITE)
    return s


# --------------------------------------------------------------------------- #
# Slide 7 - Risk and uncertainty
# --------------------------------------------------------------------------- #
def slide_risk(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Risk and uncertainty: Monte Carlo FRA and tornado switching values",
           "06 · Risk & uncertainty")
    footer(s, ctx.name, 7)

    mc = ctx.mc
    section_label(s, MX, CONTENT_TOP, "Financial risk analysis (FRA)", w=5.7)
    add_image(s, ctx.image("monte_carlo.png"), MX, CONTENT_TOP + 0.22, 5.6, 2.9)
    rows = [["P5", "P50", "P95", "P(BCR>1)", "Mean"],
            [f"{mc['p5']:.2f}", f"{mc['p50']:.2f}", f"{mc['p95']:.2f}",
             f"{mc['prob_bcr_gt_1']:.0%}", f"{mc['mean_bcr']:.2f}"]]
    add_table(s, rows, MX, CONTENT_TOP + 3.25, 5.6,
              col_widths=[1.12] * 5, font_size=10, header_size=8,
              row_height=0.3, header_height=0.24,
              aligns=[PP_ALIGN.CENTER] * 5)
    text(s, MX, CONTENT_TOP + 3.85, 5.6, 0.8,
         f"{mc['draws']} draws, seed {mc['seed']}. Parameters: VoT "
         f"{mc['parameters']['value_of_time']}, capex {mc['parameters']['capex']}, "
         f"optimism bias {mc['parameters']['optimism_bias']}, demand "
         f"{mc['parameters']['demand']}, opex {mc['parameters']['opex']}.",
         size=7.5, color=SLATE, line_spacing=1.05)

    section_label(s, 6.6, CONTENT_TOP, "Tornado · switching values", w=6.0)
    add_image(s, ctx.image("tornado.png"), 6.6, CONTENT_TOP + 0.22, 6.02, 3.6)
    ranked = sorted(ctx.tornado, key=lambda t: t["swing"], reverse=True)
    top = ranked[0]
    min_bcr = min(min(t["low_bcr"], t["high_bcr"]) for t in ctx.tornado)
    crossed = [t["parameter"] for t in ctx.tornado
               if min(t["low_bcr"], t["high_bcr"]) < 1 <= max(t["low_bcr"], t["high_bcr"])]
    switch_txt = (f"BCR = 1 is crossed inside the tested range for: {', '.join(crossed)}."
                  if crossed else
                  f"No switching value (BCR = 1) is reached inside any tested range; "
                  f"the minimum across all arms is {min_bcr:.2f}.")
    survival_txt = ("The VfM conclusion does not survive every tested arm."
                    if crossed else "The VfM conclusion survives every tested arm.")
    text(s, 6.6, CONTENT_TOP + 3.9, 6.02, 0.75,
         f"Top driver: {top['parameter']} (swing {top['swing']:.2f}, range "
         f"{top['range']}). {switch_txt} Monte Carlo P5 is {mc['p5']:.2f} and the "
         f"weakest tornado arm is {min_bcr:.2f}. {survival_txt}",
         size=8.5, color=CHARCOAL, line_spacing=1.08)
    return s


# --------------------------------------------------------------------------- #
# Slide 8 - LUTM feedback and future mobility
# --------------------------------------------------------------------------- #
def slide_lutm(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Long-term LUTM feedback and future mobility matrix", "07 · Long term")
    footer(s, ctx.name, 8)

    growth = ctx.params["land_use_growth"]
    stats = [
        ("Population growth", f"+{growth['population_pct']:.0f}%", BLUE),
        ("Employment growth", f"+{growth['employment_pct']:.0f}%", MAGENTA),
        ("Demand growth", f"{ctx.params['demand_growth_pct_per_year']:.1f}%/yr", TEAL),
        ("Appraisal horizon", f"{ctx.horizon} yr", NAVY),
    ]
    for i, (label, value, accent) in enumerate(stats):
        kpi(s, MX + i * (2.87 + 0.15), CONTENT_TOP, 2.87, 0.62, label, value,
            accent=accent)

    section_label(s, MX, CONTENT_TOP + 0.85, "Annual profile (discounted £m PV)",
                  w=5.2)
    annual = {a["year"]: a for a in ctx.appraisal["annual"]}
    rows = [["Year", "User benefit", "Revenue", "Opex", "Capex"]]
    for yr in (1, 10, 30, 60):
        a = annual.get(yr)
        if a:
            rows.append([str(yr), f"{a['user_benefit_m']:,.1f}",
                         f"{a['fare_revenue_m']:,.1f}", f"{a['opex_m']:,.1f}",
                         f"{a['capex_m']:,.1f}"])
    add_table(s, rows, MX, CONTENT_TOP + 1.1, 5.3,
              col_widths=[0.7, 1.3, 1.1, 1.0, 1.2], font_size=8.5,
              header_size=8, row_height=0.28,
              aligns=[PP_ALIGN.CENTER, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT,
                      PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])
    disc = ctx.assumptions.get("discount", {})
    if disc.get("schedule"):
        segments = [(float(y), float(r)) for y, r in disc["schedule"]]
    elif "rate_1" in disc:
        segments = [(float(disc.get("switch_year", 30)), float(disc["rate_1"])),
                    (float("inf"), float(disc.get("rate_2", 0.03)))]
    else:  # the 2026 HM Treasury vintage (display only; the engine owns the values)
        segments = [(30.0, 0.03), (75.0, 0.025), (125.0, 0.0225)]
    parts, start = [], 1
    for end, rate in segments:
        end = min(end, float(ctx.horizon))
        if end < start:
            break
        parts.append(f"{rate:.2%} for years {start}-{int(end)}")
        start = int(end) + 1
    text(s, MX, CONTENT_TOP + 2.65, 5.3, 0.5,
         "Discounting: " + " and ".join(parts) + " (HM Treasury Green Book).",
         size=7.5, color=SLATE, italic=True)

    car = ctx.appraisal["car_vkm"]
    rect(s, MX, CONTENT_TOP + 3.25, 5.3, 1.55, fill=CREAM, line="EDE6C4")
    text(s, MX + 0.16, CONTENT_TOP + 3.35, 5.0, 0.2,
         "LUTM FEEDBACK LOOP", size=8, bold=True, color=BLUE)
    text(s, MX + 0.16, CONTENT_TOP + 3.6, 5.0, 1.1,
         "Accessibility ↑ → attractiveness ↑ → development ↑ → demand ↑ → "
         "congestion ↑ → accessibility ↓.\n"
         f"Quantified today: mode-shift car-km {thousands(car['change_daily'])}/day; "
         f"land-use induced car-km +{thousands(car['induced_daily'])}/day; full scheme "
         f"{thousands(car['full_scheme_daily'])}/day. A full equilibrium is a stage-2 test.",
         size=8.5, color=CHARCOAL, line_spacing=1.08)

    section_label(s, 6.35, CONTENT_TOP + 0.85, "Future mobility matrix", w=6.2)
    rows = [
        ["Mechanism", "Treatment", "Evidence in this appraisal", "BCR risk"],
        ["Development (A)", "Exogenous", f"Pop +{growth['population_pct']:.0f}%, emp +{growth['employment_pct']:.0f}% on trip ends", "Downside"],
        ["Relocation (A)", "Not modelled", "Fixed zone centroids and O-D totals", "Medium"],
        ["Induced demand (F)", "Partial", f"Induced car-km +{thousands(car['induced_daily'])}/day", "Medium"],
        ["Mode shift & fares (T)", "Endogenous", f"M2.1 shares; average fare {fare_pct(ctx.appraisal['fare_change_pct'])}", "Low"],
        ["Network capacity (T)", "Sketch", "Headway/speed only; no crowding or reliability", "Medium"],
        ["Future mobility", "Not modelled", "WFH, e-bikes, automation, fare reform", "Up / down"],
    ]
    add_table(s, rows, 6.35, CONTENT_TOP + 1.1, 6.27,
              col_widths=[1.65, 1.0, 2.72, 0.9], font_size=7.5, header_size=7.5,
              row_height=0.42, header_height=0.3,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT])
    return s


# --------------------------------------------------------------------------- #
# Slide 9 - Social and distributional impacts
# --------------------------------------------------------------------------- #
def slide_social(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Social and distributional impacts: 7-point SDI and severance",
           "08 · Social & distributional")
    footer(s, ctx.name, 9)

    sdi = ctx.sdi
    section_label(s, MX, CONTENT_TOP, "7-point SDI matrix", w=8.0)
    rows = [["Group"] + list(sdi["impacts"])]
    colours, fills = {}, {}
    for r, group in enumerate(sdi["groups"]):
        row = [group]
        for c, score in enumerate(sdi["matrix"][r]):
            row.append(f"{score:+d}" if score else "0")
            if score > 0:
                colours[(r + 1, c + 1)] = DARK_GREEN
                fills[(r + 1, c + 1)] = GREEN_TINT
            elif score < 0:
                colours[(r + 1, c + 1)] = CRIMSON
                fills[(r + 1, c + 1)] = RED_TINT
        rows.append(row)
    add_table(s, rows, MX, CONTENT_TOP + 0.25, 8.12,
              col_widths=[1.5] + [0.945] * 7, font_size=8.5, header_size=7.5,
              row_height=0.37, header_height=0.4,
              aligns=[PP_ALIGN.LEFT] + [PP_ALIGN.CENTER] * 7,
              cell_colors=colours, cell_fills=fills)
    text(s, MX, CONTENT_TOP + 3.55, 8.12, 0.25,
         "Scale: -3 large adverse · -2 moderate adverse · -1 slight adverse · 0 neutral "
         "· +1 slight beneficial · +2 moderate beneficial · +3 large beneficial.",
         size=7.5, color=SLATE, italic=True)

    # Equity / severance panel
    x, w = 9.1, 3.52
    equity = ctx.equity
    tiles = [
        ("Flags", str(len(equity["flags"])), CRIMSON if equity["flags"] else DARK_GREEN),
        ("Zones", str(equity["zones_flagged"]), BLUE),
        ("Major", str(equity["major"]), NAVY),
    ]
    for i, (label, value, accent) in enumerate(tiles):
        kpi(s, x + i * 1.2, CONTENT_TOP, 1.12, 0.66, label, value, accent=accent)

    section_label(s, x, CONTENT_TOP + 0.85, "Incidence by deprivation band", w=w)
    bands = [("IMD 1–3 · most deprived", lambda d: d <= 3),
             ("IMD 4–6", lambda d: 4 <= d <= 6),
             ("IMD 7–10", lambda d: d >= 7)]
    rows = [["Band", "Zones", "Pop", "Car own", "Hansen Δ"]]
    for label, test in bands:
        zs = [z for z in ctx.zones if test(z["imd_decile"])]
        if not zs:
            rows.append([label, "0", "–", "–", "–"])
            continue
        pop = sum(z["population"] for z in zs)
        car = sum(z["car_ownership"] for z in zs) / len(zs)
        acc = sum(z["population"] * (z["hansen_scheme"] / z["hansen_base"] - 1)
                  for z in zs if z["hansen_base"]) / max(pop, 1) * 100
        rows.append([label, str(len(zs)), f"{pop/1000:.0f}k", f"{car:.0%}",
                     pct(acc, sign=True)])
    add_table(s, rows, x, CONTENT_TOP + 1.1, w,
              col_widths=[1.28, 0.45, 0.5, 0.6, 0.69], font_size=7.5,
              header_size=7.5, row_height=0.32,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT,
                      PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])

    good = sum(1 for v in (v for row in sdi["matrix"] for v in row) if v > 0)
    bad = sum(1 for v in (v for row in sdi["matrix"] for v in row) if v < 0)
    rect(s, x, CONTENT_TOP + 2.55, w, 1.05, fill=GREEN_TINT if not bad else RED_TINT,
         line=GREY_TINT)
    text(s, x + 0.14, CONTENT_TOP + 2.65, w - 0.28, 0.2,
         "EQUITY VERDICT", size=8, bold=True, color=BLUE)
    text(s, x + 0.14, CONTENT_TOP + 2.9, w - 0.28, 0.6,
         f"{good} beneficial and {bad} adverse group-impact scores; "
         f"{equity['zones_flagged']} vulnerable zones flagged. Affordability scores "
         "are neutral in this run.", size=8.5, color=CHARCOAL, line_spacing=1.05)

    text(s, MX, 6.55, 11.9, 0.3,
         "All seven groups receive the same direction of user-benefit and accessibility "
         "scores; the distributional question is one of magnitude, not sign.",
         size=8.5, color=SLATE, italic=True)
    return s


# --------------------------------------------------------------------------- #
# Slide 10 - Financial and commercial cases
# --------------------------------------------------------------------------- #
def slide_financial(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Financial and commercial cases: public accounts and optimism bias",
           "09 · Financial & commercial")
    footer(s, ctx.name, 10)

    costs = ctx.appraisal["costs_m"]
    pa = ctx.appraisal["public_accounts"]
    revenue = ctx.appraisal["revenue_m"]
    opex = costs["opex_m"]
    cover = revenue / opex if opex else 0.0
    net_gov = pa["total"]["total"]

    cards = [
        ("Capex · gross", money(costs["capex_gross_m"]), BLUE),
        ("Optimism bias", f"{ctx.params['optimism_bias_pct']:.0f}%", MAGENTA),
        ("Capex · incl. OB", money(costs["capex_total_m"]), NAVY),
        ("Opex · PV", money(opex), TEAL),
        ("Fare revenue · PV", money(revenue), DARK_GREEN),
        ("Central gov. net", money(net_gov), CRIMSON if net_gov < 0 else DARK_GREEN),
    ]
    cw = 1.86
    for i, (label, value, accent) in enumerate(cards):
        kpi(s, MX + i * (cw + 0.15), CONTENT_TOP, cw, 0.66, label, value, accent=accent)

    section_label(s, MX, CONTENT_TOP + 0.9, "Public accounts (£m PV)", w=6.4)
    rows = [pa["columns"]]
    for row in pa["rows"]:
        rows.append([row["account"], f"{row['capex']:,.1f}", f"{row['opex']:,.1f}",
                     f"{row['fare_revenue']:,.1f}", f"{row['grant']:,.1f}",
                     f"{row['total']:,.1f}"])
    t = pa["total"]
    rows.append(["Total", f"{t['capex']:,.1f}", f"{t['opex']:,.1f}",
                 f"{t['fare_revenue']:,.1f}", f"{t['grant']:,.1f}",
                 f"{t['total']:,.1f}"])
    add_table(s, rows, MX, CONTENT_TOP + 1.15, 6.55,
              col_widths=[2.15, 0.88, 0.83, 1.0, 0.72, 0.97], font_size=8,
              header_size=7.5, row_height=0.3, header_height=0.3,
              aligns=[PP_ALIGN.LEFT] + [PP_ALIGN.RIGHT] * 5, signed=True)

    # Commercial case
    x, w = 7.55, 5.07
    section_label(s, x, CONTENT_TOP + 0.9, "Commercial case", w=w)
    rect(s, x, CONTENT_TOP + 1.15, w, 2.1, fill=WHITE, line=GREY_TINT)
    rect(s, x, CONTENT_TOP + 1.15, 0.07, 2.1, fill=BLUE)
    top_two = " and ".join(t["parameter"] for t in
                          sorted(ctx.tornado, key=lambda t: t["swing"], reverse=True)[:2])
    funding_line = (
        f"central government net position {money(net_gov)}; no grant line is "
        "drawn, so the gap sits with the Exchequer." if net_gov < 0 else
        f"central government net position {money(net_gov)}; fares and opex more "
        "than cover capital, so no grant is required.")
    bullets(s, x + 0.2, CONTENT_TOP + 1.28, w - 0.35, 1.9, [
        ("Operator economics: ", f"fare revenue covers {cover:.0%} of opex PV "
         f"({money(revenue)} vs {money(opex)})."),
        ("Public funding: ", funding_line),
        ("Fares: ", f"average fare change {fare_pct(ctx.appraisal['fare_change_pct'])}; "
         "no third-party revenue or land-value capture is assumed."),
        ("Commercial risk: ", f"{top_two} are the dominant tornado arms."),
    ], size=8.5, gap=4)

    section_label(s, x, CONTENT_TOP + 3.45, "Optimism bias vs FRA", w=w)
    ob_arm = next((t2 for t2 in ctx.tornado if t2["parameter"] == "Optimism bias"), None)
    if ob_arm:
        text(s, x, CONTENT_TOP + 3.7, w, 0.85,
             f"Deterministic OB {ctx.params['optimism_bias_pct']:.0f}% "
             f"({money(costs['optimism_bias_m'])} on capex) is the Green Book central "
             f"uplift. The FRA samples OB Uniform(20%, 60%): the BCR moves "
             f"{ob_arm['low_bcr']:.2f} (20%) → {ob_arm['high_bcr']:.2f} (60%), a swing of "
             f"{ob_arm['swing']:.2f}. Reference Class Forecasting is the next evidence "
             f"step for the capex distribution.",
             size=8.5, color=CHARCOAL, line_spacing=1.08)

    text(s, MX, 6.55, 11.9, 0.3,
         f"Price base {ctx.appraisal['price_base']} · {ctx.days} days/year · "
         f"{ctx.horizon}-year appraisal · discounting per HM Treasury Green Book.",
         size=8, color=SLATE, italic=True)
    return s


# --------------------------------------------------------------------------- #
# Slide 11 - Management case and stakeholders
# --------------------------------------------------------------------------- #
def slide_management(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "Management case and stakeholder alignment",
           "10 · Management case")
    footer(s, ctx.name, 11)

    facts = [
        ("Construction", f"{ctx.params['construction_years']} yr", BLUE),
        ("Ramp-up", " / ".join(f"{r:.0%}" for r in ctx.params["ramp_up"]), MAGENTA),
        ("Appraisal", f"{ctx.horizon} yr", TEAL),
        ("Price base", str(ctx.appraisal["price_base"]), NAVY),
    ]
    for i, (label, value, accent) in enumerate(facts):
        kpi(s, MX + i * (2.87 + 0.15), CONTENT_TOP, 2.87, 0.6, label, value,
            accent=accent)

    short_boroughs = ", ".join(ctx.boroughs[:3]) + (
        f" +{len(ctx.boroughs) - 3}" if len(ctx.boroughs) > 3 else "")
    rows = [
        ["Stakeholder", "Stake", "Position", "Mitigation"],
        ["DfT / HM Treasury", "Value for money, fiscal cost",
         f"Supportive: {ctx.vfm} VfM", "Five-case assurance; RCF cross-check"],
        ["TfL / incumbent operators", "Revenue, capacity, abstraction",
         "Mixed: revenue gain, abstraction risk", "Revenue share; timetable integration"],
        [f"London boroughs ({short_boroughs})", "Development, severance, streets",
         "Conditional support", "Station co-design; S106 / CIL"],
        ["Residents and users", "Access, fares, noise",
         f"Net beneficial (SDI {sum(sum(r) for r in ctx.sdi['matrix']):+d})",
         "Consultation; fare policy; mitigation"],
        ["Developers / Opportunity Areas", "Land value uplift",
         "Strong support", "Land-value capture negotiation"],
    ]
    section_label(s, MX, CONTENT_TOP + 0.85, "Stakeholder alignment", w=7.5)
    add_table(s, rows, MX, CONTENT_TOP + 1.1, 7.55,
              col_widths=[2.0, 1.65, 1.9, 2.0], font_size=7.5, header_size=7.5,
              row_height=0.44, header_height=0.3,
              aligns=[PP_ALIGN.LEFT] * 4)

    x, w = 8.55, 4.07
    section_label(s, x, CONTENT_TOP + 0.85, "Dissent register", w=w)
    rect(s, x, CONTENT_TOP + 1.1, w, 3.05, fill=CREAM, line="EDE6C4")
    text(s, x + 0.16, CONTENT_TOP + 1.22, w - 0.3, 0.2,
         "OBJECTION → RESPONSE", size=8, bold=True, color=BLUE)
    bullets(s, x + 0.16, CONTENT_TOP + 1.5, w - 0.32, 2.55, [
        ("IIA is wrong for overlapping corridors. ",
         "Nested logit / spatial GEV sensitivity in stage 2; cross-elasticities reported now."),
        ("Rule of a Half understates benefits with income effects. ",
         "Log-sum CV with income adjustment as a bound."),
        ("Static OD ignores dependent development. ",
         "LUTM stage-2 test; the induced-demand channel is already quantified."),
        ("Monte Carlo is not evidence. ",
         "RCF capex distribution as the cross-check."),
    ], size=8.5, gap=5, bullet_color=NAVY)

    rect(s, MX, 6.15, 11.91, 0.6, fill=NAVY)
    text(s, MX + 0.2, 6.26, 11.5, 0.4,
         f"Assurance: OBC and FBC gates. This sketch model informs option selection and "
         f"early VfM - it is not the statutory business case.",
         size=10, bold=True, color=WHITE)
    return s


# --------------------------------------------------------------------------- #
# Slide 12 - EM-DSS synthesis and recommendation
# --------------------------------------------------------------------------- #
def mcda_scores(ctx: Ctx):
    bcr = ctx.npv["bcr"]
    econ = 5 if bcr >= 2.5 else 4 if bcr >= 2 else 3 if bcr >= 1.5 else 2 if bcr >= 1 else 1
    scores = [v for row in ctx.sdi["matrix"] for v in row]
    pos = sum(1 for v in scores if v > 0)
    neg = sum(1 for v in scores if v < 0)
    frac = pos / max(len(scores), 1)
    dist = (5 if frac >= 0.6 and neg == 0 else 4 if frac >= 0.4 and neg == 0
            else 3 if neg == 0 else 2 if neg <= 2 else 1)
    acc_pct = ctx.access["change_pct"]
    acc = (5 if acc_pct >= 20 else 4 if acc_pct >= 10 else 3 if acc_pct >= 3
           else 2 if acc_pct > 0 else 1)
    ext = ctx.appraisal["externality_m"]["total"]
    env = 5 if ext > 10 else 4 if ext > 0 else 3 if ext == 0 else 2
    capex = ctx.appraisal["costs_m"]["capex_total_m"]
    dlv = (5 if capex <= 100 else 4 if capex <= 500 else 3 if capex <= 1500
           else 2 if capex <= 3000 else 1)
    return [
        ("Economy (BCR)", 0.30, econ),
        ("Distribution (SDI)", 0.20, dist),
        ("Accessibility", 0.20, acc),
        ("Environment", 0.15, env),
        ("Deliverability", 0.15, dlv),
    ]


def slide_synthesis(prs, ctx: Ctx):
    s = new_slide(prs)
    header(s, "EM-DSS synthesis: CBA + FRA + MCDA and final recommendation",
           "11 · Synthesis & recommendation")
    footer(s, ctx.name, 12)

    cards = [("CBA", BLUE), ("FRA", MAGENTA), ("MCDA", TEAL)]
    w = 3.87
    for i, (label, accent) in enumerate(cards):
        x = MX + i * (w + 0.15)
        rect(s, x, CONTENT_TOP, w, 2.7, fill=WHITE, line=GREY_TINT)
        rect(s, x, CONTENT_TOP, w, 0.06, fill=accent)
        text(s, x + 0.18, CONTENT_TOP + 0.16, w - 0.3, 0.3, label, size=13,
             bold=True, color=accent)

    # CBA card
    x = MX
    rich(s, x + 0.18, CONTENT_TOP + 0.55, w - 0.3, 0.6,
         [[(f"{ctx.npv['bcr']:.2f}", NAVY, True), (" BCR", SLATE, False)]], size=30)
    fg, bg = VFM_STYLE.get(ctx.vfm, (BLUE, BLUE_TINT))
    chip(s, x + 0.18, CONTENT_TOP + 1.15, 1.35, 0.28, ctx.vfm, fg=fg, bg=bg, size=8.5)
    rich(s, x + 0.18, CONTENT_TOP + 1.55, w - 0.3, 1.0, [
        [("NPV  ", SLATE, False), (money(ctx.npv["net_m"]), CHARCOAL, True)],
        [("Benefits  ", SLATE, False), (money(ctx.npv["benefits_m"]), CHARCOAL, True)],
        [("Costs  ", SLATE, False), (money(ctx.npv["costs_m"]), CHARCOAL, True)],
    ], size=9.5, space_after=3)

    # FRA card
    x = MX + w + 0.15
    rich(s, x + 0.18, CONTENT_TOP + 0.55, w - 0.3, 0.6,
         [[(f"{ctx.mc['p5']:.2f}", NAVY, True), (" P5 BCR", SLATE, False)]], size=30)
    ranked = sorted(ctx.tornado, key=lambda t: t["swing"], reverse=True)
    min_bcr = min(min(t["low_bcr"], t["high_bcr"]) for t in ctx.tornado)
    rich(s, x + 0.18, CONTENT_TOP + 1.15, w - 0.3, 1.45, [
        [("P50 / P95  ", SLATE, False), (f"{ctx.mc['p50']:.2f} / {ctx.mc['p95']:.2f}", CHARCOAL, True)],
        [("P(BCR>1)  ", SLATE, False), (f"{ctx.mc['prob_bcr_gt_1']:.0%}", CHARCOAL, True)],
        [("Top driver  ", SLATE, False), (f"{ranked[0]['parameter']} ({ranked[0]['swing']:.2f})", CHARCOAL, True)],
        [("Min arm BCR  ", SLATE, False), (f"{min_bcr:.2f}", CHARCOAL, True)],
    ], size=9.5, space_after=3)

    # MCDA card
    x = MX + 2 * (w + 0.15)
    scores = mcda_scores(ctx)
    weighted = sum(weight * score for _, weight, score in scores)
    rows = [["Criterion", "Wt", "Score"]]
    for label, weight, score in scores:
        rows.append([label, f"{weight:.2f}", f"{score}/5"])
    rows.append(["Weighted score", "1.00", f"{weighted:.2f}"])
    add_table(s, rows, x + 0.18, CONTENT_TOP + 0.55, w - 0.36,
              col_widths=[1.9, 0.55, 0.75], font_size=8, header_size=7.5,
              row_height=0.26, header_height=0.24,
              aligns=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT])

    # Recommendation
    bcr, p5 = ctx.npv["bcr"], ctx.mc["p5"]
    if bcr >= 2.5 and p5 >= 1:
        rec = "Proceed to Outline Business Case"
    elif bcr >= 1.5 and p5 >= 1:
        rec = "Proceed to Outline Business Case with conditions"
    elif bcr >= 1:
        rec = "Optimise before submitting the Outline Business Case"
    else:
        rec = "Re-scope before the Outline Business Case"
    rect(s, MX, 4.42, 11.91, 1.15, fill=NAVY)
    text(s, MX + 0.25, 4.54, 11.4, 0.2, "FINAL RECOMMENDATION", size=8.5,
         bold=True, color="BFC8FF")
    text(s, MX + 0.25, 4.76, 11.4, 0.45, rec, size=24, bold=True, color=WHITE)
    text(s, MX + 0.25, 5.22, 11.4, 0.26,
         f"Central BCR {bcr:.2f} · P5 {p5:.2f} · weighted MCDA {weighted:.2f}/5 · "
         f"{ctx.vfm} value for money", size=9, color="DDE2F0")

    section_label(s, MX, 5.8, "Conditions carried into stage 2", w=8.0)
    bullets(s, MX, 6.05, 11.9, 0.9, [
        "Re-test substitution with nested logit / spatial GEV and report cross-elasticities.",
        "Cross-check Rule of a Half benefits with a log-sum compensating variation including income effects.",
        "Run a LUTM / dependent-development sensitivity and an RCF capex distribution.",
        "Lock the opex envelope and demand assumptions in the commercial case.",
    ], size=9, gap=2)
    return s


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #
SLIDES = [
    slide_title,
    slide_manheim,
    slide_sifting,
    slide_accessibility,
    slide_demand,
    slide_economic,
    slide_risk,
    slide_lutm,
    slide_social,
    slide_financial,
    slide_management,
    slide_synthesis,
]


def resolve_scenario(value: str) -> tuple[dict, str, Path]:
    candidate = Path(value)
    if candidate.suffix.lower() == ".json":
        path = candidate if candidate.is_absolute() else (Path.cwd() / candidate)
    else:
        path = ROOT / "outputs" / value / "state.json"
    if not path.exists():
        raise SystemExit(f"state.json not found for '{value}' (looked at {path})")
    state = json.loads(path.read_text(encoding="utf-8"))
    slug = state["scenario"]["slug"]
    return state, slug, path.parent


def build(args) -> Path:
    state, slug, run_dir = resolve_scenario(args.scenario)
    compare_states, compare_slugs = [], []
    for other in args.compare or []:
        other_state, other_slug, _ = resolve_scenario(other)
        compare_states.append(other_state)
        compare_slugs.append(other_slug)

    ctx = Ctx(state, slug, run_dir, compare_states, compare_slugs)
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    for builder in SLIDES:
        builder(prs, ctx)
    if len(prs.slides) != 12:
        raise SystemExit(f"expected 12 slides, built {len(prs.slides)}")

    out = Path(args.out) if args.out else run_dir / f"{slug}_presentation.pptx"
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(out)

    tables = sum(1 for sl in prs.slides for shp in sl.shapes if shp.has_table)
    pictures = sum(1 for sl in prs.slides for shp in sl.shapes
                   if shp.shape_type == MSO_SHAPE_TYPE.PICTURE)
    print(f"Wrote {out} | slides={len(prs.slides)} tables={tables} images={pictures}")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scenario", required=True,
                        help="scenario slug under outputs/ or a path to a state.json")
    parser.add_argument("--compare", nargs=2, metavar=("SLUG2", "SLUG3"),
                        help="two further scenarios to compare on the sifting slide")
    parser.add_argument("--out", help="output .pptx path "
                        "(default: outputs/<slug>/<slug>_presentation.pptx)")
    build(parser.parse_args())


if __name__ == "__main__":
    main()
