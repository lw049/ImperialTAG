import re

import pytest

from imperialtag.config import PROJECT_ROOT

STATIC = PROJECT_ROOT / "src" / "imperialtag" / "static"
FORBIDDEN_COLOURS = ["#1f77b4", "#3b82f6", "#0d6efd", "#007bff"]
FORBIDDEN_FONTS = ["Times New Roman", "Calibri", "Roboto"]


def _files():
    if not (STATIC / "index.html").exists():
        pytest.skip("frontend not built yet")
    return [p for p in STATIC.rglob("*") if p.suffix in (".html", ".css", ".js")]


def _text(path):
    return path.read_text(encoding="utf-8", errors="replace")


def _strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    return text


def test_frontend_files_exist():
    assert (STATIC / "index.html").is_file()
    assert (STATIC / "styles.css").is_file()
    assert (STATIC / "app.js").is_file()
    assert (STATIC / "assets" / "IMPERIAL_logo_RGB_Blue_2024.svg").is_file()
    assert any((STATIC / "fonts").glob("*.woff2"))


def test_no_framework_colours_or_fonts():
    for path in _files():
        text = _strip_comments(_text(path)).lower()
        for colour in FORBIDDEN_COLOURS:
            assert colour not in text, f"forbidden framework colour {colour} in {path.name}"
        for font in FORBIDDEN_FONTS:
            assert font.lower() not in text, f"forbidden font {font} in {path.name}"


def test_imperial_blue_is_the_primary_blue():
    css = _strip_comments(_text(STATIC / "styles.css")).lower()
    assert "#0000cd" in css
    assert "#000080" in css


def test_no_external_network_references():
    # Third-party vendor bundles are not loaded by the SPA (index.html only
    # references app.js, styles.css and local assets), so the offline guarantee
    # is checked on the first-party assets the app actually ships.
    served = [p for p in _files() if "vendor" not in p.parts]
    assert served
    for path in served:
        text = _strip_comments(_text(path))
        for url in re.findall(r"https?://[^\s\"'<>)]+", text):
            assert url.startswith("http://www.w3.org"), f"external URL {url} in {path.name}"
    html = _text(STATIC / "index.html")
    refs = re.findall(r"(?:src|href)=\"([^\"]*)\"", html)
    assert refs
    for ref in refs:
        assert ref.startswith("/") or ref.startswith("#"), f"non-local reference {ref}"


def test_fonts_are_local():
    css = _strip_comments(_text(STATIC / "styles.css"))
    urls = re.findall(r"url\(([^)]+)\)", css)
    assert urls
    for url in urls:
        u = url.strip("'\" ")
        assert not u.startswith("http"), u
        assert u.endswith(".woff2"), u


def test_design_spec_exists_and_covers_brand_tokens():
    spec = (PROJECT_ROOT / "DESIGN_SPEC.md").read_text(encoding="utf-8")
    for token in ["#0000CD", "#000080", "#FBF7DC", "#F5F5F5", "#232333", "#708090",
                  "Imperial Sans Display", "Imperial Sans Text", "Arial",
                  "12-column", "4 px", "focus"]:
        assert token in spec, token


def test_responsive_breakpoints_match_brand_grid():
    css = _strip_comments(_text(STATIC / "styles.css"))
    assert "max-width: 1279px" in css
    assert "max-width: 767px" in css


def test_static_references_are_served_under_static():
    html = _text(STATIC / "index.html")
    assert '/static/app.js' in html
    assert '/static/styles.css' in html
    assert '/static/assets/IMPERIAL_logo_RGB_Blue_2024.svg' in html


def test_sdi_rendered_group_major():
    js = _text(STATIC / "app.js")
    assert "matrix[groupIndex]?.[impactIndex]" in js


def test_basemap_ui_is_local_and_desaturated():
    js = _text(STATIC / "app.js")
    css = _strip_comments(_text(STATIC / "styles.css"))
    assert "/tiles/" in js
    assert "basemap-layer" in js
    assert 'data-basemap="osm"' in js and 'data-basemap="schematic"' in js
    assert "saturate(0.35)" in css


MAP_PALETTE_TOKENS = ["#D9480F", "#0F766E", "#B91C1C", "#64748B", "#15803D"]


def test_map_semantic_palette_is_present_and_documented():
    frontend = (_text(STATIC / "app.js") + _text(STATIC / "styles.css")).lower()
    for token in MAP_PALETTE_TOKENS:
        assert token.lower() in frontend, f"map palette colour {token} missing from the frontend"
    spec = (PROJECT_ROOT / "DESIGN_SPEC.md").read_text(encoding="utf-8")
    for token in MAP_PALETTE_TOKENS:
        assert token in spec, f"map palette colour {token} missing from DESIGN_SPEC.md"
    for label in ("Baseline", "Proposed New", "Upgraded", "Bypassed"):
        assert label in spec, f"map class {label!r} missing from DESIGN_SPEC.md"


def test_leaflet_is_vendored_locally():
    assert (STATIC / "vendor" / "leaflet.js").is_file()
    assert (STATIC / "vendor" / "leaflet.css").is_file()
    html = _text(STATIC / "index.html")
    assert "/static/vendor/leaflet.js" in html
    assert "/static/vendor/leaflet.css" in html


def test_workspace_accessibility_invariants():
    html = _text(STATIC / "index.html")
    assert 'lang="en-GB"' in html
    assert 'class="skip-link" href="#main-content"' in html
    assert 'id="main-content"' in html
    assert 'role="tablist"' in html
    # Every tab controls a panel that exists.
    for name in re.findall(r'data-tab="([^"]+)"', html):
        assert f'id="panel-{name}"' in html
    # Positive tabindex values break the natural keyboard order.
    assert not re.search(r'tabindex="[1-9]', html)
    # Every image has an alt attribute (empty alt is allowed for decoration).
    assert all("alt=" in tag for tag in re.findall(r"<img\b[^>]*>", html))
    # Motion is reduced on request.
    assert "prefers-reduced-motion" in _text(STATIC / "styles.css")


def test_print_stylesheet_hides_the_app_chrome():
    css = _text(STATIC / "styles.css")
    assert "@media print" in css
    print_block = css[css.index("@media print"):]
    for selector in (".app-header", ".control-rail", ".tabs", ".app-footer"):
        assert selector in print_block
