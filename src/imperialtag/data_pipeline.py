"""Data pipeline: download, cache and verify the London evidence base.

Every dataset goes through :func:`ensure_dataset`, which

1. returns the cached copy if present and valid;
2. otherwise tries the live source (only when ``online=True``), with retries;
3. otherwise writes a deterministic, London-calibrated fallback.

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
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT

DEFAULT_BBOX = (-0.55, 51.25, 0.25, 51.75)  # Greater London
UK_BBOX = (-8.65, 49.90, 1.77, 60.86)  # Great Britain extent, used by web.py tile checks
USER_AGENT = "ImperialTAG-CIVE70120/1.0"
MANIFEST_NAME = "manifest.json"

# Offline basemap tiles ------------------------------------------------------
TILE_SIZE = 256
TILE_BBOX = (-0.52, 51.28, 0.34, 51.70)  # Greater London
TILE_ZOOMS = (10, 11, 12, 13, 14)
TILE_MANIFEST = "manifest.json"
CARTO_TILE_URL = "https://a.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png"
OSM_TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


# ---------------------------------------------------------------------------
# Paths and manifest
# ---------------------------------------------------------------------------
def data_dir(root: Path | None = None) -> Path:
    root = root or PROJECT_ROOT
    d = Path(os.environ.get("IMPERIALTAG_DATA") or os.environ.get("LONDONTAG_DATA", root / "data")) / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _manifest_path(root: Path | None = None) -> Path:
    return data_dir(root) / MANIFEST_NAME


def load_manifest(root: Path | None = None) -> dict:
    p = _manifest_path(root)
    if p.exists():
        with open(p, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {"generated": None, "datasets": {}}


def save_manifest(manifest: dict, root: Path | None = None) -> None:
    manifest["generated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with open(_manifest_path(root), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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
    return entry["sha256"] == sha256_file(p)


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

                if params:
                    url = url + "?" + urllib.parse.urlencode(params)
                req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return resp.read()
        except Exception as exc:  # noqa: BLE001 - retried then re-raised
            last = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"HTTP fetch failed for {url}: {last}")


def _arcgis_query(service: str, bbox: tuple[float, float, float, float],
                  fields: str = "*", extra: str = "") -> bytes:
    base = ("https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services/"
            f"{service}/FeatureServer/0/query")
    xmin, ymin, xmax, ymax = bbox
    params = (
        "?where=1%3D1&outFields=" + fields + "&f=geojson"
        f"&geometry={xmin},{ymin},{xmax},{ymax}"
        "&geometryType=esriGeometryEnvelope&spatialRel=esriSpatialRelIntersects"
        + extra
    )
    return _http_get(base + params, timeout=120)


def _arcgis_query_all(service: str, bbox: tuple[float, float, float, float],
                      fields: str = "*", page_size: int = 1000) -> dict:
    """Page through the ArcGIS feature service (it caps responses at 2000)."""
    features: list = []
    offset = 0
    while True:
        raw = _arcgis_query(service, bbox, fields,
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
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, separators=(",", ":") if path.suffix == ".geojson" else None,
                  indent=None if path.suffix == ".geojson" else 2)
        if path.suffix != ".geojson":
            fh.write("\n")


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
    rng = _rng("msoa")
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


def fallback_osm_graph(kind: str, ctx: dict):
    import networkx as nx

    rng = _rng(f"osm_{kind}")
    xmin, ymin, xmax, ymax = ctx.get("bbox", DEFAULT_BBOX)
    # London-calibrated street density: ~14 nodes/km^2 walk, ~4 drive, ~0.5 rail.
    spacing = {"walk": 0.0022, "drive": 0.0042, "rail": 0.012}.get(kind, 0.003)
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
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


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


def _nomis_table(dataset: str, codes: list[str]) -> list[dict]:
    """Fetch a Nomis Census 2021 table for the given local authority ONS codes."""
    raw = _http_get(f"https://www.nomisweb.co.uk/api/v01/dataset/{dataset}.data.csv",
                    params={"geography": ",".join(codes), "measures": "20100",
                            "time": "2021"}, timeout=180)
    import io

    text = raw.decode("utf-8-sig", errors="replace")
    return list(csv.DictReader(io.StringIO(text)))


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
    households: dict[str, int] = {}
    car_owning: dict[str, float] = {}
    cars_total: dict[str, float] = {}
    employed: dict[str, float] = {}
    for row in tables["NM_2021_1"]:
        code = row.get("GEOGRAPHY_CODE")
        if code in name_of and row.get("C2021_RESTYPE_3") == "0":
            pop[code] = int(float(row["OBS_VALUE"]))
    for row in tables["NM_2063_1"]:
        code = row.get("GEOGRAPHY_CODE")
        if code not in name_of:
            continue
        cat = row.get("C2021_CARS_5")
        value = float(row["OBS_VALUE"])
        if cat == "0":
            households[code] = int(value)
        elif cat == "1":
            car_owning.setdefault(code, 0.0)
            cars_total.setdefault(code, 0.0)
        elif cat in ("2", "3", "4"):
            cars = {"2": 1, "3": 2, "4": 3}[cat]
            car_owning[code] = car_owning.get(code, 0.0) + value
            cars_total[code] = cars_total.get(code, 0.0) + cars * value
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
                    params={"dataFormat": "csv", "stopAreaTypeCode": "BCS"}, timeout=180)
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
        raise RuntimeError("NaPTAN returned no stops in the London bbox")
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
        raise RuntimeError("Overpass unavailable for all mirrors")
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
        for a, b in zip(nodes[:-1], nodes[1:]):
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


def fallback_tile_png(z: int, x: int, y: int) -> bytes:
    """Deterministic branded grid tile used when a tile cannot be downloaded."""
    from io import BytesIO

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (TILE_SIZE, TILE_SIZE), (245, 245, 245))
    draw = ImageDraw.Draw(img)
    for i in range(0, TILE_SIZE + 1, 64):
        draw.line([(i, 0), (i, TILE_SIZE)], fill=(228, 228, 233), width=1)
        draw.line([(0, i), (TILE_SIZE, i)], fill=(228, 228, 233), width=1)
    draw.rectangle([0, 0, TILE_SIZE - 1, TILE_SIZE - 1], outline=(220, 220, 226))
    draw.rectangle([0, 0, 6, 6], fill=(0, 0, 205))
    draw.text((8, TILE_SIZE - 20), f"{z}/{x}/{y}", fill=(112, 128, 144))
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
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


def _download_tile(z: int, x: int, y: int, root: Path | None) -> str:
    """Download a tile, preferring Positron and falling back to OSM. Returns provider."""
    raw = b""
    try:
        raw = _http_get(CARTO_TILE_URL.format(z=z, x=x, y=y), timeout=30, retries=1)
    except Exception:
        raw = b""
    provider = "carto"
    if not raw.startswith(b"\x89PNG\r\n\x1a\n") or _looks_blank_tile(raw):
        raw = _http_get(OSM_TILE_URL.format(z=z, x=x, y=y), timeout=45, retries=1)
        provider = "osm"
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("tile server did not return a PNG")
    path = tile_path(z, x, y, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return provider


def _tile_manifest_path(root: Path | None = None) -> Path:
    return tiles_dir(root) / TILE_MANIFEST


def load_tile_manifest(root: Path | None = None) -> dict | None:
    p = _tile_manifest_path(root)
    if not p.exists():
        return None
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _tiles_present(manifest: dict | None, root: Path | None = None) -> bool:
    if not manifest or not manifest.get("tiles"):
        return False
    for key in manifest["tiles"]:
        z, x, y = (int(v) for v in key.split("/"))
        if not tile_path(z, x, y, root).exists():
            return False
    return True


def _aggregate_tile_hash(entries: dict[str, dict]) -> str:
    h = hashlib.sha256()
    for key in sorted(entries):
        h.update(f"{key}:{entries[key]['sha256']}\n".encode())
    return h.hexdigest()


def ensure_tile_cache(online: bool = False, force: bool = False,
                      bbox: tuple[float, float, float, float] = TILE_BBOX,
                      zooms: tuple[int, ...] = TILE_ZOOMS, root: Path | None = None,
                      workers: int = 6) -> dict:
    """Populate data/tiles/{z}/{x}/{y}.png and its checksummed manifest."""
    existing = load_tile_manifest(root)
    if (existing and not force and existing.get("bbox") == list(bbox)
            and existing.get("zooms") == list(zooms)
            and _tiles_present(existing, root)):
        return existing
    jobs = [(z, x, y) for z in zooms for (x, y) in tiles_for_bbox(bbox, z)]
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
                return _download_tile(z, x, y, root)
            except Exception:
                return "failed"

        with ThreadPoolExecutor(max_workers=workers) as ex:
            for job, status in zip(jobs, ex.map(work, jobs)):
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
        "schema": "londontag.tiles/1",
        "bbox": list(bbox),
        "zooms": list(zooms),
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
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=1)
        fh.write("\n")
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
    if not force and manifest_file.exists():
        tiles = load_tile_manifest(root)
        if tiles and _tiles_present(tiles, root):
            entry = main["datasets"].get("tiles")
            if entry and entry.get("sha256") == tiles.get("aggregate_sha256"):
                return entry
    tiles = ensure_tile_cache(online=online, force=force,
                              bbox=tuple(ctx.get("bbox", TILE_BBOX)), root=root,
                              workers=int(ctx.get("workers", 6)))
    entry = {
        "name": "tiles", "kind": "tiles", "format": "tiles",
        "path": str(tiles_dir(root)),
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
    "tiles": {"filename": "tiles/manifest.json", "format": "tiles", "kind": "tiles",
              "fetch": None, "fallback": None,
              "source": "CartoDB Positron / OpenStreetMap PNG tiles"},
}


def _write_dataset(name: str, path: Path, data: Any) -> int:
    spec = DATASETS[name]
    fmt = spec["format"]
    if fmt == "geojson":
        _write_json(path, data)
        return len(data.get("features", []))
    if fmt == "csv":
        rows = list(data)
        if not rows:
            raise RuntimeError(f"{name}: empty table")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)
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
        nx.write_graphml(g, path)
        return g.number_of_edges()
    raise ValueError(f"unknown format {fmt}")


def ensure_dataset(name: str, online: bool = False, force: bool = False,
                   ctx: dict | None = None, root: Path | None = None,
                   retries: int = 1) -> dict:
    """Return the manifest entry for ``name``, downloading or falling back as needed."""
    if name not in DATASETS:
        raise KeyError(f"unknown dataset '{name}'")
    if name == "tiles":
        return _ensure_tiles_dataset(online, force, dict(ctx or {}), root)
    spec = DATASETS[name]
    ctx = dict(ctx or {})
    path = dataset_path(name, root)
    manifest = load_manifest(root)

    if not force and is_cached(name, root):
        entry = manifest["datasets"][name]
        entry["status_cached"] = entry.get("status")
        return entry

    status, error = "fallback", None
    if online:
        for attempt in range(retries + 1):
            try:
                data = spec["fetch"](ctx)
                records = _write_dataset(name, path, data)
                status = "online"
                break
            except Exception as exc:  # noqa: BLE001 - fallback is the contract
                error = f"{type(exc).__name__}: {exc}"
                time.sleep(0.5 * (attempt + 1))
    if status != "online":
        records = _write_dataset(name, path, spec["fallback"](ctx))

    entry = {
        "name": name,
        "kind": spec["kind"],
        "format": spec["format"],
        "path": str(path.relative_to(PROJECT_ROOT)) if path.is_relative_to(PROJECT_ROOT) else str(path),
        "source": spec["source"],
        "status": status,
        "error": error,
        "records": records,
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    manifest["datasets"][name] = entry
    save_manifest(manifest, root)
    return entry


def ensure_all(online: bool = False, force: bool = False,
               bbox: tuple[float, float, float, float] | None = None,
               root: Path | None = None, names: list[str] | None = None) -> dict:
    ctx = {"bbox": bbox} if bbox is not None else {}
    manifest = {"datasets": {}}
    for name in names or DATASETS:
        manifest["datasets"][name] = ensure_dataset(name, online=online, force=force,
                                                   ctx=ctx, root=root)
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
    if fmt == "graphml":
        import networkx as nx

        return nx.read_graphml(path)
    raise ValueError(fmt)


def suggest_location(lon: float | None = None, lat: float | None = None, q: str | None = None) -> dict:
    """Nearest NaPTAN stop (cached dataset, fallback when absent) for a point or text query."""
    try:
        stops = load_dataset("naptan")
    except Exception:
        stops = fallback_naptan({})
    points = []
    for row in stops or []:
        try:
            points.append({
                "code": str(row.get("ATCOCode", "")),
                "name": str(row.get("CommonName", "")),
                "lon": float(row["Longitude"]),
                "lat": float(row["Latitude"]),
                "stop_type": str(row.get("StopType", "")),
            })
        except (KeyError, TypeError, ValueError):
            continue
    has_point = lon is not None and lat is not None
    query = q.strip() if isinstance(q, str) and q.strip() else None
    candidates = points
    if query:
        matches = [p for p in points if query.lower() in p["name"].lower()]
        if matches:
            candidates = matches
        elif not has_point:
            # shortcut: substring match only, no fuzzy or geocoded place search
            candidates = []
    best = None
    if candidates:
        if has_point:
            best = min(candidates, key=lambda p: haversine_km(lon, lat, p["lon"], p["lat"]))
        else:
            best = candidates[0]
    naptan = None
    if best is not None:
        naptan = dict(best)
        naptan["distance_m"] = (round(haversine_km(lon, lat, best["lon"], best["lat"]) * 1000, 1)
                                if has_point else None)
    return {
        "lon": lon if has_point else (best["lon"] if best else None),
        "lat": lat if has_point else (best["lat"] if best else None),
        "query": q,
        "naptan": naptan,
    }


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
        if not path.exists():
            problems.append(f"{name}: missing file {path}")
        elif sha256_file(path) != entry.get("sha256"):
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
