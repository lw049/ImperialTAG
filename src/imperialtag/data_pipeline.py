"""Data pipeline: download, cache and verify the UK evidence base.

Every dataset goes through :func:`ensure_dataset`, which

1. returns the cached copy if present and valid;
2. otherwise tries the live source (only when ``online=True``), with retries;
3. otherwise writes a deterministic, UK-calibrated fallback.

The manifest (``data/cache/manifest.json``) records source, status, checksum and
record count for every dataset, so a reviewer can see exactly what is real and
what is fallback.  No dataset is ever silently missing.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import random
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from .config import PROJECT_ROOT
from .spatial import NearestIndex, haversine_m

# United Kingdom extent (lon_min, lat_min, lon_max, lat_max), including the
# western isles and Shetland.  Everything defaults to the UK now.
UK_BBOX = (-8.65, 49.86, 1.77, 60.86)
DEFAULT_BBOX = UK_BBOX
USER_AGENT = "ImperialTAG/1.0"
MANIFEST_NAME = "manifest.json"

# The eight UK metros used for detailed (z11-13) tile coverage.  London keeps
# its full extent; the others use city-core boxes so the z13 budget stays near
# the ~450-tile target.
UK_METROS: dict[str, tuple[float, float, float, float]] = {
    "London": (-0.52, 51.28, 0.34, 51.70),
    "Manchester": (-2.30, 53.44, -2.18, 53.51),
    "Birmingham": (-1.94, 52.45, -1.82, 52.52),
    "Leeds": (-1.60, 53.76, -1.48, 53.83),
    "Sheffield": (-1.52, 53.36, -1.40, 53.42),
    "Bristol": (-2.64, 51.43, -2.52, 51.49),
    "Edinburgh": (-3.25, 55.92, -3.13, 55.98),
    "Cardiff": (-3.24, 51.46, -3.12, 51.52),
}

# Offline basemap tiles ------------------------------------------------------
TILE_SIZE = 256
TILE_BBOX = UK_BBOX
TILE_ZOOMS = (6, 7, 8, 11, 12, 13)  # UK overview 6-8, metros 11-13
TILE_WORKERS = 8
TILE_TIMEOUT = 8
TILE_MANIFEST = "manifest.json"
CARTO_TILE_URL = "https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png"
OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------
# Paths and manifest
# ---------------------------------------------------------------------------
def data_dir(root: Path | None = None) -> Path:
    """Cache directory path.  Read paths must not create it."""
    root = root or PROJECT_ROOT
    base = root / "data"
    if root == PROJECT_ROOT and not base.is_dir():
        # A wheel install has no data beside the package: use the cwd.
        base = Path.cwd() / "data"
    return Path(os.environ.get("IMPERIALTAG_DATA", base)) / "cache"


def _manifest_path(root: Path | None = None) -> Path:
    return data_dir(root) / MANIFEST_NAME


def _atomic_write_text(path: Path, text: str) -> None:
    """Write via an unpredictable temp file + replace, so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _portable_path(path: Path) -> str:
    """Repo-relative POSIX path for a manifest entry (portable across machines)."""
    return (path.relative_to(PROJECT_ROOT).as_posix()
            if path.is_relative_to(PROJECT_ROOT) else path.as_posix())


def load_manifest(root: Path | None = None) -> dict:
    p = _manifest_path(root)
    if p.exists():
        try:
            with open(p, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and isinstance(data.get("datasets"), dict):
                return data
        except (OSError, ValueError):
            pass
    # A missing or malformed manifest is rebuilt by the next ensure_dataset call.
    return {"generated": None, "datasets": {}}


def save_manifest(manifest: dict, root: Path | None = None) -> None:
    manifest["generated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _atomic_write_text(_manifest_path(root), json.dumps(manifest, indent=2) + "\n")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_file_normalised(path: Path) -> str:
    """SHA-256 with CRLF folded to LF.

    Text datasets are stored in git with LF line endings and checked out with
    native endings, so the manifest hash is compared on normalised bytes as a
    fallback.  Any non-line-ending change still fails both hashes.
    """
    data = Path(path).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def _matches_manifest_hash(path: Path, expected: str) -> bool:
    """Raw bytes first, then CRLF-folded: text datasets check out with native endings."""
    return sha256_file(path) == expected or sha256_file_normalised(path) == expected


def dataset_path(name: str, root: Path | None = None) -> Path:
    if name == "tiles":
        return _tile_manifest_path(root)
    spec = DATASETS[name]
    return data_dir(root) / spec["filename"]


def is_cached(name: str, root: Path | None = None) -> bool:
    """A dataset is usable when the file exists and matches its manifest hash."""
    if name == "tiles":
        manifest = load_tile_manifest(root)
        return _tiles_present(manifest, root)
    p = dataset_path(name, root)
    if not p.exists() or p.stat().st_size == 0:
        return False
    entry = load_manifest(root)["datasets"].get(name)
    if not entry or not entry.get("sha256"):
        return False
    return _matches_manifest_hash(p, entry["sha256"])


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------
def _http_get(url: str, params: dict | None = None, timeout: int = 60,
              retries: int = 2) -> bytes:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            try:
                import requests  # type: ignore

                r = requests.get(url, params=params, timeout=timeout,
                                 headers={"User-Agent": USER_AGENT})
                r.raise_for_status()
                return r.content
            except ImportError:
                import urllib.parse
                import urllib.request

                req_url = url + ("?" + urllib.parse.urlencode(params) if params else "")
                req = urllib.request.Request(req_url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return resp.read()
        except Exception as exc:  # noqa: BLE001 - retried then re-raised
            last = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"HTTP fetch failed for {url}: {last}")


def _arcgis_query(service: str, bbox: tuple[float, float, float, float],
                  fields: str = "*", extra: str = "", timeout: int = 120,
                  retries: int = 2, geometry: bool = True) -> bytes:
    base = ("https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/"
            f"{service}/FeatureServer/0/query")
    xmin, ymin, xmax, ymax = bbox
    envelope = (
        f"&geometry={xmin},{ymin},{xmax},{ymax}"
        "&geometryType=esriGeometryEnvelope&spatialRel=esriSpatialRelIntersects"
        if geometry else ""
    )
    params = ("?where=1%3D1&outFields=" + fields + "&f=geojson" + envelope + extra)
    return _http_get(base + params, timeout=timeout, retries=retries)


def _arcgis_query_all(service: str, bbox: tuple[float, float, float, float],
                      fields: str = "*", page_size: int = 1000,
                      timeout: int = 120, retries: int = 2,
                      geometry: bool = True) -> dict:
    """Page through the ArcGIS feature service (it caps responses at 2000)."""
    features: list = []
    offset = 0
    while True:
        raw = _arcgis_query(service, bbox, fields, timeout=timeout, retries=retries,
                            geometry=geometry,
                            extra=f"&resultOffset={offset}&resultRecordCount={page_size}")
        page = json.loads(raw)
        batch = page.get("features", [])
        features.extend(batch)
        if len(batch) < page_size or offset > 200000:
            break
        offset += page_size
    return {"type": "FeatureCollection", "features": features}


def _simplify_geojson(raw: bytes, decimals: int = 4) -> dict:
    gj = json.loads(raw)
    if gj.get("type") == "FeatureCollection":
        for feat in gj["features"]:
            geom = feat.get("geometry") or {}
            geom["coordinates"] = _round_coords(geom.get("coordinates"), decimals)
    return gj


def _round_coords(coords: Any, decimals: int) -> Any:
    if isinstance(coords, (int, float)):
        return round(float(coords), decimals)
    if isinstance(coords, list):
        return [_round_coords(c, decimals) for c in coords]
    return coords


def _write_json(path: Path, obj: Any) -> None:
    if path.suffix == ".geojson":
        text = json.dumps(obj, separators=(",", ":"))
    else:
        text = json.dumps(obj, indent=2) + "\n"
    _atomic_write_text(path, text)


# ---------------------------------------------------------------------------
# London calibration constants used by deterministic fallbacks
# ---------------------------------------------------------------------------
# Approximate 2021 Census resident population by borough (rounded, for fallback
# calibration only).  Live Census download is attempted first.
BOROUGH_POPULATION = {
    "City of London": 8600, "Barking and Dagenham": 218000, "Barnet": 389000,
    "Bexley": 247000, "Brent": 340000, "Bromley": 330000, "Camden": 210000,
    "Croydon": 390000, "Ealing": 367000, "Enfield": 330000,
    "Greenwich": 289000, "Hackney": 259000, "Hammersmith and Fulham": 183000,
    "Haringey": 264000, "Harrow": 260000, "Havering": 262000,
    "Hillingdon": 306000, "Hounslow": 287000, "Islington": 216000,
    "Kensington and Chelsea": 143000, "Kingston upon Thames": 168000,
    "Lambeth": 318000, "Lewisham": 301000, "Merton": 215000, "Newham": 351000,
    "Redbridge": 310000, "Richmond upon Thames": 195000, "Southwark": 307000,
    "Sutton": 209000, "Tower Hamlets": 310000, "Waltham Forest": 278000,
    "Wandsworth": 327000, "Westminster": 210000,
}

BOROUGH_CENTROIDS = {
    "City of London": (-0.0922, 51.5156), "Barking and Dagenham": (0.134, 51.5465),
    "Barnet": (-0.2333, 51.6252), "Bexley": (0.1509, 51.4415), "Brent": (-0.2717, 51.5588),
    "Bromley": (0.0546, 51.4039), "Camden": (-0.1426, 51.529), "Croydon": (-0.0986, 51.3714),
    "Ealing": (-0.3089, 51.513), "Enfield": (-0.081, 51.6538), "Greenwich": (0.0547, 51.4892),
    "Hackney": (-0.0855, 51.545), "Hammersmith and Fulham": (-0.2333, 51.4927),
    "Haringey": (-0.1118, 51.6001), "Harrow": (-0.3374, 51.5898), "Havering": (0.2166, 51.5779),
    "Hillingdon": (-0.4479, 51.5352), "Hounslow": (-0.3615, 51.4746),
    "Islington": (-0.1028, 51.5416), "Kensington and Chelsea": (-0.1938, 51.4991),
    "Kingston upon Thames": (-0.3007, 51.4085), "Lambeth": (-0.1167, 51.4607),
    "Lewisham": (-0.0202, 51.4453), "Merton": (-0.1518, 51.4098), "Newham": (0.0464, 51.5255),
    "Redbridge": (0.0783, 51.5901), "Richmond upon Thames": (-0.3007, 51.4478),
    "Southwark": (-0.0768, 51.5035), "Sutton": (-0.1669, 51.3618),
    "Tower Hamlets": (-0.0562, 51.515), "Waltham Forest": (-0.013, 51.5908),
    "Wandsworth": (-0.1908, 51.4567), "Westminster": (-0.1372, 51.4975),
}

OPPORTUNITY_AREAS = [
    ("Barking Riverside", 0.112, 51.522), ("Canada Water", -0.050, 51.497),
    ("Croydon", -0.100, 51.376), ("Earls Court", -0.194, 51.491),
    ("Euston", -0.133, 51.529), ("Harrow & Wealdstone", -0.335, 51.592),
    ("Hays", -0.086, 51.503), ("Heathrow", -0.454, 51.470),
    ("Ilford", 0.070, 51.559), ("Kensal Canalside", -0.219, 51.526),
    ("Lea Valley", -0.017, 51.572), ("Lewisham", -0.014, 51.462),
    ("London Riverside", 0.180, 51.510), ("Old Oak & Park Royal", -0.245, 51.526),
    ("Old Kent Road", -0.062, 51.483), ("Paddington", -0.176, 51.515),
    ("Royal Docks", 0.062, 51.507), ("Southall", -0.378, 51.506),
    ("Thamesmead", 0.075, 51.503), ("Tottenham Court Road", -0.130, 51.516),
    ("Vauxhall Nine Elms", -0.125, 51.483), ("Wandsworth", -0.190, 51.457),
    ("Wembley", -0.278, 51.552), ("White City", -0.224, 51.512),
    ("Wimbledon", -0.205, 51.421), ("Wood Green", -0.108, 51.597),
]

# UK-wide calibration constants ---------------------------------------------
# Major UK cities keyed by name; each entry carries name/lon/lat/population/nation.
# Used by the deterministic UK fallbacks and the place-name search.
UK_CITIES: dict[str, dict[str, Any]] = {
    "London": {"name": "London", "lon": -0.1276, "lat": 51.5072, "population": 8899000, "nation": "England"},
    "Manchester": {"name": "Manchester", "lon": -2.2426, "lat": 53.4808, "population": 553000, "nation": "England"},
    "Birmingham": {"name": "Birmingham", "lon": -1.8904, "lat": 52.4862, "population": 1141000, "nation": "England"},
    "Leeds": {"name": "Leeds", "lon": -1.5497, "lat": 53.8008, "population": 793000, "nation": "England"},
    "Sheffield": {"name": "Sheffield", "lon": -1.4701, "lat": 53.3811, "population": 584000, "nation": "England"},
    "Bristol": {"name": "Bristol", "lon": -2.5879, "lat": 51.4545, "population": 467000, "nation": "England"},
    "Edinburgh": {"name": "Edinburgh", "lon": -3.1883, "lat": 55.9533, "population": 506000, "nation": "Scotland"},
    "Cardiff": {"name": "Cardiff", "lon": -3.1791, "lat": 51.4816, "population": 362000, "nation": "Wales"},
    "Glasgow": {"name": "Glasgow", "lon": -4.2518, "lat": 55.8642, "population": 635000, "nation": "Scotland"},
    "Liverpool": {"name": "Liverpool", "lon": -2.9916, "lat": 53.4084, "population": 496000, "nation": "England"},
    "Newcastle upon Tyne": {"name": "Newcastle upon Tyne", "lon": -1.6178, "lat": 54.9783,
                            "population": 300000, "nation": "England"},
    "Nottingham": {"name": "Nottingham", "lon": -1.1505, "lat": 52.9548, "population": 323000, "nation": "England"},
    "Leicester": {"name": "Leicester", "lon": -1.1332, "lat": 52.6369, "population": 355000, "nation": "England"},
    "Southampton": {"name": "Southampton", "lon": -1.4044, "lat": 50.9097, "population": 253000, "nation": "England"},
    "Portsmouth": {"name": "Portsmouth", "lon": -1.0873, "lat": 50.8198, "population": 208000, "nation": "England"},
    "Oxford": {"name": "Oxford", "lon": -1.2577, "lat": 51.7520, "population": 162000, "nation": "England"},
    "Cambridge": {"name": "Cambridge", "lon": 0.1218, "lat": 52.2053, "population": 145000, "nation": "England"},
    "Brighton": {"name": "Brighton", "lon": -0.1372, "lat": 50.8225, "population": 277000, "nation": "England"},
    "Norwich": {"name": "Norwich", "lon": 1.2974, "lat": 52.6309, "population": 144000, "nation": "England"},
    "York": {"name": "York", "lon": -1.0823, "lat": 53.9590, "population": 202000, "nation": "England"},
    "Belfast": {"name": "Belfast", "lon": -5.9301, "lat": 54.5973, "population": 345000, "nation": "Northern Ireland"},
    "Swansea": {"name": "Swansea", "lon": -3.9436, "lat": 51.6214, "population": 246000, "nation": "Wales"},
    "Aberdeen": {"name": "Aberdeen", "lon": -2.0976, "lat": 57.1497, "population": 228000, "nation": "Scotland"},
    "Dundee": {"name": "Dundee", "lon": -2.9707, "lat": 56.4620, "population": 148000, "nation": "Scotland"},
    "Exeter": {"name": "Exeter", "lon": -3.5339, "lat": 50.7184, "population": 130000, "nation": "England"},
    "Plymouth": {"name": "Plymouth", "lon": -4.1427, "lat": 50.3755, "population": 264000, "nation": "England"},
    "Coventry": {"name": "Coventry", "lon": -1.5108, "lat": 52.4081, "population": 345000, "nation": "England"},
    "Hull": {"name": "Hull", "lon": -0.3360, "lat": 53.7443, "population": 267000, "nation": "England"},
    "Stoke-on-Trent": {"name": "Stoke-on-Trent", "lon": -2.1794, "lat": 53.0027,
                       "population": 259000, "nation": "England"},
    "Wolverhampton": {"name": "Wolverhampton", "lon": -2.1288, "lat": 52.5862,
                      "population": 263000, "nation": "England"},
    "Derby": {"name": "Derby", "lon": -1.4746, "lat": 52.9225, "population": 261000, "nation": "England"},
    "Luton": {"name": "Luton", "lon": -0.4163, "lat": 51.8787, "population": 225000, "nation": "England"},
    "Reading": {"name": "Reading", "lon": -0.9781, "lat": 51.4550, "population": 174000, "nation": "England"},
    "Milton Keynes": {"name": "Milton Keynes", "lon": -0.7594, "lat": 52.0406,
                      "population": 287000, "nation": "England"},
    "Sunderland": {"name": "Sunderland", "lon": -1.3838, "lat": 54.9060, "population": 274000, "nation": "England"},
    "Bradford": {"name": "Bradford", "lon": -1.7594, "lat": 53.7960, "population": 546000, "nation": "England"},
    "Wakefield": {"name": "Wakefield", "lon": -1.4977, "lat": 53.6809, "population": 358000, "nation": "England"},
    "Doncaster": {"name": "Doncaster", "lon": -1.1287, "lat": 53.5228, "population": 311000, "nation": "England"},
    "Ipswich": {"name": "Ipswich", "lon": 1.1480, "lat": 52.0567, "population": 151000, "nation": "England"},
    "Peterborough": {"name": "Peterborough", "lon": -0.2405, "lat": 52.5695,
                     "population": 215000, "nation": "England"},
    "Bournemouth": {"name": "Bournemouth", "lon": -1.8808, "lat": 50.7192,
                    "population": 183000, "nation": "England"},
}

# Simplified UK + Ireland coastline (Natural Earth 1:50m, Douglas-Peucker 0.01 deg).
# Closed rings, lon/lat, used by the offline tile renderer.
UK_COASTLINE: tuple[tuple[tuple[float, float], ...], ...] = (
    ((-2.433, 51.741), (-2.742, 51.581), (-2.979, 51.539), (-3.293, 51.39), (-3.562, 51.414), (-3.763, 51.54), (-3.891, 51.592), (-3.944, 51.598), (-4.115, 51.566), (-4.235, 51.569), (-4.174, 51.627), (-4.091, 51.66), (-4.276, 51.683), (-4.386, 51.741), (-4.601, 51.738), (-4.718, 51.684), (-4.902, 51.626), (-5.125, 51.706), (-5.168, 51.741), (-5.167, 51.808), (-5.201, 51.861), (-5.262, 51.88), (-5.183, 51.95), (-5.088, 51.996), (-4.879, 52.042), (-4.383, 52.197), (-4.149, 52.326), (-4.051, 52.475), (-3.98, 52.542), (-4.048, 52.558), (-4.079, 52.608), (-4.071, 52.659), (-4.039, 52.704), (-4.118, 52.82), (-4.101, 52.915), (-4.356, 52.897), (-4.584, 52.815), (-4.683, 52.806), (-4.681, 52.844), (-4.638, 52.891), (-4.405, 53.014), (-4.328, 53.105), (-4.269, 53.145), (-4.111, 53.219), (-3.764, 53.308), (-3.646, 53.298), (-3.326, 53.347), (-3.098, 53.26), (-3.166, 53.395), (-3.065, 53.427), (-2.919, 53.305), (-2.864, 53.293), (-2.75, 53.31), (-2.913, 53.35), (-2.97, 53.389), (-3.065, 53.513), (-3.059, 53.586), (-2.925, 53.733), (-3.032, 53.774), (-3.045, 53.844), (-3.027, 53.906), (-2.9, 53.961), (-2.862, 54.044), (-2.846, 54.135), (-2.868, 54.177), (-2.994, 54.171), (-3.11, 54.126), (-3.166, 54.128), (-3.322, 54.229), (-3.569, 54.468), (-3.592, 54.564), (-3.465, 54.773), (-3.268, 54.907), (-3.036, 54.953), (-3.434, 54.964), (-3.55, 54.947), (-3.658, 54.893), (-3.783, 54.87), (-3.958, 54.781), (-4.133, 54.779), (-4.208, 54.837), (-4.253, 54.847), (-4.517, 54.758), (-4.818, 54.846), (-4.89, 54.772), (-4.911, 54.689), (-5.032, 54.761), (-5.135, 54.858), (-5.17, 54.918), (-5.173, 54.986), (-5.117, 55.012), (-5.056, 54.988), (-4.965, 55.149), (-4.721, 55.421), (-4.677, 55.501), (-4.684, 55.554), (-4.724, 55.598), (-4.892, 55.699), (-4.872, 55.874), (-4.826, 55.93), (-4.584, 55.939), (-4.844, 56.051), (-4.8, 56.158), (-4.927, 56.028), (-5.093, 55.987), (-5.115, 55.945), (-5.196, 55.929), (-5.215, 55.889), (-5.228, 55.886), (-5.246, 55.929), (-5.247, 56.0), (-5.223, 56.066), (-5.176, 56.117), (-4.997, 56.233), (-5.282, 56.09), (-5.383, 56.019), (-5.419, 55.975), (-5.373, 55.828), (-5.386, 55.77), (-5.556, 55.39), (-5.589, 55.351), (-5.647, 55.327), (-5.731, 55.334), (-5.768, 55.363), (-5.752, 55.443), (-5.681, 55.624), (-5.605, 55.721), (-5.504, 55.802), (-5.574, 55.792), (-5.623, 55.813), (-5.61, 56.055), (-5.555, 56.135), (-5.535, 56.251), (-5.392, 56.515), (-5.329, 56.556), (-5.313, 56.619), (-5.188, 56.758), (-5.652, 56.532), (-5.865, 56.562), (-5.937, 56.606), (-5.969, 56.69), (-6.058, 56.692), (-6.134, 56.707), (-6.133, 56.718), (-6.035, 56.764), (-5.878, 56.78), (-5.731, 56.853), (-5.861, 56.903), (-5.736, 56.961), (-5.591, 57.102), (-5.562, 57.233), (-5.656, 57.334), (-5.795, 57.379), (-5.818, 57.436), (-5.802, 57.468), (-5.757, 57.499), (-5.582, 57.547), (-5.679, 57.572), (-5.715, 57.601), (-5.745, 57.668), (-5.695, 57.778), (-5.608, 57.881), (-5.349, 57.878), (-5.319, 57.904), (-5.29, 57.905), (-5.157, 57.881), (-5.413, 58.07), (-5.351, 58.144), (-5.356, 58.212), (-5.338, 58.239), (-5.008, 58.263), (-5.081, 58.345), (-5.09, 58.385), (-5.067, 58.52), (-5.017, 58.567), (-4.925, 58.588), (-4.81, 58.573), (-4.715, 58.51), (-4.492, 58.568), (-4.433, 58.513), (-4.189, 58.557), (-3.454, 58.617), (-3.259, 58.65), (-3.053, 58.635), (-3.057, 58.589), (-3.11, 58.515), (-3.101, 58.434), (-3.113, 58.409), (-3.212, 58.321), (-3.99, 57.959), (-4.036, 57.852), (-3.907, 57.84), (-3.857, 57.819), (-3.888, 57.787), (-4.078, 57.677), (-4.135, 57.578), (-3.988, 57.581), (-3.403, 57.708), (-3.295, 57.71), (-3.036, 57.672), (-2.856, 57.692), (-2.244, 57.681), (-2.074, 57.702), (-1.962, 57.677), (-1.867, 57.612), (-1.778, 57.494), (-1.781, 57.474), (-1.934, 57.352), (-2.02, 57.259), (-2.09, 57.103), (-2.26, 56.863), (-2.427, 56.731), (-2.501, 56.637), (-2.593, 56.562), (-2.681, 56.514), (-2.775, 56.483), (-3.047, 56.449), (-3.214, 56.384), (-3.31, 56.363), (-2.885, 56.398), (-2.653, 56.318), (-2.674, 56.253), (-2.768, 56.202), (-2.98, 56.194), (-3.178, 56.08), (-3.362, 56.028), (-3.695, 56.063), (-3.789, 56.095), (-3.704, 56.043), (-3.608, 56.016), (-3.049, 55.952), (-2.837, 56.026), (-2.599, 56.027), (-2.147, 55.903), (-1.83, 55.672), (-1.655, 55.57), (-1.61, 55.498), (-1.423, 55.026), (-1.292, 54.774), (-1.232, 54.704), (-1.154, 54.654), (-0.671, 54.504), (-0.37, 54.279), (-0.233, 54.19), (-0.084, 54.118), (-0.156, 54.081), (-0.206, 54.022), (-0.169, 53.942), (0.115, 53.609), (0.036, 53.641), (-0.074, 53.644), (-0.27, 53.737), (-0.461, 53.716), (-0.66, 53.724), (-0.485, 53.694), (-0.294, 53.692), (0.128, 53.468), (0.271, 53.335), (0.356, 53.16), (0.298, 53.081), (0.046, 52.906), (0.28, 52.809), (0.382, 52.825), (0.559, 52.967), (0.704, 52.977), (0.949, 52.953), (1.056, 52.959), (1.271, 52.925), (1.382, 52.894), (1.657, 52.754), (1.716, 52.677), (1.743, 52.579), (1.747, 52.469), (1.647, 52.279), (1.591, 52.12), (1.413, 51.995), (1.317, 51.957), (1.232, 51.971), (1.228, 51.949), (1.274, 51.902), (1.274, 51.845), (1.188, 51.803), (1.101, 51.785), (0.955, 51.808), (0.752, 51.73), (0.898, 51.689), (0.927, 51.647), (0.891, 51.571), (0.799, 51.538), (0.507, 51.501), (0.425, 51.466), (0.528, 51.484), (0.6, 51.468), (0.646, 51.405), (0.687, 51.387), (0.889, 51.36), (1.257, 51.375), (1.415, 51.363), (1.398, 51.182), (1.366, 51.155), (1.044, 51.047), (0.979, 50.972), (0.96, 50.926), (0.772, 50.934), (0.684, 50.886), (0.532, 50.853), (0.3, 50.776), (0.205, 50.763), (-0.204, 50.814), (-0.451, 50.81), (-0.785, 50.765), (-0.871, 50.773), (-1.133, 50.845), (-1.285, 50.857), (-1.416, 50.897), (-1.334, 50.821), (-1.517, 50.747), (-1.601, 50.733), (-1.866, 50.715), (-2.031, 50.725), (-1.962, 50.628), (-2.036, 50.603), (-2.35, 50.637), (-2.395, 50.631), (-2.433, 50.599), (-2.548, 50.616), (-2.777, 50.706), (-2.901, 50.722), (-2.999, 50.717), (-3.405, 50.632), (-3.485, 50.548), (-3.526, 50.428), (-3.584, 50.322), (-3.68, 50.24), (-3.793, 50.229), (-3.9, 50.286), (-4.103, 50.349), (-4.195, 50.393), (-4.297, 50.359), (-4.507, 50.341), (-4.728, 50.29), (-5.01, 50.161), (-5.049, 50.134), (-5.119, 50.038), (-5.225, 50.021), (-5.323, 50.083), (-5.434, 50.104), (-5.551, 50.083), (-5.622, 50.051), (-5.655, 50.077), (-5.656, 50.132), (-5.571, 50.197), (-5.342, 50.246), (-5.142, 50.374), (-5.004, 50.495), (-4.956, 50.523), (-4.894, 50.534), (-4.861, 50.582), (-4.583, 50.776), (-4.523, 50.977), (-4.296, 51.027), (-4.188, 51.189), (-3.842, 51.231), (-3.608, 51.229), (-3.375, 51.197), (-3.136, 51.205), (-3.042, 51.249), (-2.881, 51.406), (-2.59, 51.609), (-2.433, 51.741)),
    ((-7.219, 55.092), (-7.377, 55.028), (-7.401, 55.003), (-7.451, 54.877), (-7.55, 54.768), (-7.737, 54.71), (-7.873, 54.718), (-7.911, 54.698), (-7.886, 54.666), (-7.746, 54.616), (-7.754, 54.595), (-7.794, 54.571), (-8.044, 54.512), (-8.145, 54.454), (-8.118, 54.414), (-7.884, 54.284), (-7.855, 54.215), (-7.679, 54.187), (-7.607, 54.144), (-7.409, 54.137), (-7.355, 54.121), (-7.325, 54.133), (-7.155, 54.24), (-7.203, 54.302), (-7.05, 54.408), (-7.008, 54.407), (-6.877, 54.329), (-6.858, 54.269), (-6.803, 54.214), (-6.767, 54.196), (-6.67, 54.185), (-6.647, 54.163), (-6.664, 54.085), (-6.65, 54.059), (-6.403, 54.061), (-6.304, 54.095), (-6.218, 54.089), (-6.176, 54.054), (-6.157, 54.017), (-6.231, 54.004), (-6.308, 54.011), (-6.345, 53.987), (-6.348, 53.941), (-6.322, 53.882), (-6.27, 53.84), (-6.195, 53.641), (-6.142, 53.578), (-6.129, 53.391), (-6.152, 53.366), (-6.045, 53.091), (-6.027, 52.927), (-6.131, 52.807), (-6.169, 52.738), (-6.199, 52.663), (-6.217, 52.543), (-6.345, 52.402), (-6.463, 52.345), (-6.325, 52.247), (-6.438, 52.203), (-6.561, 52.189), (-6.697, 52.214), (-6.782, 52.21), (-6.89, 52.159), (-6.915, 52.169), (-6.966, 52.25), (-7.003, 52.166), (-7.082, 52.139), (-7.216, 52.145), (-7.441, 52.123), (-7.527, 52.099), (-7.625, 51.993), (-7.872, 51.935), (-7.952, 51.866), (-8.058, 51.826), (-8.145, 51.814), (-8.29, 51.891), (-8.409, 51.889), (-8.372, 51.876), (-8.347, 51.848), (-8.336, 51.793), (-8.349, 51.739), (-8.408, 51.712), (-8.478, 51.707), (-8.588, 51.651), (-8.734, 51.636), (-8.813, 51.585), (-9.296, 51.498), (-9.463, 51.529), (-9.737, 51.474), (-9.835, 51.483), (-9.71, 51.604), (-9.525, 51.681), (-9.58, 51.689), (-10.121, 51.601), (-10.069, 51.656), (-9.803, 51.78), (-9.75, 51.824), (-9.599, 51.874), (-10.084, 51.771), (-10.212, 51.784), (-10.242, 51.812), (-10.341, 51.799), (-10.379, 51.869), (-10.232, 51.975), (-10.146, 52.02), (-9.946, 52.08), (-9.91, 52.123), (-9.956, 52.137), (-10.39, 52.135), (-10.357, 52.207), (-10.211, 52.272), (-10.132, 52.282), (-9.937, 52.238), (-9.772, 52.25), (-9.841, 52.291), (-9.853, 52.375), (-9.906, 52.404), (-9.761, 52.466), (-9.632, 52.547), (-9.056, 52.621), (-8.783, 52.68), (-8.923, 52.712), (-8.99, 52.755), (-9.098, 52.668), (-9.175, 52.635), (-9.394, 52.617), (-9.561, 52.654), (-9.764, 52.58), (-9.917, 52.57), (-9.74, 52.648), (-9.465, 52.823), (-9.394, 52.896), (-9.416, 52.929), (-9.462, 52.947), (-9.299, 53.098), (-9.242, 53.125), (-9.138, 53.129), (-8.997, 53.162), (-8.93, 53.207), (-9.14, 53.25), (-9.514, 53.238), (-9.582, 53.272), (-9.602, 53.323), (-9.626, 53.334), (-9.825, 53.32), (-9.876, 53.343), (-9.795, 53.395), (-9.899, 53.407), (-10.004, 53.397), (-10.091, 53.413), (-10.094, 53.446), (-10.054, 53.478), (-10.106, 53.509), (-10.117, 53.549), (-10.062, 53.568), (-10.001, 53.561), (-9.878, 53.59), (-9.721, 53.604), (-9.91, 53.658), (-9.902, 53.727), (-9.745, 53.781), (-9.578, 53.805), (-9.591, 53.841), (-9.579, 53.88), (-9.748, 53.891), (-9.914, 53.864), (-9.896, 53.938), (-9.856, 54.004), (-9.856, 54.095), (-9.934, 54.075), (-9.944, 54.142), (-9.977, 54.187), (-10.093, 54.156), (-10.09, 54.216), (-10.056, 54.258), (-9.996, 54.276), (-9.825, 54.269), (-9.717, 54.3), (-9.562, 54.309), (-9.316, 54.299), (-9.146, 54.21), (-9.002, 54.288), (-8.747, 54.263), (-8.588, 54.231), (-8.546, 54.241), (-8.568, 54.304), (-8.623, 54.347), (-8.554, 54.404), (-8.471, 54.442), (-8.23, 54.507), (-8.193, 54.58), (-8.133, 54.641), (-8.457, 54.609), (-8.764, 54.681), (-8.715, 54.732), (-8.538, 54.783), (-8.528, 54.809), (-8.377, 54.889), (-8.412, 54.965), (-8.393, 55.02), (-8.326, 55.056), (-8.275, 55.146), (-8.138, 55.16), (-8.006, 55.195), (-7.803, 55.2), (-7.751, 55.186), (-7.763, 55.248), (-7.667, 55.256), (-7.63, 55.244), (-7.613, 55.2), (-7.57, 55.171), (-7.557, 55.122), (-7.634, 55.055), (-7.59, 55.025), (-7.659, 54.971), (-7.478, 55.047), (-7.502, 55.145), (-7.531, 55.194), (-7.518, 55.248), (-7.458, 55.282), (-7.302, 55.299), (-7.366, 55.36), (-7.247, 55.353), (-7.155, 55.305), (-6.962, 55.238), (-7.056, 55.178), (-7.173, 55.137), (-7.219, 55.092)),
    ((-6.218, 54.089), (-6.304, 54.095), (-6.403, 54.061), (-6.65, 54.059), (-6.664, 54.085), (-6.647, 54.163), (-6.67, 54.185), (-6.767, 54.196), (-6.803, 54.214), (-6.858, 54.269), (-6.877, 54.329), (-7.008, 54.407), (-7.05, 54.408), (-7.203, 54.302), (-7.155, 54.24), (-7.325, 54.133), (-7.355, 54.121), (-7.409, 54.137), (-7.607, 54.144), (-7.679, 54.187), (-7.855, 54.215), (-7.884, 54.284), (-8.118, 54.414), (-8.145, 54.454), (-8.044, 54.512), (-7.794, 54.571), (-7.754, 54.595), (-7.746, 54.616), (-7.886, 54.666), (-7.911, 54.698), (-7.873, 54.718), (-7.737, 54.71), (-7.55, 54.768), (-7.451, 54.877), (-7.401, 55.003), (-7.377, 55.028), (-7.219, 55.092), (-7.179, 55.057), (-7.101, 55.048), (-7.031, 55.081), (-6.947, 55.183), (-6.699, 55.193), (-6.475, 55.241), (-6.129, 55.217), (-6.036, 55.145), (-5.986, 55.03), (-5.869, 54.916), (-5.717, 54.817), (-5.711, 54.757), (-5.879, 54.684), (-5.879, 54.641), (-5.739, 54.673), (-5.583, 54.663), (-5.528, 54.62), (-5.47, 54.5), (-5.484, 54.442), (-5.526, 54.46), (-5.569, 54.513), (-5.671, 54.55), (-5.646, 54.478), (-5.656, 54.382), (-5.558, 54.371), (-5.607, 54.273), (-5.826, 54.236), (-5.938, 54.089), (-6.019, 54.051), (-6.12, 54.059), (-6.218, 54.089)),
    ((-6.199, 58.363), (-6.326, 58.189), (-6.376, 58.185), (-6.419, 58.141), (-6.555, 58.093), (-6.437, 58.092), (-6.403, 58.076), (-6.402, 58.041), (-6.425, 58.021), (-6.578, 57.941), (-6.683, 57.911), (-6.797, 57.828), (-6.854, 57.827), (-6.957, 57.75), (-7.013, 57.762), (-7.083, 57.814), (-6.956, 57.865), (-6.944, 57.894), (-6.857, 57.924), (-7.057, 58.003), (-6.985, 58.05), (-7.077, 58.079), (-7.088, 58.095), (-7.085, 58.182), (-7.028, 58.222), (-6.95, 58.218), (-6.886, 58.183), (-6.812, 58.196), (-6.726, 58.189), (-6.788, 58.284), (-6.776, 58.302), (-6.237, 58.503), (-6.194, 58.435), (-6.199, 58.363)),
    ((-1.308, 60.538), (-1.287, 60.467), (-1.236, 60.485), (-1.158, 60.418), (-1.052, 60.444), (-1.066, 60.382), (-1.179, 60.114), (-1.199, 60.007), (-1.245, 59.971), (-1.299, 59.879), (-1.356, 59.911), (-1.276, 60.115), (-1.291, 60.153), (-1.323, 60.188), (-1.481, 60.173), (-1.499, 60.222), (-1.641, 60.237), (-1.664, 60.283), (-1.577, 60.298), (-1.494, 60.292), (-1.375, 60.333), (-1.45, 60.469), (-1.572, 60.494), (-1.553, 60.517), (-1.498, 60.53), (-1.414, 60.599), (-1.364, 60.61), (-1.302, 60.608), (-1.308, 60.538)),
    ((-6.145, 57.505), (-6.164, 57.409), (-6.136, 57.314), (-6.068, 57.284), (-5.88, 57.263), (-5.706, 57.269), (-5.672, 57.253), (-5.669, 57.227), (-5.914, 57.063), (-5.987, 57.044), (-6.015, 57.052), (-6.034, 57.201), (-6.163, 57.182), (-6.266, 57.184), (-6.323, 57.202), (-6.442, 57.327), (-6.675, 57.363), (-6.761, 57.442), (-6.704, 57.496), (-6.643, 57.483), (-6.583, 57.507), (-6.617, 57.563), (-6.379, 57.603), (-6.358, 57.667), (-6.306, 57.672), (-6.247, 57.651), (-6.166, 57.585), (-6.145, 57.505)),
    ((-3.02, 59.058), (-3.071, 59.005), (-2.818, 58.982), (-2.762, 58.956), (-2.793, 58.907), (-2.826, 58.893), (-2.864, 58.891), (-2.995, 58.939), (-3.167, 58.919), (-3.223, 58.939), (-3.242, 59.0), (-3.304, 58.967), (-3.332, 58.971), (-3.354, 59.019), (-3.347, 59.065), (-3.31, 59.131), (-3.249, 59.144), (-3.156, 59.136), (-3.051, 59.099), (-3.019, 59.076), (-3.02, 59.058)),
    ((-5.778, 56.344), (-6.176, 56.289), (-6.313, 56.294), (-6.326, 56.321), (-6.298, 56.339), (-6.185, 56.357), (-6.139, 56.491), (-6.311, 56.552), (-6.32, 56.569), (-6.286, 56.612), (-6.182, 56.643), (-6.103, 56.646), (-6.03, 56.61), (-5.947, 56.535), (-5.836, 56.523), (-5.761, 56.491), (-5.778, 56.344)),
    ((-6.129, 55.931), (-6.058, 55.723), (-6.055, 55.695), (-6.088, 55.658), (-6.253, 55.607), (-6.305, 55.607), (-6.27, 55.67), (-6.302, 55.728), (-6.286, 55.773), (-6.302, 55.781), (-6.491, 55.697), (-6.463, 55.808), (-6.413, 55.855), (-6.344, 55.874), (-6.311, 55.856), (-6.129, 55.931)),
    ((-2.729, 59.187), (-2.815, 59.162), (-2.852, 59.182), (-2.861, 59.247), (-3.013, 59.291), (-3.052, 59.324), (-2.976, 59.347), (-2.862, 59.288), (-2.815, 59.241), (-2.731, 59.227), (-2.72, 59.219), (-2.729, 59.187)),
    ((-5.97, 55.815), (-6.042, 55.807), (-6.071, 55.848), (-6.072, 55.893), (-6.041, 55.926), (-5.912, 55.975), (-5.97, 55.992), (-5.939, 56.045), (-5.8, 56.109), (-5.725, 56.119), (-5.797, 56.006), (-5.97, 55.815)),
    ((-1.066, 50.69), (-1.149, 50.656), (-1.196, 50.599), (-1.251, 50.589), (-1.306, 50.589), (-1.515, 50.67), (-1.563, 50.666), (-1.516, 50.703), (-1.386, 50.734), (-1.313, 50.773), (-1.144, 50.735), (-1.066, 50.69)),
    ((-4.315, 53.417), (-4.155, 53.303), (-4.049, 53.306), (-4.084, 53.264), (-4.373, 53.134), (-4.419, 53.178), (-4.472, 53.176), (-4.553, 53.26), (-4.568, 53.386), (-4.462, 53.419), (-4.315, 53.417)),
    ((-5.105, 55.449), (-5.231, 55.448), (-5.331, 55.481), (-5.393, 55.618), (-5.371, 55.667), (-5.318, 55.709), (-5.252, 55.717), (-5.185, 55.691), (-5.105, 55.574), (-5.095, 55.494), (-5.105, 55.449)),
    ((-1.043, 60.514), (-1.068, 60.502), (-1.166, 60.604), (-1.093, 60.72), (-1.006, 60.717), (-0.992, 60.686), (-1.0, 60.658), (-1.049, 60.647), (-1.035, 60.593), (-1.043, 60.514)),
    ((-3.165, 58.794), (-3.279, 58.782), (-3.367, 58.84), (-3.401, 58.882), (-3.395, 58.91), (-3.357, 58.919), (-3.272, 58.905), (-3.228, 58.857), (-3.212, 58.814), (-3.165, 58.794)),
    ((-0.774, 60.812), (-0.826, 60.716), (-0.825, 60.684), (-0.922, 60.697), (-0.938, 60.746), (-0.916, 60.81), (-0.865, 60.806), (-0.823, 60.832), (-0.774, 60.812)),
    ((-7.206, 57.683), (-7.093, 57.627), (-7.183, 57.533), (-7.321, 57.534), (-7.515, 57.602), (-7.499, 57.636), (-7.47, 57.653), (-7.271, 57.657), (-7.206, 57.683)),
    ((-7.417, 56.965), (-7.505, 56.952), (-7.543, 56.972), (-7.523, 57.007), (-7.455, 57.019), (-7.407, 57.0), (-7.399, 56.983), (-7.417, 56.965)),
    ((-9.956, 53.987), (-9.952, 53.885), (-10.027, 53.921), (-10.062, 53.96), (-10.266, 53.978), (-10.181, 54.017), (-9.996, 54.004), (-9.956, 53.987)),
    ((-2.549, 59.231), (-2.662, 59.23), (-2.604, 59.289), (-2.536, 59.304), (-2.407, 59.298), (-2.43, 59.271), (-2.549, 59.231)),
    ((-7.25, 57.115), (-7.347, 57.115), (-7.381, 57.131), (-7.422, 57.229), (-7.411, 57.381), (-7.267, 57.372), (-7.25, 57.115)),
    ((-6.608, 56.585), (-6.664, 56.579), (-6.669, 56.594), (-6.57, 56.661), (-6.484, 56.666), (-6.608, 56.585)),
    ((-6.279, 56.965), (-6.346, 56.954), (-6.433, 57.018), (-6.322, 57.051), (-6.261, 57.01), (-6.279, 56.965)),
    ((-2.929, 58.742), (-2.975, 58.757), (-3.035, 58.823), (-2.896, 58.828), (-2.929, 58.742)),
)


# ---------------------------------------------------------------------------
# Fallback generators (deterministic, seeded by dataset name)
# ---------------------------------------------------------------------------
def _rng(name: str) -> random.Random:
    return random.Random(int(hashlib.sha256(name.encode()).hexdigest()[:12], 16))


def _borough_polygon(lon: float, lat: float, rx: float, ry: float, n: int = 10) -> list:
    ring = []
    for k in range(n):
        a = 2 * math.pi * k / n
        jitter = 0.75 + 0.25 * math.sin(3 * a + lon * 10)
        ring.append([round(lon + rx * jitter * math.cos(a), 5),
                     round(lat + ry * jitter * math.sin(a), 5)])
    ring.append(ring[0])
    return [ring]


def fallback_boroughs(ctx: dict) -> dict:
    rng = _rng("boroughs")
    feats = []
    for name, (lon, lat) in BOROUGH_CENTROIDS.items():
        rx = 0.028 + rng.random() * 0.012
        ry = 0.018 + rng.random() * 0.010
        feats.append({
            "type": "Feature",
            "properties": {"name": name, "code": "FB-" + name[:3].upper(),
                           "population": BOROUGH_POPULATION[name]},
            "geometry": {"type": "Polygon", "coordinates": _borough_polygon(lon, lat, rx, ry)},
        })
    return {"type": "FeatureCollection", "name": "london_boroughs_fallback", "features": feats}


def fallback_msoa(ctx: dict) -> dict:
    boroughs = _get_boroughs(ctx)
    feats = []
    idx = 0
    for b in boroughs:
        name = b["properties"]["name"]
        lon, lat = BOROUGH_CENTROIDS.get(name, (-0.12, 51.5))
        pop = BOROUGH_POPULATION.get(name, 200000)
        per_borough = 2  # compact fallback: two MSOA polygons per borough
        for k in range(per_borough):
            idx += 1
            ring = _borough_polygon(lon + (k - 0.5) * 0.012, lat, 0.010, 0.008, n=8)
            feats.append({
                "type": "Feature",
                "properties": {"MSOA21CD": f"E99{idx:06d}", "MSOA21NM": f"{name} {k + 1}",
                               "LAD21NM": name, "population": round(pop / per_borough)},
                "geometry": {"type": "Polygon", "coordinates": ring},
            })
    return {"type": "FeatureCollection", "name": "msoa_fallback", "features": feats}


def fallback_lsoa(ctx: dict) -> dict:
    msoa = _get_msoa(ctx)
    if any("population" not in (feature.get("properties") or {})
           for feature in msoa.get("features", [])):
        # Real ONS MSOA boundaries carry no population; use the calibrated fallback.
        msoa = fallback_msoa(ctx)
    rng = _rng("lsoa")
    feats = []
    idx = 0
    for m in msoa["features"]:
        props = m["properties"]
        ring = m["geometry"]["coordinates"][0]
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        cx, cy = sum(xs[:-1]) / (len(xs) - 1), sum(ys[:-1]) / (len(ys) - 1)
        for k in range(4):
            idx += 1
            dx = (0.0025 if k % 2 == 0 else -0.0025) * (1 + 0.1 * rng.random())
            dy = (0.0018 if k < 2 else -0.0018) * (1 + 0.1 * rng.random())
            feats.append({
                "type": "Feature",
                "properties": {"LSOA21CD": f"E98{idx:06d}", "LSOA21NM": f"{props['MSOA21NM']} {k + 1}",
                               "MSOA21NM": props["MSOA21NM"], "population": round(props["population"] / 4)},
                "geometry": {"type": "Polygon",
                             "coordinates": [_borough_polygon(cx + dx, cy + dy, 0.0016, 0.0012, n=6)]},
            })
    return {"type": "FeatureCollection", "name": "lsoa_fallback", "features": feats}


def fallback_census(ctx: dict) -> list[dict]:
    rng = _rng("census")
    rows = []
    for name, pop in BOROUGH_POPULATION.items():
        imd = 3 + (rng.randrange(0, 8))
        car = round(min(0.72, max(0.22, 0.28 + 0.035 * (10 - imd) + rng.uniform(-0.04, 0.04))), 3)
        rows.append({
            "borough": name, "usual_residents": pop,
            "employed_residents": int(pop * (0.46 + 0.008 * (10 - imd))),
            "households": int(pop / 2.35),
            "car_owning_households_pct": round(car * 100, 1),
            "cars_per_household": round(car * 1.15, 3),
        })
    return rows


def fallback_imd(ctx: dict) -> list[dict]:
    rows = []
    for name in BOROUGH_CENTROIDS:
        h = int(hashlib.sha256(name.encode()).hexdigest()[:8], 16)
        rank = 1 + h % 32000
        rows.append({"LSOA11CD": f"E0{h % 9000000:07d}", "LAD19NM": name,
                     "IMD19": rank, "decile": min(10, 1 + rank * 10 // 32845)})
    return rows


def fallback_naptan(ctx: dict) -> list[dict]:
    rng = _rng("naptan")
    stops = []
    idx = 0
    for name, (lon, lat) in BOROUGH_CENTROIDS.items():
        for k in range(14):
            idx += 1
            stops.append({
                "ATCOCode": f"4900{idx:07d}", "CommonName": f"{name} stop {k + 1}",
                "Longitude": round(lon + rng.uniform(-0.02, 0.02), 5),
                "Latitude": round(lat + rng.uniform(-0.012, 0.012), 5),
                "StopType": rng.choice(["BCT", "BCS", "BCQ", "RLY"]),
            })
    return stops


def fallback_opportunity_areas(ctx: dict) -> dict:
    feats = []
    for name, lon, lat in OPPORTUNITY_AREAS:
        feats.append({
            "type": "Feature",
            "properties": {"name": name},
            "geometry": {"type": "Polygon", "coordinates": _borough_polygon(lon, lat, 0.008, 0.005, n=8)},
        })
    return {"type": "FeatureCollection", "name": "opportunity_areas_fallback", "features": feats}


def _uk_place_rows() -> list[dict]:
    """One row per UK place used by the UK-wide fallbacks.

    The 33 London boroughs come first (they carry the ONS codes), then every
    other city in :data:`UK_CITIES`.
    """
    rows = []
    for name, (lon, lat) in BOROUGH_CENTROIDS.items():
        rows.append({"name": name, "lon": lon, "lat": lat, "nation": "England",
                     "population": BOROUGH_POPULATION.get(name, 200000),
                     "code": LONDON_LA_CODES.get(name, "")})
    for name, city in UK_CITIES.items():
        if name in BOROUGH_CENTROIDS or name == "London":
            continue  # Greater London is already covered borough by borough
        rows.append({"name": name, "lon": city["lon"], "lat": city["lat"],
                     "nation": city["nation"], "population": city["population"],
                     "code": "FB-" + hashlib.sha256(name.encode()).hexdigest()[:8].upper()})
    return rows


def fallback_lad_uk(ctx: dict) -> dict:
    """UK local-authority stand-ins: London boroughs plus every UK city."""
    rng = _rng("lad_uk")
    feats = []
    for row in _uk_place_rows():
        scale = 1.4 if row["population"] > 500000 else 1.0
        rx = (0.020 + rng.random() * 0.012) * scale
        ry = (0.014 + rng.random() * 0.008) * scale
        feats.append({
            "type": "Feature",
            "properties": {"name": row["name"], "code": row["code"],
                           "nation": row["nation"], "population": row["population"]},
            "geometry": {"type": "Polygon",
                         "coordinates": _borough_polygon(row["lon"], row["lat"], rx, ry)},
        })
    return {"type": "FeatureCollection", "name": "lad_uk_fallback", "features": feats}


def fallback_census_uk(ctx: dict) -> list[dict]:
    """Deterministic UK-wide Census 2021-style attributes for every place row."""
    rng = _rng("census_uk")
    rows = []
    for row in _uk_place_rows():
        pop = row["population"]
        car = rng.uniform(0.24, 0.78)
        rows.append({
            "area": row["name"], "nation": row["nation"],
            "usual_residents": pop,
            "employed_residents": int(pop * (0.42 + rng.random() * 0.12)),
            "households": int(pop / 2.35),
            "car_owning_households_pct": round(car * 100, 1),
            "cars_per_household": round(car * 1.15, 3),
        })
    return rows


def fallback_imd_uk(ctx: dict) -> list[dict]:
    """Deterministic UK IMD ranks/deciles for every place row."""
    rows = []
    for row in _uk_place_rows():
        h = int(hashlib.sha256(("imd:" + row["name"]).encode()).hexdigest()[:8], 16)
        rank = 1 + h % 33000
        rows.append({
            "area_code": row["code"], "area": row["name"], "nation": row["nation"],
            "imd_rank": rank, "decile": min(10, 1 + rank * 10 // 33000),
        })
    return rows


def fallback_naptan_uk(ctx: dict) -> list[dict]:
    """Deterministic UK-wide NaPTAN-style stop list around every place row."""
    rng = _rng("naptan_uk")
    stops = []
    idx = 0
    for row in _uk_place_rows():
        for k in range(14):
            idx += 1
            stops.append({
                "ATCOCode": f"FB{idx:010d}",
                "CommonName": f"{row['name']} stop {k + 1}",
                "Longitude": round(row["lon"] + rng.uniform(-0.02, 0.02), 5),
                "Latitude": round(row["lat"] + rng.uniform(-0.012, 0.012), 5),
                "StopType": rng.choice(["BCT", "BCS", "BCQ", "RLY"]),
            })
    return stops


# The committed fallback graphs were generated for a west-London patch
# (-0.40, 51.46, -0.34, 51.50) and the manifest records that extent.
# Regenerate with the current bbox only when the much larger graphs are acceptable.
def fallback_osm_graph(kind: str, ctx: dict):
    import networkx as nx

    rng = _rng(f"osm_{kind}")
    xmin, ymin, xmax, ymax = ctx.get("bbox", DEFAULT_BBOX)
    # London-calibrated street density: ~14 nodes/km^2 walk, ~4 drive, ~0.5 rail.
    spacing = {"walk": 0.0022, "drive": 0.0042, "rail": 0.012}.get(kind, 0.003)
    # A UK-wide bbox at 0.0022 deg would be tens of millions of nodes; cap the grid.
    spacing = max(spacing, (xmax - xmin) / 160, (ymax - ymin) / 160)
    g = nx.MultiDiGraph(crs="EPSG:4326", mode=kind)
    cols = max(2, int((xmax - xmin) / spacing))
    rows = max(2, int((ymax - ymin) / spacing))

    def nid(i: int, j: int) -> int:
        return i * (rows + 1) + j

    for i in range(cols + 1):
        for j in range(rows + 1):
            x = xmin + (xmax - xmin) * i / cols
            y = ymin + (ymax - ymin) * j / rows
            if kind != "rail" and rng.random() < 0.08:
                continue  # missing minor nodes, as in a real filtered OSM extract
            g.add_node(nid(i, j), x=round(x, 5), y=round(y, 5))
    for i in range(cols + 1):
        for j in range(rows + 1):
            if not g.has_node(nid(i, j)):
                continue
            for di, dj in ((1, 0), (0, 1)):
                a, b = nid(i, j), nid(i + di, j + dj)
                if not g.has_node(b):
                    continue
                if kind == "rail" and (i + j) % 3 != 0:
                    continue
                ax, ay = g.nodes[a]["x"], g.nodes[a]["y"]
                bx, by = g.nodes[b]["x"], g.nodes[b]["y"]
                length = round(haversine_km(ax, ay, bx, by) * 1000, 1)
                attr = {"length": length, "osmid": f"{kind}-{a}-{b}", "mode": kind,
                        "highway": {"walk": "footway", "drive": "residential", "rail": "rail"}[kind]}
                g.add_edge(a, b, **attr)
                g.add_edge(b, a, **attr)
    return g


def haversine_km(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle distance in km (the one implementation lives in spatial.haversine_m)."""
    return haversine_m(lon1, lat1, lon2, lat2) / 1000.0


# ---------------------------------------------------------------------------
# Live fetchers
# ---------------------------------------------------------------------------
def fetch_boroughs(ctx: dict) -> dict:
    raw = _http_get(
        "https://raw.githubusercontent.com/radoi90/housequest-data/master/london_boroughs.geojson",
        timeout=120)
    gj = json.loads(raw)
    # Normalise the property name across versions of the source.
    for f in gj.get("features", []):
        props = f.setdefault("properties", {})
        name = props.get("name") or props.get("NAME") or props.get("borough") or "Unknown"
        props["name"] = name
        props.setdefault("population", BOROUGH_POPULATION.get(name))
    return gj


def fetch_msoa(ctx: dict) -> dict:
    gj = _arcgis_query_all("MSOA_2021_EW_BSC_V3_RUC", ctx.get("bbox", DEFAULT_BBOX),
                           fields="MSOA21CD,MSOA21NM")
    return _simplify_geojson(json.dumps(gj).encode(), 4)


def fetch_lsoa(ctx: dict) -> dict:
    gj = _arcgis_query_all("LSOA_2021_EW_BSC_V4_RUC", ctx.get("bbox", DEFAULT_BBOX),
                           fields="LSOA21CD,LSOA21NM")
    return _simplify_geojson(json.dumps(gj).encode(), 4)


# ONS codes for the 33 Greater London local authorities.
LONDON_LA_CODES = {
    "City of London": "E09000001", "Barking and Dagenham": "E09000002",
    "Barnet": "E09000003", "Bexley": "E09000004", "Brent": "E09000005",
    "Bromley": "E09000006", "Camden": "E09000007", "Croydon": "E09000008",
    "Ealing": "E09000009", "Enfield": "E09000010", "Greenwich": "E09000011",
    "Hackney": "E09000012", "Hammersmith and Fulham": "E09000013",
    "Haringey": "E09000014", "Harrow": "E09000015", "Havering": "E09000016",
    "Hillingdon": "E09000017", "Hounslow": "E09000018", "Islington": "E09000019",
    "Kensington and Chelsea": "E09000020", "Kingston upon Thames": "E09000021",
    "Lambeth": "E09000022", "Lewisham": "E09000023", "Merton": "E09000024",
    "Newham": "E09000025", "Redbridge": "E09000026", "Richmond upon Thames": "E09000027",
    "Southwark": "E09000028", "Sutton": "E09000029", "Tower Hamlets": "E09000030",
    "Waltham Forest": "E09000031", "Wandsworth": "E09000032", "Westminster": "E09000033",
}


def _nomis_table(dataset: str, codes: list[str], timeout: int = 180,
                 retries: int = 2) -> list[dict]:
    """Fetch a Nomis Census 2021 table for the given local authority ONS codes."""
    raw = _http_get(f"https://www.nomisweb.co.uk/api/v01/dataset/{dataset}.data.csv",
                    params={"geography": ",".join(codes), "measures": "20100",
                            "time": "2021"}, timeout=timeout, retries=retries)
    import io

    text = raw.decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(io.StringIO(text)))


def _census_car_totals(rows, keep: set[str]) -> tuple[dict[str, int], dict[str, float], dict[str, float]]:
    """Households, car-owning households and total cars from a TS045 table.

    ``C2021_CARS_5`` categories are 0 = all households, 1 = no car,
    2 = 1 car, 3 = 2 cars and 4 = 3+ cars.
    """
    households: dict[str, int] = {}
    car_free: dict[str, float] = {}
    cars_total: dict[str, float] = {}
    for row in rows:
        code = row.get("GEOGRAPHY_CODE", "")
        if code not in keep:
            continue
        cat, value = row.get("C2021_CARS_5"), float(row["OBS_VALUE"])
        if cat == "0":
            households[code] = int(value)
        elif cat == "1":
            car_free[code] = value
        elif cat in ("2", "3", "4"):
            cars_total[code] = cars_total.get(code, 0.0) + (int(cat) - 1) * value
    car_owning = {code: max(0.0, total - car_free.get(code, 0.0))
                  for code, total in households.items()}
    return households, car_owning, cars_total


def fetch_census(ctx: dict) -> list[dict]:
    """Census 2021 borough table from Nomis TS001, TS045 and TS066."""
    codes = list(LONDON_LA_CODES.values())
    name_of = {v: k for k, v in LONDON_LA_CODES.items()}
    tables = {"NM_2021_1": _nomis_table("NM_2021_1", codes),
              "NM_2063_1": _nomis_table("NM_2063_1", codes),
              "NM_2083_1": _nomis_table("NM_2083_1", codes)}
    if not all(tables.values()):
        raise RuntimeError("Nomis Census 2021 returned an empty table")
    # Some LA codes (City of London) are ambiguous at the combined level; retry
    # them individually and keep rows keyed by the ONS code.
    seen = {row.get("GEOGRAPHY_CODE") for row in tables["NM_2021_1"]}
    for code in (c for c in codes if c not in seen):
        for ds in tables:
            tables[ds].extend(_nomis_table(ds, [code]))

    pop: dict[str, int] = {}
    employed: dict[str, float] = {}
    for row in tables["NM_2021_1"]:
        code = row.get("GEOGRAPHY_CODE")
        if code in name_of and row.get("C2021_RESTYPE_3") == "0":
            pop[code] = int(float(row["OBS_VALUE"]))
    households, car_owning, cars_total = _census_car_totals(tables["NM_2063_1"], set(name_of))
    for row in tables["NM_2083_1"]:
        code = row.get("GEOGRAPHY_CODE")
        # Top-level "In employment" aggregates avoid double counting.
        if code in name_of and row.get("C2021_EASTAT_20") in ("1002", "1007"):
            employed[code] = employed.get(code, 0.0) + float(row["OBS_VALUE"])

    rows = []
    for code, name in name_of.items():
        if code not in pop:
            continue
        hh = households.get(code, 0)
        rows.append({
            "borough": name,
            "usual_residents": pop[code],
            "employed_residents": int(round(employed.get(code, 0.0))),
            "households": hh,
            "car_owning_households_pct": round(100 * car_owning.get(code, 0.0) / hh, 1) if hh else 0.0,
            "cars_per_household": round(cars_total.get(code, 0.0) / hh, 3) if hh else 0.0,
        })
    if len(rows) < 30:
        raise RuntimeError(f"Census 2021 join produced only {len(rows)} boroughs")
    return rows


def fetch_imd(ctx: dict) -> list[dict]:
    gj = _arcgis_query_all("Index_of_Multiple_Deprivation_Dec_2019_Lookup_in_England_2022",
                           ctx.get("bbox", DEFAULT_BBOX), fields="LSOA11CD,LAD19NM,IMD19")
    rows = []
    for f in gj.get("features", []):
        p = f["properties"]
        rank = int(p["IMD19"])
        rows.append({"LSOA11CD": p["LSOA11CD"], "LAD19NM": p["LAD19NM"], "IMD19": rank,
                     "decile": min(10, 1 + rank * 10 // 32845)})
    if not rows:
        raise RuntimeError("IMD query returned no rows")
    return rows


def fetch_naptan(ctx: dict) -> list[dict]:
    raw = _http_get("https://naptan.api.dft.gov.uk/v1/access-nodes",
                    params={"dataFormat": "csv", "stopAreaTypeCode": "BCS"},
                    timeout=int(ctx.get("timeout", 180)))
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(text.splitlines())
    xmin, ymin, xmax, ymax = ctx.get("bbox", DEFAULT_BBOX)
    rows = []
    for row in reader:
        try:
            lon, lat = float(row["Longitude"]), float(row["Latitude"])
        except (KeyError, TypeError, ValueError):
            continue
        if xmin <= lon <= xmax and ymin <= lat <= ymax:
            rows.append({"ATCOCode": row["ATCOCode"], "CommonName": row.get("CommonName", ""),
                         "Longitude": lon, "Latitude": lat, "StopType": row.get("StopType", "")})
    if not rows:
        raise RuntimeError(f"NaPTAN returned no stops in bbox {xmin, ymin, xmax, ymax}")
    return rows


def fetch_opportunity_areas(ctx: dict) -> dict:
    # CKAN on the London Datastore is queried for the Opportunity Areas package.
    search = json.loads(_http_get(
        "https://data.london.gov.uk/api/3/action/package_search",
        params={"q": "opportunity areas"}))
    res = search.get("result", {})
    results = res.get("results") or res.get("result") or []
    for pkg in results:
        for resource in pkg.get("resources", []):
            url = resource.get("url", "")
            if url.lower().endswith((".geojson", ".json")):
                return json.loads(_http_get(url, timeout=120))
    raise RuntimeError("Opportunity Areas GeoJSON resource not found on London Datastore")


# UK-wide live sources -------------------------------------------------------
def _nation_of_code(code: str) -> str:
    """Nation from the first letter of an ONS geography code (E/S/W/N)."""
    return {"E": "England", "S": "Scotland", "W": "Wales",
            "N": "Northern Ireland"}.get(str(code or "")[:1].upper(), "")


def fetch_lad_uk(ctx: dict) -> dict:
    """UK Local Authority Districts from the ONS ArcGIS boundary service.

    The UK envelope is queried without a geometry filter: the server is much
    slower with the huge envelope, and every UK LAD lies inside the bbox anyway.
    """
    gj = _arcgis_query_all("Local_Authority_Districts_December_2022_UK_BGC_V2",
                           ctx.get("bbox", DEFAULT_BBOX), fields="LAD22CD,LAD22NM",
                           timeout=60, retries=1, geometry=False)
    for feat in gj.get("features", []):
        props = feat.setdefault("properties", {})
        name = props.get("LAD22NM") or ""
        props["name"] = name
        props["code"] = props.get("LAD22CD", "")
        props["nation"] = _nation_of_code(props["code"])
        props["population"] = None
    if not gj.get("features"):
        raise RuntimeError("ONS LAD query returned no features")
    return _simplify_geojson(json.dumps(gj).encode(), 3)


def fetch_census_uk(ctx: dict) -> list[dict]:
    """Census 2021 local-authority table from Nomis.

    TYPE154 is the local-authority district hierarchy (331 authorities in
    England and Wales).  Scotland's census was in 2022 and is not in this
    2021 table, so the result is not UK-wide.
    """
    pop_table = _nomis_table("NM_2021_1", ["TYPE154"], timeout=90, retries=1)
    cars_table = _nomis_table("NM_2063_1", ["TYPE154"], timeout=90, retries=1)
    work_table = _nomis_table("NM_2083_1", ["TYPE154"], timeout=90, retries=1)
    if not pop_table or not cars_table:
        raise RuntimeError("Nomis Census 2021 returned no local-authority rows")
    pop: dict[str, int] = {}
    names: dict[str, str] = {}
    employed: dict[str, float] = {}
    for row in pop_table:
        code = row.get("GEOGRAPHY_CODE", "")
        if row.get("C2021_RESTYPE_3") == "0":
            pop[code] = int(float(row["OBS_VALUE"]))
            names[code] = row.get("GEOGRAPHY_NAME", "")
    households, car_owning, cars_total = _census_car_totals(cars_table, set(pop))
    for row in work_table:
        code = row.get("GEOGRAPHY_CODE", "")
        if code in pop and row.get("C2021_EASTAT_20") in ("1002", "1007"):
            employed[code] = employed.get(code, 0.0) + float(row["OBS_VALUE"])
    rows = []
    for code, residents in pop.items():
        hh = households.get(code, 0)
        rows.append({
            "area": names.get(code, code), "nation": _nation_of_code(code),
            "usual_residents": residents,
            "employed_residents": int(round(employed.get(code, 0.0))),
            "households": hh,
            "car_owning_households_pct": round(100 * car_owning.get(code, 0.0) / hh, 1) if hh else 0.0,
            "cars_per_household": round(cars_total.get(code, 0.0) / hh, 3) if hh else 0.0,
        })
    if len(rows) < 300 or len({r["nation"] for r in rows}) < 2:
        raise RuntimeError(f"Nomis census join produced {len(rows)} rows")
    return rows


# (nation, ArcGIS service, outFields, code field, name field, rank field)
IMD_UK_SERVICES = (
    ("England", "Index_of_Multiple_Deprivation_Dec_2019_Lookup_in_England_2022",
     "LSOA11CD,LAD19NM,IMD19", "LSOA11CD", "LAD19NM", "IMD19"),
    ("Scotland", "Index_of_Multiple_Deprivation_(Dec_2020)_Lookup_in_Scotland",
     "DZ11CD,DZ11NM,IMD20", "DZ11CD", "DZ11NM", "IMD20"),
    ("Wales", "Index_of_Multiple_Deprivation_Dec_2019_Lookup_in_Wales_2022",
     "lsoa11cd,lsoa11nm,wimd_2019", "lsoa11cd", "lsoa11nm", "wimd_2019"),
    ("Northern Ireland", "Index_of_Multiple_Deprivation_Dec_2017_Lookup_in_Northern_Ireland_2022",
     "LSOA01CD,LSOA01NM,IMD17", "LSOA01CD", "LSOA01NM", "IMD17"),
)


def fetch_imd_uk(ctx: dict) -> list[dict]:
    """UK IMD deciles from the ONS ArcGIS lookups.

    A nation whose service is unavailable is skipped rather than failing the
    whole dataset; at least two nations and 1,000 rows are required.
    """
    rows = []
    unavailable = []
    for nation, service, fields, code_key, name_key, rank_key in IMD_UK_SERVICES:
        try:
            gj = _arcgis_query_all(service, ctx.get("bbox", DEFAULT_BBOX),
                                   fields=fields, timeout=30, retries=0)
        except Exception as exc:  # noqa: BLE001 - one nation must not sink the rest
            unavailable.append(f"{nation}: {type(exc).__name__}")
            continue
        for feat in gj.get("features", []):
            props = feat.get("properties") or {}
            try:
                rank = int(float(props[rank_key]))
            except (KeyError, TypeError, ValueError):
                continue
            rows.append({"area_code": str(props.get(code_key, "")),
                         "area": str(props.get(name_key, "")), "nation": nation,
                         "imd_rank": rank, "decile": 0})
    # Deciles are relative within each nation (England has ~33k areas, NI ~900).
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["nation"]] = counts.get(row["nation"], 0) + 1
    for row in rows:
        row["decile"] = min(10, 1 + row["imd_rank"] * 10 // max(counts[row["nation"]], 1))
    if len(rows) < 1000 or len({r["nation"] for r in rows}) < 2:
        detail = f" ({'; '.join(unavailable)})" if unavailable else ""
        raise RuntimeError(f"UK IMD lookup incomplete: {len(rows)} rows{detail}")
    return rows


def fetch_naptan_uk(ctx: dict) -> list[dict]:
    """UK NaPTAN stops from the DfT API (full CSV, bounded timeout)."""
    return fetch_naptan({**ctx, "timeout": 240, "bbox": ctx.get("bbox", UK_BBOX)})


def fetch_osm_graph(kind: str, ctx: dict):
    import networkx as nx

    bbox = ctx.get("bbox", DEFAULT_BBOX)
    xmin, ymin, xmax, ymax = bbox
    filters = {
        "walk": 'way[highway~"footway|pedestrian|path|residential|living_street"]',
        "drive": 'way[highway~"motorway|trunk|primary|secondary|tertiary|residential"]',
        "rail": 'way[railway=rail]',
    }[kind]
    query = (f"[out:json][timeout:90];"
             f"({filters}({ymin},{xmin},{ymax},{xmax}););out body;>;out skel qt;")
    hosts = ["https://overpass.osm.ch/api/interpreter",
             "https://overpass.kumi.systems/api/interpreter",
             "https://overpass-api.de/api/interpreter"]
    payload = None
    for host in hosts:
        try:
            payload = _http_get(host, params={"data": query}, timeout=180, retries=0)
            if b"remark" in payload and b"error" in payload:
                payload = None
                continue
            break
        except Exception:
            payload = None
    if payload is None:
        raise RuntimeError("Overpass unavailable for all mirrors "
                           "(all three returned an error; retry later)")
    data = json.loads(payload)
    g = nx.MultiDiGraph(crs="EPSG:4326", mode=kind)
    for el in data.get("elements", []):
        if el["type"] == "node":
            g.add_node(el["id"], x=el["lon"], y=el["lat"])
    highway_default = {"walk": "footway", "drive": "residential", "rail": "rail"}[kind]
    for el in data.get("elements", []):
        if el["type"] != "way":
            continue
        nodes = [n for n in el.get("nodes", []) if g.has_node(n)]
        tags = el.get("tags", {})
        for a, b in zip(nodes[:-1], nodes[1:], strict=False):
            ax, ay = g.nodes[a]["x"], g.nodes[a]["y"]
            bx, by = g.nodes[b]["x"], g.nodes[b]["y"]
            attr = {"length": round(haversine_km(ax, ay, bx, by) * 1000, 1),
                    "osmid": el["id"],
                    "highway": tags.get("highway", tags.get("railway", highway_default)),
                    "mode": kind}
            g.add_edge(a, b, **attr)
            g.add_edge(b, a, **attr)
    if g.number_of_edges() == 0:
        raise RuntimeError(f"OSM {kind} graph empty")
    return g


# ---------------------------------------------------------------------------
# Offline basemap tiles (Web Mercator XYZ, PNG)
# ---------------------------------------------------------------------------
def tiles_dir(root: Path | None = None) -> Path:
    return data_dir(root).parent / "tiles"


def lonlat_to_tile(lon: float, lat: float, z: int) -> tuple[float, float]:
    """Fractional Web Mercator tile coordinates for a lon/lat at zoom z."""
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    lat_r = math.radians(max(-85.05112878, min(85.05112878, lat)))
    y = (1.0 - math.asinh(math.tan(lat_r)) / math.pi) / 2.0 * n
    return x, y


def tile_lonlat(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """(lon_min, lat_min, lon_max, lat_max) covered by tile z/x/y."""
    n = 2 ** z
    lon_min = x / n * 360.0 - 180.0
    lon_max = (x + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return lon_min, lat_min, lon_max, lat_max


def tiles_for_bbox(bbox: tuple[float, float, float, float], z: int) -> list[tuple[int, int]]:
    """All (x, y) tiles intersecting the lon/lat bbox at zoom z."""
    n = 2 ** z
    x0, y1 = lonlat_to_tile(bbox[0], bbox[1], z)
    x1, y0 = lonlat_to_tile(bbox[2], bbox[3], z)
    xs = range(max(0, math.floor(x0)), min(n - 1, math.floor(x1)) + 1)
    ys = range(max(0, math.floor(y0)), min(n - 1, math.floor(y1)) + 1)
    return [(x, y) for x in xs for y in ys]


def choose_tile_zoom(bbox: tuple[float, float, float, float], max_tiles: int = 48,
                     min_zoom: int = 10, max_zoom: int = 14) -> int:
    """Highest zoom whose bbox tile count fits the budget."""
    for z in range(max_zoom, min_zoom - 1, -1):
        if len(tiles_for_bbox(bbox, z)) <= max_tiles:
            return z
    return min_zoom


def tile_path(z: int, x: int, y: int, root: Path | None = None) -> Path:
    return tiles_dir(root) / str(z) / str(x) / f"{y}.png"


# Branded offline basemap ----------------------------------------------------
TILE_SEA = (207, 227, 240)
TILE_LAND = (240, 245, 233)
TILE_COAST = (0, 62, 116)      # Imperial Blue
TILE_LAD = (150, 176, 200)
TILE_GRID = (188, 212, 230)
TILE_INK = (0, 62, 116)
_TILE_CACHE: dict[str, Any] = {}


def mercator_y(lat: float) -> float:
    """Web Mercator northing (radians) for a latitude in degrees."""
    lat_r = math.radians(max(-85.05112878, min(85.05112878, lat)))
    return math.log(math.tan(math.pi / 4.0 + lat_r / 2.0))


def _merc(lat: float) -> float:
    """Web Mercator y fraction in [0, 1] (0 = north edge)."""
    return (1.0 - mercator_y(lat) / math.pi) / 2.0


def _bbox_overlaps(a: tuple[float, float, float, float],
                   b: tuple[float, float, float, float]) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _projected_ring(ring) -> tuple:
    """(bbox, lons, mercator-y fractions) as compact arrays, independent of the tile."""
    lons = np.fromiter((float(p[0]) for p in ring), dtype=float)
    mercs = np.fromiter((_merc(float(p[1])) for p in ring), dtype=float)
    return ((float(lons.min()), min(float(p[1]) for p in ring),
             float(lons.max()), max(float(p[1]) for p in ring)), lons, mercs)


def _coast_rings() -> list:
    if "coast" not in _TILE_CACHE:
        _TILE_CACHE["coast"] = [_projected_ring(r) for r in UK_COASTLINE]
    return _TILE_CACHE["coast"]


def _geometry_rings(geometry: dict):
    """Every exterior/interior ring of a GeoJSON Polygon/MultiPolygon."""
    kind = geometry.get("type")
    if kind == "Polygon":
        yield from geometry.get("coordinates") or []
    elif kind == "MultiPolygon":
        for poly in geometry.get("coordinates") or []:
            yield from poly


def _lad_rings() -> list:
    """Cached LAD boundary rings from lad_uk (re-read only when the file changes)."""
    path = dataset_path("lad_uk")
    if not path.exists():
        return []
    stamp = path.stat().st_mtime_ns
    if _TILE_CACHE.get("lad_stamp") == stamp:
        return _TILE_CACHE["lad"]
    rings = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for feat in data.get("features", []):
            for ring in _geometry_rings(feat.get("geometry") or {}):
                pts = [p for p in ring if len(p) >= 2]
                if len(pts) >= 3:
                    rings.append(_projected_ring(pts))
    except Exception:
        rings = []
    _TILE_CACHE["lad_stamp"] = stamp
    _TILE_CACHE["lad"] = rings
    return rings


def _nice_step(span: float) -> float:
    raw = max(span / 4.0, 1e-6)
    mag = 10 ** math.floor(math.log10(raw))
    for mult in (1, 2, 5, 10):
        if raw <= mult * mag:
            return mult * mag
    return 10 * mag


def fallback_tile_png(z: int, x: int, y: int) -> bytes:
    """Deterministic branded UK map tile used when a tile cannot be downloaded.

    Renders the embedded UK coastline, cached LAD boundaries (when lad_uk is
    cached), a graticule, a north arrow, a scale bar and the z/x/y label.  Sea
    tiles still get graticule, waves and labelling so they are never flat.
    """
    from io import BytesIO

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (TILE_SIZE, TILE_SIZE), TILE_SEA)
    draw = ImageDraw.Draw(img)
    lon0, lat0, lon1, lat1 = tile_lonlat(z, x, y)
    tile_box = (lon0, lat0, lon1, lat1)
    # Affine pixel transform: x depends only on lon, y only on the Mercator lat.
    n = 2 ** z
    scale_x = n * TILE_SIZE / 360.0
    off_x = (n / 2 - x) * TILE_SIZE
    scale_y = n * TILE_SIZE
    off_y = -y * TILE_SIZE

    # Graticule at a scale-appropriate step.
    step = _nice_step(max(lon1 - lon0, lat1 - lat0))
    lon = math.ceil(lon0 / step) * step
    while lon <= lon1:
        px = lon * scale_x + off_x
        draw.line([(px, 0), (px, TILE_SIZE)], fill=TILE_GRID, width=1)
        lon += step
    lat = math.ceil(lat0 / step) * step
    while lat <= lat1:
        py = _merc(lat) * scale_y + off_y
        draw.line([(0, py), (TILE_SIZE, py)], fill=TILE_GRID, width=1)
        lat += step

    land_drawn = False
    for box, lons, mercs in _coast_rings():
        if not _bbox_overlaps(box, tile_box):
            continue
        draw.polygon([(lon * scale_x + off_x, m * scale_y + off_y)
                      for lon, m in zip(lons, mercs, strict=True)], fill=TILE_LAND, outline=TILE_COAST)
        land_drawn = True

    lad_drawn = False
    for box, lons, mercs in _lad_rings():
        if not _bbox_overlaps(box, tile_box):
            continue
        draw.line([(lon * scale_x + off_x, m * scale_y + off_y)
                   for lon, m in zip(lons, mercs, strict=True)], fill=TILE_LAD, width=1)
        lad_drawn = True

    if not land_drawn and not lad_drawn:
        # Open sea: a few deterministic wave dashes keep the tile non-flat.
        n = 2 ** z
        h = int(hashlib.sha256(f"{z}/{x}/{y}".encode()).hexdigest()[:8], 16)
        for k in range(5):
            wx = 20 + (h >> (k * 5)) % 200
            wy = 30 + (h >> (k * 5 + 3)) % 190
            draw.arc([wx, wy, wx + 14, wy + 6], 200, 340, fill=(170, 200, 222), width=1)

    # North arrow, scale bar and tile label in Imperial colours.
    draw.polygon([(238, 12), (232, 26), (238, 23), (244, 26)], fill=TILE_INK)
    draw.text((235, 28), "N", fill=TILE_INK)
    metres_per_px = 156543.03392 * math.cos(math.radians((lat0 + lat1) / 2)) / (2 ** z)
    bar_metres = _nice_step(metres_per_px * 56)
    bar_px = bar_metres / metres_per_px
    draw.line([(250 - bar_px, 244), (250, 244)], fill=TILE_INK, width=2)
    draw.text((250 - bar_px, 232), f"{bar_metres / 1000:g} km"
              if bar_metres >= 1000 else f"{bar_metres:g} m", fill=TILE_INK)
    draw.text((6, 240), f"{z}/{x}/{y}", fill=TILE_INK)

    buf = BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


def write_fallback_tile(z: int, x: int, y: int, root: Path | None = None) -> Path:
    path = tile_path(z, x, y, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(fallback_tile_png(z, x, y))
    return path


def _looks_blank_tile(raw: bytes) -> bool:
    """True for the featureless placeholder the free CartoDB endpoint returns."""
    try:
        from io import BytesIO

        from PIL import Image

        img = Image.open(BytesIO(raw)).convert("RGBA")
        colors = img.getcolors(maxcolors=4096)
        return colors is not None and len(colors) < 32
    except Exception:
        return False


def _download_tile(z: int, x: int, y: int, root: Path | None = None,
                   timeout: int = TILE_TIMEOUT) -> str:
    """Download a tile, preferring Positron and falling back to OSM. Returns provider.

    Both attempts are bounded by ``timeout`` with no retries: a slow tile server
    must never hold up the cache build.
    """
    for provider, template in (("carto", CARTO_TILE_URL), ("osm", OSM_TILE_URL)):
        try:
            raw = _http_get(template.format(z=z, x=x, y=y), timeout=timeout, retries=0)
        except Exception:
            continue
        if not raw.startswith(PNG_MAGIC) or _looks_blank_tile(raw):
            continue
        path = tile_path(z, x, y, root)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".png")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(raw)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return provider
    raise RuntimeError(f"no usable PNG tile for {z}/{x}/{y} from CartoDB or OSM")


def _tile_manifest_path(root: Path | None = None) -> Path:
    return tiles_dir(root) / TILE_MANIFEST


def load_tile_manifest(root: Path | None = None) -> dict | None:
    p = _tile_manifest_path(root)
    if not p.exists():
        return None
    try:
        with open(p, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _tiles_present(manifest: dict | None, root: Path | None = None) -> bool:
    """Every manifest tile exists and matches its recorded hash."""
    if not manifest or not manifest.get("tiles"):
        return False
    for key, entry in manifest["tiles"].items():
        z, x, y = (int(v) for v in key.split("/"))
        path = tile_path(z, x, y, root)
        if not path.exists():
            return False
        expected = entry.get("sha256") if isinstance(entry, dict) else None
        if expected and sha256_file(path) != expected:
            return False
    return True


def _aggregate_tile_hash(entries: dict[str, dict]) -> str:
    h = hashlib.sha256()
    for key in sorted(entries):
        h.update(f"{key}:{entries[key]['sha256']}\n".encode())
    return h.hexdigest()


def _tile_jobs_for(bbox: tuple[float, float, float, float],
                   zooms: tuple[int, ...]) -> list[tuple[int, int, int]]:
    return sorted({(z, x, y) for z in zooms for x, y in tiles_for_bbox(bbox, z)})


def uk_tile_jobs() -> list[tuple[int, int, int]]:
    """Every (z, x, y) for the UK overview zooms plus the eight metro zooms."""
    overview = tuple(z for z in TILE_ZOOMS if z <= 8)
    metro = tuple(z for z in TILE_ZOOMS if z >= 11)
    jobs = set(_tile_jobs_for(UK_BBOX, overview))
    for metro_bbox in UK_METROS.values():
        jobs.update(_tile_jobs_for(metro_bbox, metro))
    return sorted(jobs)


def ensure_tile_cache(online: bool = False, force: bool = False,
                      bbox: tuple[float, float, float, float] = TILE_BBOX,
                      zooms: tuple[int, ...] | None = None, root: Path | None = None,
                      workers: int = TILE_WORKERS, timeout: int = TILE_TIMEOUT) -> dict:
    """Populate data/tiles/{z}/{x}/{y}.png and its checksummed manifest.

    With the default UK bbox the plan is :func:`uk_tile_jobs` (national overview
    plus metro detail); an explicit bbox or zooms builds the plain rectangle.
    """
    if zooms is None:
        zoom_list = TILE_ZOOMS
        jobs = uk_tile_jobs() if tuple(bbox) == UK_BBOX else _tile_jobs_for(bbox, zoom_list)
    else:
        zoom_list = tuple(zooms)
        jobs = _tile_jobs_for(bbox, zoom_list)
    job_keys = {f"{z}/{x}/{y}" for z, x, y in jobs}
    existing = load_tile_manifest(root)
    if (existing and not force and existing.get("bbox") == list(bbox)
            and existing.get("zooms") == sorted(set(zoom_list))
            and set(existing.get("tiles", {})) == job_keys
            and _tiles_present(existing, root)):
        return existing
    old_entries = (existing or {}).get("tiles", {})
    providers: dict[str, str] = {}
    if online:
        from concurrent.futures import ThreadPoolExecutor

        def work(job):
            z, x, y = job
            key = f"{z}/{x}/{y}"
            path = tile_path(z, x, y, root)
            old = old_entries.get(key)
            if not force and path.exists() and old and old.get("source") in ("carto", "osm") and \
                    sha256_file(path) == old.get("sha256"):
                return "kept"
            try:
                return _download_tile(z, x, y, root, timeout=timeout)
            except Exception:
                return "failed"

        with ThreadPoolExecutor(max_workers=workers) as ex:
            for job, status in zip(jobs, ex.map(work, jobs), strict=True):
                key = f"{job[0]}/{job[1]}/{job[2]}"
                if status in ("carto", "osm"):
                    providers[key] = status
                elif status == "kept":
                    providers[key] = old_entries[key].get("source", "carto")

    entries: dict[str, dict] = {}
    by_zoom: dict[str, int] = {}
    for z, x, y in jobs:
        key = f"{z}/{x}/{y}"
        path = tile_path(z, x, y, root)
        old = old_entries.get(key)
        if path.exists() and path.stat().st_size > 0:
            digest = sha256_file(path)
            if old and old.get("sha256") == digest:
                source = old.get("source", "fallback")
            else:
                source = providers.get(key, "fallback")
        else:
            write_fallback_tile(z, x, y, root)
            digest = sha256_file(path)
            source = "fallback"
        entries[key] = {"sha256": digest, "source": source, "bytes": path.stat().st_size}
        by_zoom[str(z)] = by_zoom.get(str(z), 0) + 1
    provider_counts: dict[str, int] = {}
    for entry in entries.values():
        provider_counts[entry["source"]] = provider_counts.get(entry["source"], 0) + 1
    real = len(entries) - provider_counts.get("fallback", 0)
    manifest = {
        "schema": "imperialtag.tiles/1",
        "bbox": list(bbox),
        "zooms": sorted({z for z, _, _ in jobs}),
        "metros": [name for name, mb in UK_METROS.items() if _bbox_overlaps(mb, bbox)],
        "tile_size": TILE_SIZE,
        "source": "CartoDB Positron / OpenStreetMap",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": {"total": len(entries), "real": real,
                   "fallback": provider_counts.get("fallback", 0),
                   "providers": provider_counts, "by_zoom": by_zoom},
        "aggregate_sha256": _aggregate_tile_hash(entries),
        "tiles": entries,
    }
    p = _tile_manifest_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(p, json.dumps(manifest, indent=1) + "\n")
    return manifest


def verify_tiles(root: Path | None = None) -> tuple[bool, list[str], dict]:
    """Check every cached tile against the tile manifest."""
    manifest = load_tile_manifest(root)
    if not manifest:
        return False, ["tiles: manifest missing"], {}
    entries = manifest.get("tiles", {})
    problems = []
    for key, entry in entries.items():
        z, x, y = (int(v) for v in key.split("/"))
        path = tile_path(z, x, y, root)
        if not path.exists():
            problems.append(f"tiles: missing {key}")
        elif sha256_file(path) != entry.get("sha256"):
            problems.append(f"tiles: checksum mismatch {key}")
        if len(problems) >= 20:
            break
    if _aggregate_tile_hash(entries) != manifest.get("aggregate_sha256"):
        problems.append("tiles: aggregate checksum mismatch")
    stats = {"total": len(entries), "real": manifest.get("counts", {}).get("real", 0),
             "fallback": manifest.get("counts", {}).get("fallback", 0)}
    return (not problems, problems, stats)


def _ensure_tiles_dataset(online: bool, force: bool, ctx: dict, root: Path | None) -> dict:
    manifest_file = _tile_manifest_path(root)
    main = load_manifest(root)
    bbox = tuple(ctx.get("bbox", TILE_BBOX))
    zooms = tuple(ctx["zooms"]) if ctx.get("zooms") else None
    if not force and manifest_file.exists():
        tiles = load_tile_manifest(root)
        if (tiles and _tiles_present(tiles, root)
                and tiles.get("bbox") == list(bbox)
                and tiles.get("zooms") == sorted(set(zooms or TILE_ZOOMS))):
            entry = main["datasets"].get("tiles")
            if entry and entry.get("sha256") == tiles.get("aggregate_sha256"):
                return entry
    tiles = ensure_tile_cache(online=online, force=force, bbox=bbox, zooms=zooms, root=root,
                              workers=int(ctx.get("workers", TILE_WORKERS)),
                              timeout=int(ctx.get("timeout", TILE_TIMEOUT)))
    entry = {
        "name": "tiles", "kind": "tiles", "format": "tiles",
        "path": _portable_path(tiles_dir(root)),
        "source": tiles["source"],
        "status": "online" if tiles["counts"]["real"] > 0 else "fallback",
        "error": None,
        "records": tiles["counts"]["total"],
        "bytes": sum(e["bytes"] for e in tiles["tiles"].values()),
        "sha256": tiles["aggregate_sha256"],
        "fetched_at": tiles["generated_at"],
        "detail": tiles["counts"],
    }
    main["datasets"]["tiles"] = entry
    save_manifest(main, root)
    return entry


# ---------------------------------------------------------------------------
# Dataset registry and orchestration
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# Observed data: traffic counts, bus delays and STATS19 records
# ---------------------------------------------------------------------------
# Fixed offline demo tables (no randomness) so every run has a reproducible
# shape to validate against.  A live source can be plugged into the same
# DATASETS entries later without changing the loaders.
OBSERVED_TRAFFIC_COUNTS = (
    {"link_id": "A1", "label": "Approach A", "observed_flow": 842, "capacity": 1000},
    {"link_id": "A2", "label": "Approach B", "observed_flow": 1215, "capacity": 1400},
    {"link_id": "A3", "label": "Ring road", "observed_flow": 1904, "capacity": 1800},
    {"link_id": "A4", "label": "River crossing", "observed_flow": 655, "capacity": 900},
)

OBSERVED_BUS_DELAYS = (
    {"period": "peak", "route": "Monument", "modelled_min": 3.2, "forecast_min": 3.0},
    {"period": "off_peak", "route": "Monument", "modelled_min": 1.6, "forecast_min": 2.0},
)

OBSERVED_STATS19 = (
    {"collision_id": "C1", "date": "2024-04-12", "severity": "serious",
     "lon": -0.0863, "lat": 51.5104,
     "casualties": ({"group": "Cyclist", "severity": "serious", "casualty_class": 1},
                    {"group": "Pedestrian", "severity": "slight", "casualty_class": 3}),
     "vehicles": ({"vehicle_type": "car"}, {"vehicle_type": "pedal cycle"})},
    {"collision_id": "C2", "date": "2024-09-02", "severity": "slight",
     "lon": -0.0871, "lat": 51.5109,
     "casualties": ({"group": "Car occupant", "severity": "slight", "casualty_class": 1},),
     "vehicles": ({"vehicle_type": "car"}, {"vehicle_type": "bus"})},
    {"collision_id": "C3", "date": "2025-01-18", "severity": "fatal",
     "lon": -0.0858, "lat": 51.5101,
     "casualties": ({"group": "Pedestrian", "severity": "fatal", "casualty_class": 3},),
     "vehicles": ({"vehicle_type": "HGV"},)},
    {"collision_id": "C4", "date": "2025-06-30", "severity": "slight",
     "lon": -0.0866, "lat": 51.5112,
     "casualties": ({"group": "Bus passenger", "severity": "slight", "casualty_class": 2},),
     "vehicles": ({"vehicle_type": "bus"},)},
)


OBSERVED_DATASETS = ("traffic_counts", "bus_delays", "stats19")


def fallback_traffic_counts(ctx: dict) -> list[dict]:
    """Deterministic demo link counts (offline fallback)."""
    return [dict(row) for row in OBSERVED_TRAFFIC_COUNTS]


def fallback_bus_delays(ctx: dict) -> list[dict]:
    """Deterministic demo bus-delay benchmark rows (offline fallback)."""
    return [dict(row) for row in OBSERVED_BUS_DELAYS]


def fallback_stats19(ctx: dict) -> list[dict]:
    """Deterministic demo STATS19 collisions with casualties and vehicles."""
    return [dict(row) for row in OBSERVED_STATS19]


# Live observed-data sources.  These are best-effort: a source that moved or
# changed its columns raises, and the deterministic fallback (or a
# scenario-supplied file) covers the run.  Nothing here is called offline.
DFT_AADF_URL = "https://roadtraffic.dft.gov.uk/downloads/aadf.csv"
LONDON_DATASTORE_CKAN_URL = "https://data.london.gov.uk/api/3/action/package_search"
TFL_BUS_PERFORMANCE_QUERY = "bus performance"
STATS19_BASE_URL = "https://data.dft.gov.uk/road-accidents-safety-data/"
STATS19_COLLISION_URL = STATS19_BASE_URL + "dft-road-casualty-statistics-collision-last-5-years.csv"
STATS19_CASUALTY_URL = STATS19_BASE_URL + "dft-road-casualty-statistics-casualty-last-5-years.csv"

# AADF does not publish capacity; the screening placeholder assumes 80% loading.
AADF_ASSUMED_LOADING = 0.8
STATS19_SEVERITY = {"1": "fatal", "2": "serious", "3": "slight"}


def _csv_rows(raw: bytes) -> list[dict]:
    """Decode a CSV payload into row dicts (BOM and odd encodings tolerated)."""
    text = raw.decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(text.splitlines()))


def _field(row: dict, *names: str):
    """First non-empty value for any of ``names`` (case/space-insensitive keys)."""
    lookup = {str(key).strip().lower().replace(" ", "_"): value for key, value in row.items()}
    for name in names:
        value = lookup.get(name.strip().lower().replace(" ", "_"))
        if value not in (None, ""):
            return value
    return None


def _in_bbox(lon: float, lat: float, bbox) -> bool:
    xmin, ymin, xmax, ymax = bbox
    return xmin <= lon <= xmax and ymin <= lat <= ymax


def fetch_traffic_counts(ctx: dict) -> list[dict]:
    """DfT AADF count points as observed link counts (best-effort live source).

    Count points inside the bbox become ``{"link_id": "<road>@<point>",
    "label", "observed_flow", "capacity"}``.  AADF has no capacity, so
    ``capacity`` is a screening placeholder: observed flow / 0.8.
    """
    rows = _csv_rows(_http_get(DFT_AADF_URL, timeout=int(ctx.get("timeout", 180))))
    bbox = ctx.get("bbox", DEFAULT_BBOX)
    out = []
    for row in rows:
        try:
            lon = float(_field(row, "longitude", "lon"))
            lat = float(_field(row, "latitude", "lat"))
            flow = float(_field(row, "all_motor_vehicles", "aadf", "count"))
        except (TypeError, ValueError):
            continue
        if not _in_bbox(lon, lat, bbox):
            continue
        road = str(_field(row, "road_name", "road", "road_number") or "AADF")
        point = str(_field(row, "count_point_id", "cp", "count_point") or len(out) + 1)
        out.append({"link_id": f"{road}@{point}", "label": f"{road} count point {point}",
                    "observed_flow": round(flow),
                    "capacity": round(flow / AADF_ASSUMED_LOADING) if flow > 0 else 0})
    if not out:
        raise RuntimeError("DfT AADF returned no usable count points in the bbox")
    return out


def fetch_bus_delays(ctx: dict) -> list[dict]:
    """TfL bus performance rows from the London Datastore (best-effort live).

    The Datastore is searched through its CKAN API and the first CSV resource
    that parses into rows with a wait/delay column is used.  The measured
    excess/average wait (minutes) becomes ``modelled_min``; the forecast is
    left to :data:`imperialtag.validation.TFL_BUS_DELAY_FORECAST_MIN`.
    """
    search = json.loads(_http_get(LONDON_DATASTORE_CKAN_URL,
                                  params={"q": TFL_BUS_PERFORMANCE_QUERY},
                                  timeout=int(ctx.get("timeout", 60))))
    packages = (search.get("result") or {}).get("results") or []
    urls = []
    for package in packages:
        for resource in package.get("resources") or []:
            url = str(resource.get("url") or "")
            fmt = str(resource.get("format") or "").lower()
            if url and (fmt == "csv" or url.lower().endswith(".csv")):
                urls.append(url)
    for url in urls[:3]:
        try:
            rows = _csv_rows(_http_get(url, timeout=int(ctx.get("timeout", 120))))
        except Exception:  # noqa: BLE001 - try the next candidate resource
            continue
        out = []
        for row in rows:
            period = str(_field(row, "period", "time_period", "period_name", "peak") or "")
            wait = _field(row, "excess_wait_time_min", "average_wait_min", "wait_min",
                          "excess_wait_time", "average_wait")
            try:
                minutes = float(wait)
            except (TypeError, ValueError):
                continue
            label = period.strip().lower()
            if "off" in label or "inter" in label:
                period_key = "off_peak"
            elif "peak" in label or "am" in label or "pm" in label:
                period_key = "peak"
            else:
                period_key = label or "all"
            out.append({"period": period_key,
                        "route": str(_field(row, "route", "line", "route_id") or ""),
                        "modelled_min": round(minutes, 4)})
        if out:
            return out
    raise RuntimeError("London Datastore bus performance CSV not found or unparsable")


def _stats19_code(value) -> str:
    """STATS19 numeric code as a plain string ("2.0" -> "2")."""
    text = str(value if value is not None else "").strip()
    try:
        return str(int(float(text)))
    except ValueError:
        return text


def _stats19_severity(value) -> str:
    text = _stats19_code(value).lower()
    return STATS19_SEVERITY.get(text, text or "unknown")


def _stats19_date(value) -> str:
    text = str(value or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return text


def _stats19_group(casualty_class, casualty_type) -> str:
    """Road-user group: class 3 is pedestrian, type 1 cycle, 11 bus, else motor."""
    if _stats19_code(casualty_class) == "3":
        return "Pedestrian"
    if _stats19_code(casualty_type) == "1":
        return "Cyclist"
    if _stats19_code(casualty_type) == "11":
        return "Bus occupant"
    return "Motor vehicle occupant"


def fetch_stats19(ctx: dict) -> list[dict]:
    """DfT STATS19 collisions with their casualties (best-effort live source).

    The last-5-years collision and casualty CSVs are filtered to the bbox and
    joined on the collision index; each casualty carries a road-user ``group``
    and a severity label for :func:`imperialtag.safety.casualty_risk`.
    Vehicle-level detail is not ingested (a documented shortcut).
    """
    bbox = ctx.get("bbox", DEFAULT_BBOX)
    records: dict[str, dict] = {}
    for row in _csv_rows(_http_get(STATS19_COLLISION_URL,
                                   timeout=int(ctx.get("timeout", 240)))):
        try:
            lon = float(_field(row, "longitude", "lon"))
            lat = float(_field(row, "latitude", "lat"))
        except (TypeError, ValueError):
            continue
        if not _in_bbox(lon, lat, bbox):
            continue
        collision_id = str(_field(row, "collision_index", "accident_index", "collision_id") or "")
        if not collision_id:
            continue
        records[collision_id] = {
            "collision_id": collision_id,
            "date": _stats19_date(_field(row, "date")),
            "severity": _stats19_severity(_field(row, "collision_severity")),
            "lon": lon, "lat": lat, "casualties": [], "vehicles": [],
        }
    if not records:
        raise RuntimeError("DfT STATS19 returned no collisions in the bbox")
    for row in _csv_rows(_http_get(STATS19_CASUALTY_URL,
                                   timeout=int(ctx.get("timeout", 240)))):
        collision_id = str(_field(row, "collision_index", "accident_index") or "")
        record = records.get(collision_id)
        if record is None:
            continue
        casualty_class = _field(row, "casualty_class")
        record["casualties"].append({
            "group": _stats19_group(casualty_class, _field(row, "casualty_type")),
            "severity": _stats19_severity(_field(row, "casualty_severity")),
            "casualty_class": casualty_class,
        })
    return list(records.values())


DATASETS: dict[str, dict[str, Any]] = {
    "boroughs": {"filename": "boroughs.geojson", "format": "geojson",
                 "kind": "boundaries", "fetch": fetch_boroughs, "fallback": fallback_boroughs,
                 "source": "ONS LAD boundaries via housequest-data GeoJSON"},
    "msoa": {"filename": "msoa_london.geojson", "format": "geojson",
             "kind": "boundaries", "fetch": fetch_msoa, "fallback": fallback_msoa,
             "source": "ONS Open Geography MSOA 2021 (ArcGIS)"},
    "lsoa": {"filename": "lsoa_london.geojson", "format": "geojson",
             "kind": "boundaries", "fetch": fetch_lsoa, "fallback": fallback_lsoa,
             "source": "ONS Open Geography LSOA 2021 (ArcGIS)"},
    "census": {"filename": "census_2021.csv", "format": "csv",
               "kind": "attributes", "fetch": fetch_census, "fallback": fallback_census,
               "source": "Census 2021 via Nomis (TS001, TS045, TS066)"},
    "imd": {"filename": "imd_2019.csv", "format": "csv",
            "kind": "attributes", "fetch": fetch_imd, "fallback": fallback_imd,
            "source": "English Indices of Deprivation 2019 (ONS lookup)"},
    "naptan": {"filename": "naptan_london.csv", "format": "csv",
               "kind": "stops", "fetch": fetch_naptan, "fallback": fallback_naptan,
               "source": "DfT NaPTAN access nodes API"},
    "opportunity_areas": {"filename": "opportunity_areas.geojson", "format": "geojson",
                          "kind": "boundaries", "fetch": fetch_opportunity_areas,
                          "fallback": fallback_opportunity_areas,
                          "source": "London Datastore - London Plan Opportunity Areas"},
    "osm_walk": {"filename": "osm_walk.graphml", "format": "graphml",
                 "kind": "graph", "fetch": lambda ctx: fetch_osm_graph("walk", ctx),
                 "fallback": lambda ctx: fallback_osm_graph("walk", ctx),
                 "source": "OpenStreetMap via Overpass API (walk)"},
    "osm_drive": {"filename": "osm_drive.graphml", "format": "graphml",
                  "kind": "graph", "fetch": lambda ctx: fetch_osm_graph("drive", ctx),
                  "fallback": lambda ctx: fallback_osm_graph("drive", ctx),
                  "source": "OpenStreetMap via Overpass API (drive)"},
    "osm_rail": {"filename": "osm_rail.graphml", "format": "graphml",
                 "kind": "graph", "fetch": lambda ctx: fetch_osm_graph("rail", ctx),
                 "fallback": lambda ctx: fallback_osm_graph("rail", ctx),
                 "source": "OpenStreetMap via Overpass API (rail)"},
    "lad_uk": {"filename": "lad_uk.geojson", "format": "geojson",
               "kind": "boundaries", "fetch": fetch_lad_uk, "fallback": fallback_lad_uk,
               "source": "ONS Local Authority Districts (UK) via ArcGIS"},
    "census_uk": {"filename": "census_uk.csv", "format": "csv",
                  "kind": "attributes", "fetch": fetch_census_uk, "fallback": fallback_census_uk,
                  "source": "Census 2021 England & Wales via Nomis (Scotland 2022 not included)"},
    "imd_uk": {"filename": "imd_uk.csv", "format": "csv",
               "kind": "attributes", "fetch": fetch_imd_uk, "fallback": fallback_imd_uk,
               "source": "UK Indices of Multiple Deprivation (ONS ArcGIS)"},
    "naptan_uk": {"filename": "naptan_uk.csv", "format": "csv",
                  "kind": "stops", "fetch": fetch_naptan_uk, "fallback": fallback_naptan_uk,
                  "source": "DfT NaPTAN access nodes API (UK)"},
    "tiles": {"filename": "tiles/manifest.json", "format": "tiles", "kind": "tiles",
              "fetch": None, "fallback": None,
              "source": "CartoDB Positron / OpenStreetMap PNG tiles"},
    "traffic_counts": {"filename": "traffic_counts.csv", "format": "csv",
                       "kind": "observed", "fetch": None,
                       "fallback": fallback_traffic_counts,
                       "source": "DfT AADF road traffic statistics (live when --online) "
                                 "- deterministic demo fallback"},
    "bus_delays": {"filename": "bus_delays.csv", "format": "csv",
                   "kind": "observed", "fetch": None,
                   "fallback": fallback_bus_delays,
                   "source": "TfL bus performance via London Datastore (live when --online) "
                             "- deterministic demo fallback"},
    "stats19": {"filename": "stats19.json", "format": "json",
                "kind": "observed", "fetch": None,
                "fallback": fallback_stats19,
                "source": "DfT STATS19 road safety open data (live when --online) "
                          "- deterministic demo fallback"},
}

# Observed evidence is opt-in: DATASETS keeps ``fetch`` None (the offline demo
# contract) and ensure_dataset consults this map only with ``observed_online``.
OBSERVED_FETCHERS = {
    "traffic_counts": fetch_traffic_counts,
    "bus_delays": fetch_bus_delays,
    "stats19": fetch_stats19,
}


def _write_dataset(name: str, path: Path, data: Any) -> int:
    spec = DATASETS[name]
    fmt = spec["format"]
    if fmt == "geojson":
        _write_json(path, data)
        return len(data.get("features", []))
    if fmt == "json":
        _write_json(path, data)
        return len(data) if isinstance(data, (list, dict)) else 1
    if fmt == "csv":
        rows = list(data)
        if not rows:
            raise RuntimeError(f"{name}: empty table")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp, path)
        return len(rows)
    if fmt == "graphml":
        import networkx as nx

        path.parent.mkdir(parents=True, exist_ok=True)
        g = data.copy()
        for node, attrs in g.nodes(data=True):
            for key, value in list(attrs.items()):
                if isinstance(value, (list, dict)):
                    g.nodes[node][key] = json.dumps(value)
        for u, v, key, attrs in list(g.edges(keys=True, data=True)):
            for akey, value in list(attrs.items()):
                if isinstance(value, (list, dict)):
                    g.edges[u, v, key][akey] = json.dumps(value)
        tmp = path.with_name(path.name + ".tmp")
        nx.write_graphml(g, tmp)
        os.replace(tmp, path)
        return g.number_of_edges()
    raise ValueError(f"unknown format {fmt}")


def _adopt_entry(name: str, path: Path, spec: dict) -> dict:
    """Manifest entry for a file that exists but was not recorded (lost manifest)."""
    try:
        if spec["format"] == "csv":
            with open(path, "r", encoding="utf-8", newline="") as fh:
                records = max(sum(1 for _ in fh) - 1, 0)
        elif spec["format"] == "geojson":
            records = len(json.loads(path.read_text(encoding="utf-8")).get("features", []))
        elif spec["format"] == "json":
            payload = json.loads(path.read_text(encoding="utf-8"))
            records = len(payload) if isinstance(payload, (list, dict)) else 0
        else:
            records = 0
    except (OSError, ValueError):
        records = 0
    return {
        "name": name, "kind": spec["kind"], "format": spec["format"],
        "path": _portable_path(path),
        "source": spec["source"], "status": "adopted", "error": None,
        "records": records, "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def ensure_dataset(name: str, online: bool = False, force: bool = False,
                   ctx: dict | None = None, root: Path | None = None,
                   retries: int = 1, observed_online: bool = False) -> dict:
    """Return the manifest entry for ``name``, downloading or falling back as needed.

    ``observed_online`` additionally allows the live traffic-count, bus-delay
    and STATS19 sources (opt-in: they are large and optional, so plain
    ``online=True`` keeps their deterministic fallback contract).
    """
    if name not in DATASETS:
        raise KeyError(f"unknown dataset '{name}'")
    if name == "tiles":
        return _ensure_tiles_dataset(online, force, dict(ctx or {}), root)
    spec = DATASETS[name]
    ctx = dict(ctx or {})
    path = dataset_path(name, root)
    manifest = load_manifest(root)

    if not force and path.exists() and path.stat().st_size > 0 \
            and name not in manifest["datasets"]:
        # Adopt an untracked file instead of overwriting it with the fallback.
        # Re-read first so entries saved by a concurrent process survive (the
        # race is narrowed, not closed: load->save is unlocked).
        manifest = load_manifest(root)
        manifest["datasets"][name] = _adopt_entry(name, path, spec)
        save_manifest(manifest, root)
        return manifest["datasets"][name]

    if not force and is_cached(name, root):
        entry = manifest["datasets"][name]
        entry["status_cached"] = entry.get("status")
        return entry

    if not force and path.exists() and path.stat().st_size > 0:
        # The file exists but no longer matches its recorded checksum: it may be
        # real user data or a corrupt cache, so never overwrite it silently.
        raise RuntimeError(
            f"cached dataset '{name}' does not match its manifest checksum; "
            "rerun with --force to replace it")

    status, error = "fallback", None
    existing = manifest["datasets"].get(name)
    existing_valid = bool(existing and existing.get("sha256") and path.exists()
                          and _matches_manifest_hash(path, existing["sha256"]))
    fetcher = spec.get("fetch") or (OBSERVED_FETCHERS.get(name) if observed_online else None)
    if online and fetcher is not None:
        for attempt in range(retries + 1):
            try:
                data = fetcher(ctx)
                records = _write_dataset(name, path, data)
                status = "online"
                break
            except Exception as exc:  # noqa: BLE001 - fallback is the contract
                error = f"{type(exc).__name__}: {exc}"
                time.sleep(0.5 * (attempt + 1))
    if status != "online":
        if force and existing_valid and not observed_online:
            # Never clobber a hash-valid cache with the synthetic fallback.
            return {**existing, "status_cached": existing.get("status"),
                    "refresh_error": error or "kept the cached copy: --online not given"}
        records = _write_dataset(name, path, spec["fallback"](ctx))

    entry = {
        "name": name,
        "kind": spec["kind"],
        "format": spec["format"],
        "path": _portable_path(path),
        "source": spec["source"],
        "status": status,
        "error": error,
        "records": records,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    # Re-read before saving: another process (CLI, server) may have added
    # entries since the manifest was loaded, and a stale write would drop them.
    # shortcut: load->save is unlocked, so simultaneous writers can still lose
    # an entry; upgrade to a lock file if concurrent writes become common.
    manifest = load_manifest(root)
    manifest["datasets"][name] = entry
    save_manifest(manifest, root)
    return entry


def ensure_all(online: bool = False, force: bool = False,
               bbox: tuple[float, float, float, float] | None = None,
               root: Path | None = None, names: list[str] | None = None,
               observed_online: bool = False) -> dict:
    """Ensure every requested dataset; one failure does not stop the rest."""
    ctx = {"bbox": bbox} if bbox is not None else {}
    manifest = {"datasets": {}}
    for name in names or DATASETS:
        try:
            manifest["datasets"][name] = ensure_dataset(
                name, online=online, force=force, ctx=ctx, root=root,
                observed_online=observed_online)
        except Exception as exc:  # noqa: BLE001 - partial refresh is the contract
            manifest["datasets"][name] = {
                "name": name, "status": "error", "records": 0,
                "source": DATASETS[name]["source"],
                "error": f"{type(exc).__name__}: {exc}",
            }
    return manifest


def load_dataset(name: str, root: Path | None = None) -> Any:
    """Load a cached dataset (GeoJSON/CSV as Python structures, GraphML as graph)."""
    if name == "tiles":
        manifest = load_tile_manifest(root)
        if manifest is None:
            ensure_dataset("tiles", online=False, root=root)
            manifest = load_tile_manifest(root)
        return manifest
    if not is_cached(name, root):
        ensure_dataset(name, online=False, root=root)
    path = dataset_path(name, root)
    fmt = DATASETS[name]["format"]
    if fmt == "geojson":
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    if fmt == "csv":
        with open(path, "r", encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))
    if fmt == "json":
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    if fmt == "graphml":
        import networkx as nx

        return nx.read_graphml(path)
    raise ValueError(fmt)




def _observed_path(path: str, scenario: dict | None) -> Path:
    """Resolve an observed file path against the scenario file's directory."""
    p = Path(path)
    if p.is_absolute() or not (scenario or {}).get("_path"):
        return p
    return Path(scenario["_path"]).parent / p


def _read_observed_file(path: Path) -> list[dict]:
    """Rows from a scenario-supplied CSV or JSON observed file."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, "r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    elif suffix in (".json", ".geojson"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload.get("records") if isinstance(payload, dict) else payload
    else:
        raise ValueError(f"observed file {path} must be .csv or .json")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"observed file {path} must hold a list of objects")
    return rows


def scenario_observed_rows(name: str, scenario: dict | None) -> list[dict] | None:
    """Inline records or a file path from ``scenario['observed'][name]``.

    The block is a list of records or ``{"records": [...]}`` / ``{"path":
    "..."}``.  Relative paths resolve against the scenario file's directory.
    ``None`` means "not supplied", so the cached dataset then the fallback are
    used - the documented precedence is scenario > cache > fallback.
    """
    observed = (scenario or {}).get("observed")
    if not isinstance(observed, dict) or name not in observed:
        return None
    block = observed[name]
    if isinstance(block, list):
        rows = block
    elif isinstance(block, dict):
        if "records" in block:
            rows = block["records"]
        elif "path" in block:
            rows = _read_observed_file(_observed_path(str(block["path"]), scenario))
        else:
            raise ValueError(f"observed.{name} needs 'records' or 'path'")
    else:
        raise ValueError(f"observed.{name} must be a list or an object")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError(f"observed.{name} records must be a list of objects")
    return [dict(row) for row in rows]


def _observed_rows(name: str, root: Path | None, write_fallback: bool,
                   scenario: dict | None = None) -> tuple[list, str]:
    """Rows and status: scenario-supplied > cached > deterministic fallback.

    ``write_fallback=False`` never mutates ``data/cache``: a missing dataset is
    served from the same fallback table without writing it or the manifest.
    """
    rows = scenario_observed_rows(name, scenario)
    if rows is not None:
        return rows, "scenario"
    if write_fallback or is_cached(name, root):
        rows = load_dataset(name, root)
        status = load_manifest(root)["datasets"].get(name, {}).get("status", "fallback")
        return rows, status
    return DATASETS[name]["fallback"]({}), "fallback"


def load_observed_counts(root: Path | None = None, write_fallback: bool = True,
                         scenario: dict | None = None) -> dict:
    """Observed link counts ready for GEH validation.

    Returns ``{"source", "status", "links": [{"link_id","label","observed",
    "capacity"}], "labels", "observed"}``; ``labels`` and ``observed`` are
    aligned lists for ``validation.validate_counts(modelled, observed,
    labels)``.  Precedence: ``scenario['observed']['traffic_counts']``, then the
    cached dataset, then the deterministic demo table.  ``write_fallback=False``
    keeps a missing dataset's fallback in memory.
    """
    rows, status = _observed_rows("traffic_counts", root, write_fallback, scenario)
    links = []
    for row in rows:
        link_id = str(row.get("link_id") or "")
        if not link_id and row.get("origin") is not None and row.get("destination") is not None:
            link_id = f"{row['origin']}->{row['destination']}"
        links.append({"link_id": link_id,
                      "label": str(row.get("label") or link_id),
                      "observed": float(row.get("observed_flow", row.get("count", 0)) or 0),
                      "capacity": float(row.get("capacity", 0) or 0)})
    return {"source": "traffic_counts", "status": status,
            "links": links, "labels": [row["label"] for row in links],
            "observed": [row["observed"] for row in links]}


def load_bus_delays(root: Path | None = None, write_fallback: bool = True,
                    scenario: dict | None = None) -> dict:
    """Bus-delay benchmark rows: modelled and forecast minutes by period.

    ``modelled_min`` and ``forecast_min`` feed
    ``validation.benchmark_bus_delay(modelled_min, forecast_min)``.  The same
    scenario > cache > fallback precedence applies, and
    ``write_fallback=False`` keeps a missing dataset's fallback in memory.
    """
    rows, status = _observed_rows("bus_delays", root, write_fallback, scenario)
    modelled: dict[str, float] = {}
    forecast: dict[str, float] = {}
    for row in rows:
        period = str(row.get("period", "")).strip()
        if not period:
            continue
        modelled[period] = float(row.get("modelled_min", 0) or 0)
        forecast[period] = float(row.get("forecast_min", 0) or 0)
    return {"source": "bus_delays", "status": status,
            "modelled_min": modelled, "forecast_min": forecast, "rows": rows}


def load_stats19(root: Path | None = None, write_fallback: bool = True,
                 scenario: dict | None = None) -> dict:
    """STATS19 collisions flattened for safety analysis.

    Returns the collisions with their casualties/vehicles, a flat casualty list
    carrying ``group`` + ``severity`` for ``safety.casualty_risk``, and counts.
    The same scenario > cache > fallback precedence applies, and
    ``write_fallback=False`` keeps a missing dataset's fallback in memory.
    """
    records, status = _observed_rows("stats19", root, write_fallback, scenario)
    collisions: list[dict] = []
    casualties: list[dict] = []
    for record in records:
        row = dict(record)
        collision_id = str(row.get("collision_id") or len(collisions) + 1)
        row_casualties = [dict(casualty) for casualty in row.get("casualties", [])]
        for index, casualty in enumerate(row_casualties):
            flat = dict(casualty)
            flat.setdefault("group", "Unknown")
            flat["collision_id"] = collision_id
            flat["casualty_index"] = index
            casualties.append(flat)
        row["casualties"] = row_casualties
        row["vehicles"] = [dict(vehicle) for vehicle in row.get("vehicles", [])]
        collisions.append(row)
    ksi = sum(1 for casualty in casualties
              if str(casualty.get("severity", "")).lower() in ("fatal", "serious", "1", "2"))
    return {"source": "stats19", "status": status,
            "collisions": collisions, "casualties": casualties,
            "counts": {"collisions": len(collisions),
                       "casualties": len(casualties), "ksi": ksi}}


def verify_observed_data(root: Path | None = None) -> tuple[bool, list[str]]:
    """Check the observed-data datasets and their loaders.

    A dataset with a manifest entry must still match its checksum; a missing
    dataset is allowed because every loader has a deterministic fallback.  The
    loaders are then exercised in read-only mode so a malformed cached file is
    reported instead of silently falling back.
    """
    problems: list[str] = []
    manifest = load_manifest(root)["datasets"]
    for name in OBSERVED_DATASETS:
        if manifest.get(name) and not is_cached(name, root):
            problems.append(
                f"{name}: cached file is missing or does not match its manifest checksum")
    try:
        counts = load_observed_counts(root, write_fallback=False)
        if not counts["observed"] or len(counts["observed"]) != len(counts["labels"]):
            problems.append("traffic_counts: no aligned count pairs")
        elif any(value < 0 for value in counts["observed"]):
            problems.append("traffic_counts: negative observed count")
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        problems.append(f"traffic_counts: {type(exc).__name__}: {exc}")
    try:
        buses = load_bus_delays(root, write_fallback=False)
        if not buses["modelled_min"]:
            problems.append("bus_delays: no modelled periods")
        elif any(value < 0 for value in buses["modelled_min"].values()):
            problems.append("bus_delays: negative modelled delay")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"bus_delays: {type(exc).__name__}: {exc}")
    try:
        stats = load_stats19(root, write_fallback=False)
        if stats["counts"]["collisions"] <= 0:
            problems.append("stats19: no collisions")
        if stats["counts"]["ksi"] > stats["counts"]["casualties"]:
            problems.append("stats19: KSI exceeds casualties")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"stats19: {type(exc).__name__}: {exc}")
    return (not problems, problems)


def verify_cache(root: Path | None = None) -> tuple[bool, list[str]]:
    """Check every manifest entry against the bytes on disk."""
    manifest = load_manifest(root)
    problems = []
    for name, entry in manifest["datasets"].items():
        if name == "tiles":
            ok, tile_problems, _ = verify_tiles(root)
            if not ok:
                problems.extend(tile_problems)
            continue
        path = dataset_path(name, root)
        expected = entry.get("sha256")
        if not path.exists():
            problems.append(f"{name}: missing file {path}")
        elif expected and not _matches_manifest_hash(path, expected):
            problems.append(f"{name}: checksum mismatch")
        elif path.stat().st_size == 0:
            problems.append(f"{name}: empty file")
    return (not problems, problems)


# The fallbacks compose borough -> MSOA -> LSOA; these helpers load whichever
# representation is in the cache so the chain works online and offline.
def _get_boroughs(ctx: dict) -> list[dict]:
    try:
        return load_dataset("boroughs")["features"]
    except Exception:
        return fallback_boroughs(ctx)["features"]


def _get_msoa(ctx: dict) -> dict:
    try:
        return load_dataset("msoa")
    except Exception:
        return fallback_msoa(ctx)


# ---------------------------------------------------------------------------
# Place suggestion: nearest LAD / stop and UK place-name search
# ---------------------------------------------------------------------------
_SUGGEST: dict[str, Any] = {}


def _feature_centroid(geometry: dict) -> tuple[float, float] | None:
    for ring in _geometry_rings(geometry):
        pts = [p for p in ring if len(p) >= 2]
        if pts:
            return (sum(float(p[0]) for p in pts) / len(pts),
                    sum(float(p[1]) for p in pts) / len(pts))
    return None


def _lad_points() -> list[dict]:
    """LAD centroids from the cached lad_uk, or the deterministic fallback."""
    if "lad" in _SUGGEST:
        return _SUGGEST["lad"]
    features = []
    try:
        features = load_dataset("lad_uk").get("features", [])
    except Exception:
        features = []
    if not features:
        features = fallback_lad_uk({}).get("features", [])
    points = []
    for feat in features:
        props = feat.get("properties") or {}
        centre = _feature_centroid(feat.get("geometry") or {})
        if centre is None:
            continue
        name = str(props.get("name") or "")
        points.append({"name": name, "code": str(props.get("code") or ""),
                       "nation": str(props.get("nation") or ""),
                       "population": props.get("population") or 0,
                       "lon": centre[0], "lat": centre[1], "low": name.lower()})
    _SUGGEST["lad"] = points
    return points


def _stop_point(row: dict) -> tuple | None:
    """Compact stop record ``(atco, lon, lat, name)`` (NearestIndex reads [1], [2])."""
    try:
        return (str(row.get("ATCOCode", "")), float(row["Longitude"]),
                float(row["Latitude"]), str(row.get("CommonName", "")))
    except (KeyError, TypeError, ValueError):
        return None


def _stop_points() -> list[tuple]:
    """NaPTAN stops (UK first, then London) as compact records for the index/search."""
    if "stops" in _SUGGEST:
        return _SUGGEST["stops"]
    points: list[tuple] = []
    # Stream the CSV: materialising every row first costs hundreds of MB.  UK-wide
    # stops come first, then the detailed London extract.
    for name in ("naptan_uk", "naptan"):
        if not is_cached(name):
            continue
        with open(dataset_path(name), "r", encoding="utf-8", newline="") as fh:
            for row in csv.DictReader(fh):
                point = _stop_point(row)
                if point is not None:
                    points.append(point)
    if not points:
        for row in fallback_naptan({}):
            point = _stop_point(row)
            if point is not None:
                points.append(point)
    _SUGGEST["stops"] = points
    return points


def _nearest_lad(lon: float, lat: float) -> dict | None:
    index = _SUGGEST.get("lad_index")
    if index is None:
        index = _SUGGEST["lad_index"] = NearestIndex(_lad_points())
    item, dist = index.nearest(lon, lat)
    return None if item is None else {**item, "distance_m": round(dist, 1)}


def _nearest_stop(lon: float, lat: float) -> dict | None:
    index = _SUGGEST.get("stop_index")
    if index is None:
        index = _SUGGEST["stop_index"] = NearestIndex(_stop_points())
    item, dist = index.nearest(lon, lat)
    if item is None:
        return None
    return {"atco": item[0], "lon": item[1], "lat": item[2], "name": item[3],
            "distance_m": round(dist, 1)}


def _place_entries() -> list[tuple]:
    """Search rows (kind_rank, low, name, lon, lat, kind); built once per process."""
    if "place_entries" not in _SUGGEST:
        entries = [(0, p["low"], p["name"], p["lon"], p["lat"], "lad")
                   for p in _lad_points()]
        entries += [(0, name.lower(), name, c["lon"], c["lat"], "city")
                    for name, c in UK_CITIES.items()]
        entries += [(1, p[3].lower(), p[3], p[1], p[2], "stop") for p in _stop_points()]
        _SUGGEST["place_entries"] = entries
    return _SUGGEST["place_entries"]


def _place_matches(q: str, limit: int = 8) -> list[dict]:
    """Case-insensitive UK place/station search: prefix matches rank first."""
    needle = q.strip().lower()
    if not needle:
        return []
    scored = []
    for kind_rank, low, name, lon, lat, kind in _place_entries():
        if low.startswith(needle):
            scored.append((0, kind_rank, len(name), name, lon, lat, kind))
        elif needle in low:
            scored.append((1, kind_rank, len(name), name, lon, lat, kind))
    scored.sort()
    out: list[dict] = []
    seen: set[tuple] = set()
    for rank, _, _, name, lon, lat, kind in scored:
        key = (name.lower(), round(lon, 2), round(lat, 2))
        if key in seen:
            continue
        seen.add(key)
        out.append({"name": name, "lon": lon, "lat": lat, "kind": kind,
                    "match": "prefix" if rank == 0 else "substring"})
        if len(out) >= limit:
            break
    return out


def suggest_location(lon: float | None, lat: float | None,
                     q: str | None = None) -> dict:
    """Suggest a UK place for a coordinate and/or a free-text query.

    Returns ``name``/``lon``/``lat`` plus the nearest Local Authority District
    (``lad``) and NaPTAN stop (``naptan``, each with ``distance_m``) and up to
    eight ranked ``matches`` when ``q`` is given.  Nearest lookups use a grid
    index, never a linear scan over every stop.
    """
    matches = _place_matches(q) if q else []
    name = matches[0]["name"] if matches else ""
    if (lon is None or lat is None) and matches:
        lon, lat = matches[0]["lon"], matches[0]["lat"]
    if lon is None or lat is None:
        return {"name": name or None, "lon": None, "lat": None, "lad": None,
                "naptan": None, "matches": matches}
    lon, lat = float(lon), float(lat)
    lad = _nearest_lad(lon, lat)
    stop = _nearest_stop(lon, lat)
    return {"name": name or (lad or {}).get("name") or "", "lon": lon, "lat": lat,
            "lad": lad, "naptan": stop, "matches": matches}


# CIVE70120 curriculum analytics: data hygiene and model parsimony
# ---------------------------------------------------------------------------
def conditional_mean_imputation(records: list[dict], target: str,
                                strata: tuple[str, ...] = ("car_ownership",),
                                fallback=None) -> tuple[list[dict], dict]:
    """Conditional-mean imputation of missing values by stratum (e.g. income by car ownership)."""
    filled = [dict(r) for r in records]

    def as_number(value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    groups: dict[str, list[float]] = {}
    observed: list[float] = []
    for row in filled:
        value = as_number(row.get(target))
        if value is None:
            continue
        key = "|".join(str(row.get(s, "")) for s in strata)
        groups.setdefault(key, []).append(value)
        observed.append(value)
    stratum_means = {key: sum(vals) / len(vals) for key, vals in groups.items()}
    global_mean = sum(observed) / len(observed) if observed else None
    fallback_mean = fallback if fallback is not None else global_mean
    imputed = 0
    for row in filled:
        if as_number(row.get(target)) is not None:
            continue
        key = "|".join(str(row.get(s, "")) for s in strata)
        value = stratum_means.get(key, fallback_mean)
        if value is None:
            continue
        row[target] = value
        imputed += 1
    return filled, {"imputed": imputed, "stratum_means": stratum_means,
                    "fallback_mean": fallback_mean}


def information_criteria(log_likelihood: float, n_params: int, n_obs: int) -> dict:
    """AIC = 2k - 2LL and BIC = k ln(n) - 2LL for model-parsimony comparison."""
    ll = float(log_likelihood)
    return {
        "log_likelihood": ll,
        "aic": 2.0 * n_params - 2.0 * ll,
        "bic": n_params * math.log(n_obs) - 2.0 * ll,
    }
