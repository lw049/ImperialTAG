"""Local web application: static frontend + JSON appraisal API.

Zero external services: the stdlib HTTP server serves the Imperial-branded SPA
and the same Python appraisal engine used by the CLI.  The frontend recalculates
live on slider changes through ``POST /api/evaluate``.
"""

from __future__ import annotations

import copy
import io
import json
import mimetypes
import re
import shutil
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from . import bid_rent, data_pipeline, flyvbjerg_audit, sifting, teaching, tour_abm
from .config import (PROJECT_ROOT, ScenarioError, apply_overrides, load_scenario,
                     normalise_scenario, save_scenario, scenarios_dir, validate_scenario)
from .data_pipeline import _feature_centroid, fallback_tile_png, load_dataset, tile_path
from .model import run_model
from .inspector import trace_od
from .reporting import assemble_result, write_outputs
from .research_web import (api_abm, api_bid_rent, api_governance,
                           meta as research_meta)
from .spatial import haversine_m

STATIC_DIR = Path(__file__).resolve().parent / "static"
TILE_ROUTE = re.compile(r"^/tiles/(\d{1,2})/(\d+)/(\d+)\.png$")
_CACHE: dict[str, dict] = {}
_CACHE_LOCK = threading.Lock()
# Each entry keeps the full run (~4 MB), so a small cap bounds memory.
_CACHE_MAX = 8
_STUDIO_LOCK = threading.Lock()
_RUN_LOCK = threading.RLock()
# slug -> scenario file, rebuilt only when the scenario directory changes.
_SCENARIO_INDEX: dict = {}
_SUGGEST_CACHE: dict[str, list] = {}
BENCHMARK_SLUGS = frozenset({"wlo", "sl11"})
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class ApiError(Exception):
    """A request-level failure with an HTTP status and optional field errors."""

    def __init__(self, status: int, message: str, errors: list[str] | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.errors = errors or []



def _scenario_stamp(slug: str) -> int:
    """Modification stamp of the file that holds ``slug`` (0 when unknown)."""
    try:
        path = _scenario_file(slug)
    except ApiError:
        return 0
    if not path.exists():
        path = _find_scenario(slug)
    try:
        return path.stat().st_mtime_ns if path is not None else 0
    except OSError:
        return 0


def _cache_key(slug: str, overrides: dict) -> str:
    # Include the file mtime so an edited scenario cannot be served a stale result.
    return f"{slug}:{_scenario_stamp(slug)}:" + json.dumps(overrides or {}, sort_keys=True)


def _cached(slug: str, overrides: dict) -> dict | None:
    key = _cache_key(slug, overrides)
    with _CACHE_LOCK:
        result = _CACHE.pop(key, None)
        if result is not None:
            _CACHE[key] = result  # most recently used goes last
        return result


def _store(slug: str, overrides: dict, result: dict) -> None:
    key = _cache_key(slug, overrides)
    with _CACHE_LOCK:
        _CACHE.pop(key, None)
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = result


def _evict(slug: str) -> None:
    with _CACHE_LOCK:
        for key in [k for k in _CACHE if k == slug or k.startswith(slug + ":")]:
            _CACHE.pop(key, None)


def _scenario_file(slug: str) -> Path:
    slug = str(slug)
    if not _SLUG_RE.match(slug):
        raise ApiError(404, f"Scenario not found: {slug}")
    return scenarios_dir() / f"{slug}.json"


def _scenario_index() -> dict[str, Path]:
    """slug -> scenario file, rebuilt only when the directory changes.

    Write paths clear the cache; a file edited outside the app keeps its slug,
    so the directory mtime is enough to notice added or removed files.
    """
    directory = scenarios_dir()
    try:
        stamp = directory.stat().st_mtime_ns
    except OSError:
        stamp = 0
    cached = _SCENARIO_INDEX
    if cached.get("stamp") == stamp and cached.get("dir") == str(directory):
        return cached["by_slug"]
    by_slug: dict[str, Path] = {}
    for path in sorted(directory.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict):
            continue
        slug = raw.get("slug")
        if isinstance(slug, str) and slug and slug not in by_slug:
            by_slug[slug] = path
    _SCENARIO_INDEX.update({"stamp": stamp, "dir": str(directory), "by_slug": by_slug})
    return by_slug


def _find_scenario(slug: str) -> Path | None:
    """Scenario file holding ``slug``; its file name need not match the slug."""
    return _scenario_index().get(str(slug))


def _existing_scenario_file(slug: str) -> Path:
    """Resolve a listed scenario even when its file name differs from its slug."""
    _scenario_file(slug)  # slug syntax first: never touch the filesystem on bad input
    path = _find_scenario(slug)
    if path is None:
        raise ApiError(404, f"Scenario not found: {slug}")
    return path


def _summary_from_result(result: dict) -> dict:
    kpis = result.get("kpis", {}) or {}
    mc = result.get("monte_carlo", {}) or {}
    shares = (result.get("tables", {}) or {}).get("mode_share", {}) or {}
    base, scheme = shares.get("base", {}) or {}, shares.get("scheme", {}) or {}
    equity = (result.get("tables", {}) or {}).get("equity", {}) or {}
    hs = result.get("healthy_streets") or {}
    hs_overall = hs.get("overall") or {}
    mode_shift = {mode: round((float(scheme.get(mode, 0)) - float(base.get(mode, 0))) * 100, 2)
                  for mode in sorted(set(base) | set(scheme))}
    return {
        "bcr": kpis.get("bcr"), "npv_m": kpis.get("npv_m"),
        "vfm_rating": kpis.get("vfm_rating"),
        "benefits_m": kpis.get("benefits_m"), "costs_m": kpis.get("costs_m"),
        "p5": mc.get("p5"), "p50": mc.get("p50"), "p95": mc.get("p95"),
        "prob_bcr_gt_1": mc.get("prob_bcr_gt_1"),
        "mode_shift_pp": mode_shift,
        "cycle_share_scheme": scheme.get("cycle"),
        "cycle_shift_pp": mode_shift.get("cycle"),
        "severance_flags": equity.get("zones_flagged", 0),
        "severance_major": equity.get("major", 0),
        "healthy_streets": ({"existing_pct": hs_overall.get("existing_pct"),
                             "proposed_pct": hs_overall.get("proposed_pct"),
                             "delta_pct": hs_overall.get("delta_pct"),
                             "red_flag_status": hs.get("red_flag_status")}
                            if hs else None),
    }


def scenario_summary(slug: str) -> dict | None:
    """Cached KPI summary from the in-memory run or the last exported result."""
    cached = _cached(slug, {})
    if cached is not None:
        return _summary_from_result(cached)
    path = PROJECT_ROOT / "outputs" / slug / "result.json"
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return _summary_from_result(json.load(fh))
    except Exception:
        return None


def list_scenarios() -> list[dict]:
    out = []
    for path in sorted(scenarios_dir().glob("*.json")):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        slug = raw.get("slug", path.stem)
        if not isinstance(slug, str) or not _SLUG_RE.match(slug):
            slug = path.stem
        out.append({"slug": slug, "name": str(raw.get("name", path.stem)),
                    "description": str(raw.get("description", "")),
                    "protected": slug in BENCHMARK_SLUGS,
                    "kpis": scenario_summary(slug)})
    return out


def _payload_errors(raw: dict) -> list[str]:
    errors = list(validate_scenario(raw))
    slug = str(raw.get("slug", "") or "")
    if slug and not _SLUG_RE.match(slug):
        errors.append("slug must be lowercase letters, numbers and hyphens (max 64)")
    if not errors:
        try:
            normalise_scenario(raw)
        except ScenarioError as exc:
            errors = [line.strip().lstrip("-").strip()
                      for line in str(exc).splitlines()
                      if line.strip() and not line.startswith("Invalid scenario")]
    return errors


def create_scenario(raw) -> dict:
    """Validate, persist, run and export a new scenario; returns state.json."""
    if not isinstance(raw, dict):
        raise ApiError(422, "Invalid scenario", ["payload must be a JSON object"])
    raw = dict(raw)
    overwrite_flag = raw.pop("overwrite", False)
    if isinstance(raw.get("scenario"), dict):
        inner = dict(raw["scenario"])
        overwrite_flag = inner.pop("overwrite", overwrite_flag)
        raw = inner
    overwrite = overwrite_flag is True or (
        isinstance(overwrite_flag, str) and overwrite_flag.strip().lower() == "true")
    errors = _payload_errors(raw)
    if errors:
        raise ApiError(422, "Invalid scenario", errors)
    try:
        scenario = normalise_scenario(raw)
    except ScenarioError as exc:
        raise ApiError(422, "Invalid scenario", [str(exc)]) from None
    except (TypeError, AttributeError, KeyError, ValueError) as exc:
        raise ApiError(422, "Invalid scenario", [f"malformed scenario structure: {exc}"]) from None
    slug = scenario["slug"]
    path = _scenario_file(slug)
    path = _find_scenario(slug) or path  # an existing copy may sit under another file name
    with _STUDIO_LOCK:
        if path.exists() and slug in BENCHMARK_SLUGS:
            raise ApiError(403, f"Benchmark scenario '{slug}' is protected")
        if path.exists() and not overwrite:
            raise ApiError(409, f"Scenario already exists: {slug}")
        save_scenario(scenario, path)
        _evict(slug)
        _SCENARIO_INDEX.clear()
    with _RUN_LOCK:
        result = evaluate(slug, {})
        out_dir = PROJECT_ROOT / "outputs" / slug
        write_outputs(result["_run"], public_result(result), out_dir)
        with open(out_dir / "state.json", "r", encoding="utf-8") as fh:
            return json.load(fh)


def clone_scenario(source_slug: str, payload: dict) -> dict:
    source = _existing_scenario_file(source_slug)
    with open(source, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    new_slug = str(payload.get("slug") or payload.get("new_slug") or "").strip().lower()
    if not _SLUG_RE.match(new_slug):
        raise ApiError(422, "Invalid clone", ["slug must be lowercase letters, numbers and hyphens (max 64)"])
    if new_slug == source_slug:
        raise ApiError(422, "Invalid clone", ["slug must differ from the source scenario"])
    new_name = str(payload.get("name") or payload.get("new_name") or f"{raw.get('name', source_slug)} (variant)").strip()
    if not new_name:
        raise ApiError(422, "Invalid clone", ["name must not be empty"])
    dest = _scenario_file(new_slug)
    with _STUDIO_LOCK:
        if new_slug in BENCHMARK_SLUGS:
            raise ApiError(403, f"Benchmark scenario '{new_slug}' is protected")
        if dest.exists():
            raise ApiError(409, f"Scenario already exists: {new_slug}")
        raw = copy.deepcopy(raw)
        raw["slug"] = new_slug
        raw["name"] = new_name
        try:
            scenario = normalise_scenario(raw)
        except ScenarioError as exc:
            raise ApiError(422, "Invalid clone", [str(exc)]) from None
        except (TypeError, AttributeError, KeyError, ValueError) as exc:
            raise ApiError(422, "Invalid clone", [f"malformed scenario structure: {exc}"]) from None
        save_scenario(scenario, dest)
    _evict(new_slug)
    _SCENARIO_INDEX.clear()
    return {"slug": new_slug, "name": new_name,
            "scenario": {k: v for k, v in scenario.items() if not k.startswith("_")}}


def delete_scenario(slug: str) -> dict:
    if slug in BENCHMARK_SLUGS:
        raise ApiError(403, f"Benchmark scenario '{slug}' is protected")
    path = _existing_scenario_file(slug)
    with _STUDIO_LOCK:
        if not path.is_file():
            raise ApiError(404, f"Scenario not found: {slug}")
        path.unlink()
    with _RUN_LOCK:  # wait for an in-flight export of this folder
        # A concurrent create may have re-used the slug; keep its outputs.
        if not path.exists():
            shutil.rmtree(PROJECT_ROOT / "outputs" / slug, ignore_errors=True)
    _evict(slug)
    _SCENARIO_INDEX.clear()
    return {"deleted": slug}


def _nearest(points: list[dict], lon: float, lat: float) -> dict | None:
    best = None
    for point in points:
        try:
            distance = haversine_m(lon, lat, float(point["lon"]), float(point["lat"]))
        except (KeyError, TypeError, ValueError):
            continue
        if best is None or distance < best["distance_m"]:
            best = {**point, "distance_m": round(distance, 1)}
    return best


def _boundary_points(name: str) -> list[dict]:
    key = f"boundary:{name}"
    if key in _SUGGEST_CACHE:
        return _SUGGEST_CACHE[key]
    data = load_dataset(name)
    points = []
    for feature in data.get("features", []):
        centre = _feature_centroid(feature.get("geometry") or {})
        if centre is None:
            continue
        lon, lat = centre
        props = feature.get("properties") or {}
        code = next((str(v) for k, v in props.items() if k.endswith("CD")), "")
        label = next((str(v) for k, v in props.items() if k.endswith("NM")), code)
        points.append({"code": code, "name": label, "lon": lon, "lat": lat})
    _SUGGEST_CACHE[key] = points
    return points


def suggest_location(lon: float | None, lat: float | None, q: str | None = None,
                     scenario_slug: str | None = None) -> dict:
    """Place lookup merged with the nearest cached London boundaries and zone."""
    if scenario_slug:
        _scenario_file(scenario_slug)  # reject path traversal before any lookup
    payload = dict(data_pipeline.suggest_location(lon, lat, q))
    point_lon = payload.get("lon") if payload.get("lon") is not None else lon
    point_lat = payload.get("lat") if payload.get("lat") is not None else lat
    has_point = point_lon is not None and point_lat is not None
    payload["msoa"] = _nearest(_boundary_points("msoa"), point_lon, point_lat) if has_point else None
    payload["lsoa"] = _nearest(_boundary_points("lsoa"), point_lon, point_lat) if has_point else None
    if scenario_slug:
        try:
            zones = load_scenario(scenario_slug)["zones"]
            payload["zone"] = _nearest(zones, point_lon, point_lat) if has_point else None
        except ScenarioError:
            payload["zone"] = None
    return payload


def evaluate(slug: str, overrides: dict | None = None) -> dict:
    _scenario_file(slug)  # reject path separators before touching the filesystem
    overrides = overrides or {}
    cached = _cached(slug, overrides)
    if cached is not None:
        return cached
    with _RUN_LOCK:  # one full run at a time; re-check because another request may have finished
        cached = _cached(slug, overrides)
        if cached is not None:
            return cached
        scenario = apply_overrides(load_scenario(slug), overrides)
        run = run_model(scenario)
        result = assemble_result(run)
        # CIVE70120: expose the Five Cases curriculum mapping alongside the
        # assembled blocks (assemble_result already nests it under each case).
        result.setdefault("five_cases", (run.get("appraisal") or {}).get("five_cases"))
        result["_run"] = run
        _store(slug, overrides, result)
        return result


def public_result(result: dict) -> dict:
    return {k: v for k, v in result.items() if not k.startswith("_")}


RESEARCH_TOOLS = ("sifting", "switching", "abm", "bid-rent", "flyvbjerg")


def _bid_rent_market(scenario: dict) -> dict:
    """Clear the bid-rent land market on the scenario's own zones."""
    zones_raw = scenario["zones"]
    weights = [float(z.get("population", 0)) + float(z.get("employment", 0))
               for z in zones_raw]
    top = max(weights) or 1.0
    zones = [bid_rent.Zone(id=z["id"], accessibility=10.0 * w / top,
                           supply=max(1.0, float(z.get("population", 0)) / 1000.0),
                           cost=0.0, base_rent=0.0)
             for z, w in zip(zones_raw, weights, strict=True)]
    total_supply = sum(z.supply for z in zones)
    bidders = [bid_rent.Bidder("households", wtp_base=12.0, wtp_access=4.0,
                              demand=0.6 * total_supply),
               bid_rent.Bidder("firms", wtp_base=9.0, wtp_access=5.0,
                               demand=0.5 * total_supply)]
    market = bid_rent.clear_market(zones, bidders)
    return {
        "caption": "Endogenous bid-rent land market on the scenario zones",
        "market": market.summary(),
        "zones": [{"id": z.id, "accessibility": round(z.accessibility, 3),
                   "supply": round(z.supply, 3)} for z in zones],
        "bidders": [{"id": b.id, "demand": round(b.demand, 3)} for b in bidders],
        "allocation": market.allocation,
    }


def research_tool(tool: str, slug: str) -> dict:
    """Run a standalone CIVE70120 research module for the Research Lab panel."""
    if tool not in RESEARCH_TOOLS:
        raise ApiError(404, f"Unknown research tool: {tool}")
    _scenario_file(slug)
    scenario = load_scenario(slug)

    if tool == "sifting":
        return sifting.east_sift([scenario])
    if tool == "switching":
        return sifting.compute_switching_values(scenario)
    if tool == "abm":
        legs = [tour_abm.TourLeg("work", 540.0, 1020.0, 8.0),
                tour_abm.TourLeg("shopping", 1040.0, 1060.0, 3.0),
                tour_abm.TourLeg("home", 1080.0, 1110.0, 5.0)]
        tour = tour_abm.compare_tour_vs_trips(legs)
        prisms = [tour_abm.SpaceTimePrism(0.0, 5.0, 0.0, 60.0, 1.0),
                  tour_abm.SpaceTimePrism(0.0, 5.0, 0.0, 60.0, 1.0)]
        coupling = tour_abm.couple_agents(prisms, meeting_x=5.0, min_duration=40.0)
        virtual = tour_abm.substitute_virtual_activity(prisms, meeting_x=5.0,
                                                       duration_min=55.0)
        return {
            "caption": "Tour ABM: capability matrix, tour emissions and VKM accounting",
            "matrix": tour_abm.evaluate_policy(
                {dim: ["*"] for dim in tour_abm.SIX_DIMENSIONS}).summary(),
            "tour": {
                "chained": tour["chained"].summary(),
                "independent": tour["independent"].summary(),
                "saved_g": {k: round(v, 3) for k, v in tour["saved_g"].items()},
                "saved_pct": {k: round(v, 2) for k, v in tour["saved_pct"].items()},
            },
            "coupling": {"feasible": coupling.feasible,
                         "available_min": round(coupling.available_min, 2),
                         "window": coupling.window},
            "virtual_substitution": {
                "physical_feasible": virtual.physical.feasible,
                "virtual_feasible": virtual.virtual_feasible,
                "enabled_by_ict": virtual.enabled_by_ict,
                "extra_available_min": round(virtual.extra_available_min, 2),
            },
            "rideshare": tour_abm.rideshare_tour(10.0, [8.0, 6.0], [0.0, 2.0]).summary(),
            "av_escort": tour_abm.av_escort_tour(0.0, [4.0, 10.0],
                                                return_to_depot=True).summary(),
        }
    if tool == "bid-rent":
        return _bid_rent_market(scenario)
    # flyvbjerg: forecast-inaccuracy profile plus the Five Case governance audit.
    modes = {str(s.get("mode", "")) for s in scenario.get("services", [])}
    mode = "rail" if "rail" in modes else "road"
    available = ["ast", "tee", "pa", "amcb", "ghg", "noise", "aq", "sdi"]
    return {
        "caption": "Flyvbjerg forecast-inaccuracy profile and DfT TBC governance audit",
        "transport_mode": mode,
        "profile": flyvbjerg_audit.profile_forecast(mode).summary(),
        "governance": flyvbjerg_audit.governance_matrix(),
        "available": available,
        "gaps": flyvbjerg_audit.governance_gaps(available),
    }


JUNCTION_EXPORT_FORMATS = frozenset({"sumo", "vissim"})


def junction_export(slug: str, fmt: str) -> dict[str, str]:
    """Named SUMO or VISSIM/Viswalk documents for a scenario's junction block.

    Everything is generated in memory from the scenario's ``junction`` block
    (nothing is written to disk).  Documents are named after ``junction`` so
    the SUMO netconvert/sumo configs and the VISSIM COM template reference the
    files in the same archive.
    """
    fmt = str(fmt or "").strip().lower()
    if fmt not in JUNCTION_EXPORT_FORMATS:
        raise ApiError(400, "Query parameter 'format' must be 'sumo' or 'vissim'")
    _scenario_file(slug)  # reject path separators before touching the filesystem
    scenario = load_scenario(slug)
    block = scenario.get("junction")
    if not isinstance(block, dict) or not block:
        raise ApiError(404, f"Scenario '{slug}' has no junction block to export")
    from .junction import junction_from_dict

    junction = junction_from_dict(block)
    if fmt == "sumo":
        from .junction_sumo import (FILE_SUFFIXES, export_sumo, netconvert_config,
                                    sumo_config)

        docs = {f"junction{FILE_SUFFIXES[key]}": text
                for key, text in export_sumo(junction).items()}
        docs["junction.netccfg"] = netconvert_config("junction")
        docs["junction.sumocfg"] = sumo_config("junction")
    else:
        from .junction_vissim import FILE_SUFFIXES, export_vissim

        docs = {f"junction{FILE_SUFFIXES[key]}": text
                for key, text in export_vissim(junction).items()}
    return docs


def _tile_in_uk(z: int, x: int, y: int) -> bool:
    """True when tile z/x/y overlaps the UK extent (cheap check before any download)."""
    lon0, lat0, lon1, lat1 = data_pipeline.tile_lonlat(z, x, y)
    xmin, ymin, xmax, ymax = data_pipeline.UK_BBOX
    return lon0 <= xmax and lon1 >= xmin and lat0 <= ymax and lat1 >= ymin


class Handler(BaseHTTPRequestHandler):
    server_version = f"ImperialTAG/{__version__}"
    protocol_version = "HTTP/1.1"

    # -- helpers -----------------------------------------------------------
    def _send(self, code: int, body: bytes, content_type: str,
              extra_headers: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store" if content_type.startswith("application/json")
                         else "no-cache")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, code: int, message: str, errors: list[str] | None = None) -> None:
        payload = {"error": message, "status": code}
        if errors:
            payload["errors"] = errors
        self._json(code, payload)

    def log_message(self, fmt: str, *args) -> None:  # quieter default logging
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _cross_origin(self) -> bool:
        """True when a browser request comes from another site (CSRF guard)."""
        origin = self.headers.get("Origin")
        return bool(origin) and origin != f"http://{self.headers.get('Host', '')}"

    def _local_host(self) -> bool:
        """True when the Host header names this machine (blocks DNS rebinding)."""
        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            host = host[1:host.find("]")] if "]" in host else host
        else:
            host = host.rsplit(":", 1)[0] if ":" in host else host
        return not host or host in _LOCAL_HOSTS

    # -- routing -----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = urlparse(self.path).path
        if not self._local_host():
            return self._error(403, "Request Host is not local")
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path in ("/research", "/research/"):
                return self._static("research/index.html")
            if path == "/api/research/meta":
                return self._json(200, research_meta())
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            tile_match = TILE_ROUTE.match(path)
            if tile_match:
                return self._tile(*(int(g) for g in tile_match.groups()))
            if path == "/api/health":
                return self._json(200, {"status": "ok", "version": __version__})
            if path == "/api/scenarios":
                return self._json(200, {"scenarios": list_scenarios()})
            if path == "/api/suggest":
                query = parse_qs(urlparse(self.path).query)
                q = (query.get("q", [""])[0] or "").strip() or None
                try:
                    lon = float(query["lon"][0]) if query.get("lon", [""])[0] else None
                    lat = float(query["lat"][0]) if query.get("lat", [""])[0] else None
                except ValueError:
                    if q is None:
                        return self._error(400, "Query parameters 'lon' and 'lat' must be numeric")
                    lon = lat = None
                if q is None and (lon is None or lat is None):
                    return self._error(400, "Query parameters 'lon' and 'lat' are required")
                return self._json(200, suggest_location(lon, lat, q,
                                                        query.get("scenario", [None])[0]))
            if path.startswith("/api/scenario/"):
                slug = unquote(path[len("/api/scenario/"):])
                result = evaluate(slug, {})
                scenario = load_scenario(slug)
                return self._json(200, {"scenario": {k: v for k, v in scenario.items()
                                                     if not k.startswith("_")},
                                        "result": public_result(result)})
            if path == "/api/derive":
                query = parse_qs(urlparse(self.path).query)
                slug = (query.get("scenario", [""])[0] or "").strip()
                origin = (query.get("origin", [""])[0] or "").strip()
                destination = (query.get("destination", [""])[0] or "").strip()
                purpose = (query.get("purpose", ["commute"])[0] or "commute").strip()
                if not slug or not origin or not destination:
                    return self._error(400, "Query parameters 'scenario', 'origin' and "
                                            "'destination' are required")
                result = evaluate(slug, {})
                try:
                    trace = trace_od(result["_run"], origin, destination, purpose)
                except ValueError as exc:
                    return self._error(400, str(exc))
                return self._json(200, trace)
            if path == "/api/junction/export":
                query = parse_qs(urlparse(self.path).query)
                slug = (query.get("scenario", [""])[0] or "").strip()
                fmt = (query.get("format", ["sumo"])[0] or "sumo").strip().lower()
                if not slug:
                    return self._error(400, "Query parameter 'scenario' is required")
                return self._junction_export(slug, fmt)
            if path == "/api/teaching":
                return self._json(200, teaching.catalogue())
            if path.startswith("/api/teaching/"):
                topic = unquote(path[len("/api/teaching/"):]).strip("/")
                query = parse_qs(urlparse(self.path).query)
                slug = (query.get("scenario", [""])[0] or "").strip()
                if not slug:
                    return self._error(400, "Query parameter 'scenario' is required")
                level = (query.get("level", ["foundation"])[0] or "foundation").strip()
                purpose = (query.get("purpose", ["commute"])[0] or "commute").strip()
                result = evaluate(slug, {})
                pair = ((result.get("advanced") or {}).get("inspector") or {}).get("default_pair") or {}
                origin = (query.get("origin", [pair.get("origin", "")])[0] or "").strip()
                destination = (query.get("destination", [pair.get("destination", "")])[0] or "").strip()
                trace = None
                if origin and destination:
                    try:
                        trace = trace_od(result["_run"], origin, destination, purpose)
                    except ValueError as exc:
                        return self._error(400, str(exc))
                try:
                    lesson = teaching.lesson(topic, level, result=result, trace=trace)
                except ValueError as exc:
                    return self._error(404, str(exc))
                return self._json(200, lesson)
            if path.startswith("/api/research/"):
                tool = path[len("/api/research/"):].strip("/")
                query = parse_qs(urlparse(self.path).query)
                slug = (query.get("scenario", [""])[0] or "").strip()
                if not slug:
                    return self._error(400, "Query parameter 'scenario' is required")
                return self._json(200, research_tool(tool, slug))
            if path.startswith("/api/export/"):
                slug = unquote(path[len("/api/export/"):])
                return self._export(slug)
            return self._error(404, f"Not found: {path}")
        except ApiError as exc:
            return self._error(exc.status, exc.message, exc.errors)
        except ScenarioError as exc:
            return self._error(400, str(exc))
        except FileNotFoundError as exc:
            return self._error(404, str(exc))
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            return self._error(500, f"{type(exc).__name__}: {exc}")

    def _discard_body(self) -> None:
        """Consume a small request body so closing cannot reset the client."""
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            return
        if 0 < length <= 2_000_000:
            self.rfile.read(length)

    def _read_json(self, limit: int = 2_000_000):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            self.close_connection = True
            raise ApiError(400, "Invalid Content-Length") from None
        if length <= 0 or length > limit:
            self.close_connection = True
            raise ApiError(400, "Invalid request body size")
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "Malformed JSON body") from None

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if not self._local_host():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Request Host is not local")
        if self._cross_origin():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Cross-origin request rejected")
        try:
            research_route = {
                "/api/research/abm": api_abm,
                "/api/research/bid-rent": api_bid_rent,
                "/api/research/governance": api_governance,
            }.get(path)
            if research_route is not None:
                payload = self._read_json()
                if not isinstance(payload, dict):
                    return self._error(400, "Request body must be an object")
                try:
                    return self._json(200, research_route(payload))
                except ValueError as exc:
                    return self._error(400, str(exc))
            if path == "/api/evaluate":
                payload = self._read_json()
                if not isinstance(payload, dict):
                    return self._error(400, "Request body must be an object")
                slug = payload.get("scenario")
                if not slug:
                    return self._error(400, "Missing 'scenario'")
                overrides = payload.get("overrides") or {}
                if not isinstance(overrides, dict):
                    return self._error(400, "'overrides' must be an object")
                result = evaluate(str(slug), overrides)
                return self._json(200, {"result": public_result(result)})
            if path == "/api/scenarios":
                return self._json(201, create_scenario(self._read_json()))
            if path.startswith("/api/scenarios/") and path.endswith("/clone"):
                slug = unquote(path[len("/api/scenarios/"):-len("/clone")]).strip("/")
                payload = self._read_json()
                if not isinstance(payload, dict):
                    raise ApiError(422, "Invalid clone", ["payload must be a JSON object"])
                return self._json(201, clone_scenario(slug, payload))
            return self._error(404, f"Not found: {path}")
        except ApiError as exc:
            return self._error(exc.status, exc.message, exc.errors)
        except ScenarioError as exc:
            return self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            return self._error(500, f"{type(exc).__name__}: {exc}")

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if not self._local_host():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Request Host is not local")
        if self._cross_origin():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Cross-origin request rejected")
        try:
            if not path.startswith("/api/scenarios/"):
                return self._error(404, f"Not found: {path}")
            slug = unquote(path[len("/api/scenarios/"):]).strip("/")
            return self._json(200, delete_scenario(slug))
        except ApiError as exc:
            return self._error(exc.status, exc.message, exc.errors)
        except Exception as exc:  # noqa: BLE001
            return self._error(500, f"{type(exc).__name__}: {exc}")

    # -- static and export --------------------------------------------------
    def _junction_export(self, slug: str, fmt: str) -> None:
        """ZIP the in-memory SUMO or VISSIM documents for a junction block."""
        try:
            documents = junction_export(slug, fmt)
        except (KeyError, TypeError, ValueError) as exc:  # malformed junction schema
            return self._error(400, f"Invalid junction block: {exc}")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, text in documents.items():
                zf.writestr(f"{fmt}/{name}", text)
        return self._send(200, buf.getvalue(), "application/zip",
                          {"Content-Disposition":
                           f'attachment; filename="imperialtag-{slug}-junction-{fmt}.zip"'})

    def _static(self, rel: str) -> None:
        rel = unquote(rel).replace("\\", "/")
        target = (STATIC_DIR / rel).resolve()
        if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
            return self._error(404, f"Static file not found: {rel}")
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix == ".woff2":
            ctype = "font/woff2"
        return self._send(200, target.read_bytes(), ctype)

    def _tile(self, z: int, x: int, y: int) -> None:
        if z > 19 or x >= 2 ** z or y >= 2 ** z:
            return self._error(404, f"Invalid tile coordinates: {z}/{x}/{y}")
        path = tile_path(z, x, y)
        if path.exists():
            return self._send(200, path.read_bytes(), "image/png")
        # Proxy-fetch only UK tiles (8s timeout inside), then serve; anything
        # else or any failure falls back to the drawn UK/LAD tile in memory.
        if _tile_in_uk(z, x, y):
            try:
                data_pipeline._download_tile(z, x, y)  # noqa: SLF001 - shared tile cache
                if path.exists():
                    return self._send(200, path.read_bytes(), "image/png")
            except Exception:  # noqa: BLE001 - every download failure is a fallback
                pass
        return self._send(200, fallback_tile_png(z, x, y), "image/png")

    def _export(self, slug: str) -> None:
        with _RUN_LOCK:
            result = evaluate(slug, {})
            run = result["_run"]
            out_dir = PROJECT_ROOT / "outputs" / slug
            manifest = write_outputs(run, public_result(result), out_dir)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for name in manifest["files"]:
                    path = out_dir / name
                    if path.is_file():
                        zf.write(path, arcname=f"{slug}/{name}")
            body = buf.getvalue()
        return self._send(200, body, "application/zip",
                          {"Content-Disposition": f'attachment; filename="imperialtag-{slug}.zip"'})


def serve(host: str = "127.0.0.1", port: int = 8600, open_browser: bool = False,
          verbose: bool = False) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    server.verbose = verbose  # type: ignore[attr-defined]
    if host not in _LOCAL_HOSTS:
        print(f"warning: this API has no login; binding {host} exposes it beyond this machine.")
    url = f"http://{host}:{port}/"
    print(f"ImperialTAG web app running at {url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        import webbrowser

        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping ImperialTAG server.")
    finally:
        server.server_close()
