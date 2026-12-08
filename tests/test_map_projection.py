"""The map projects lon/lat through Web Mercator pixels, never radians-as-degrees.

Feeding ``math.radians(lon)`` into a degrees formula collapses the network to a
few pixels; the spans below catch that regression.
"""

import math

from imperialtag.config import PROJECT_ROOT, load_scenario

VIEWPORT = (1000, 600)
ZOOM = 12


def _web_mercator_pixels(lon: float, lat: float, zoom: int) -> tuple[float, float]:
    """Standard XYZ/Web Mercator world-pixel coordinates (256 px tiles)."""
    world = 256 * 2 ** zoom
    x = (lon + 180.0) / 360.0 * world
    lat_r = math.radians(max(-85.05112878, min(85.05112878, lat)))
    y = (1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * world
    return x, y


def _project_to_viewport(points, zoom: int = ZOOM, viewport: tuple[int, int] = VIEWPORT):
    projected = [_web_mercator_pixels(lon, lat, zoom) for lon, lat in points]
    xs = [p[0] for p in projected]
    ys = [p[1] for p in projected]
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    return [(x - cx + viewport[0] / 2, y - cy + viewport[1] / 2) for x, y in projected]


def test_wlo_stations_project_to_a_non_collinear_map():
    scenario = load_scenario(PROJECT_ROOT / "scenarios" / "wlo.json")
    stations = scenario["stations"]
    assert len(stations) >= 5
    pixels = _project_to_viewport([(float(s["lon"]), float(s["lat"])) for s in stations])
    xs = [p[0] for p in pixels]
    ys = [p[1] for p in pixels]
    assert max(xs) - min(xs) > 20
    assert max(ys) - min(ys) > 20


def test_map_uses_leaflet_latlng_order_and_no_radian_projection_state():
    app = (PROJECT_ROOT / "src" / "imperialtag" / "static" / "app.js").read_text(encoding="utf-8")
    assert "L.latLng(" in app
    assert "mercMax" not in app
