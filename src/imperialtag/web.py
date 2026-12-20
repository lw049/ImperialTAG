"""Local web application: static frontend + JSON appraisal API.

Zero external services: the stdlib HTTP server serves the Imperial-branded SPA
and the same Python appraisal engine used by the CLI.  The frontend recalculates
live on slider changes through ``POST /api/evaluate``.
"""

from __future__ import annotations

import copy
import io
import json
import math
import mimetypes
import re
import shutil
import threading
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from uuid import uuid4

from . import __version__
from . import bid_rent, data_pipeline, flyvbjerg_audit, sifting, teaching, tour_abm
from .config import (PROJECT_ROOT, SLUG_RE, ScenarioError, apply_overrides, load_scenario,
                     normalise_scenario, outputs_dir, save_scenario, scenario_junctions,
                     scenarios_dir, validate_scenario)
from .data_pipeline import _feature_centroid, fallback_tile_png, load_dataset, tile_path
from .http_common import (LOOPBACK_HOSTS, JsonHandlerMixin, api_version_path,
                          discard_body, is_local_host, writes_allowed)
from .model import run_model
from .inspector import trace_od
from .openapi import spec as openapi_spec
from .reporting import assemble_result, write_outputs
from .research_web import (api_abm, api_bid_rent, api_governance,
                           meta as research_meta)
from .spatial import haversine_m

STATIC_DIR = Path(__file__).resolve().parent / "static"
TILE_ROUTE = re.compile(r"^/tiles/(\d{1,2})/(\d+)/(\d+)\.png$")
_CACHE: dict[str, tuple[dict, int]] = {}
_CACHE_LOCK = threading.Lock()
# Bound by bytes as well as entries: a run is ~1 MB at 21 zones but ~24 MB at
# 105 zones, so an entry cap alone does not cap memory.
_CACHE_MAX_BYTES = 64 * 1024 * 1024
_CACHE_MAX_ENTRIES = 16
_STUDIO_LOCK = threading.Lock()
_RUN_LOCK = threading.RLock()
# slug -> scenario file, rebuilt only when the scenario directory changes.
_SCENARIO_INDEX: dict = {}
_SUMMARY_CACHE: dict[str, dict] = {}
_SUGGEST_CACHE: dict[str, list] = {}
# Background appraisal jobs: each finished entry holds a full result, so only
# the newest few stay; running jobs are never pruned.
_JOBS: dict[str, dict] = {}
_JOBS_LOCK = threading.Lock()
_JOBS_KEEP_DONE = 4
BENCHMARK_SLUGS = frozenset({"wlo", "sl11"})
_SLUG_RE = SLUG_RE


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


def _result_bytes(result: dict) -> int:
    """Approximate memory held by one cached run (pickle length, fixed fallback)."""
    try:
        import pickle

        return len(pickle.dumps(result, protocol=4))
    except Exception:  # noqa: BLE001 - the size is only a budget hint
        return 1_000_000


def _is_base_key(key: str) -> bool:
    """True for a run with no overrides (the scenario's own result)."""
    return key.endswith(":{}")


def _cached(slug: str, overrides: dict, key: str | None = None) -> dict | None:
    key = key or _cache_key(slug, overrides)
    with _CACHE_LOCK:
        item = _CACHE.pop(key, None)
        if item is not None:
            _CACHE[key] = item  # most recently used goes last
        return item[0] if item is not None else None


def _store(slug: str, overrides: dict, result: dict, key: str | None = None) -> None:
    key = key or _cache_key(slug, overrides)
    size = _result_bytes(result)
    with _CACHE_LOCK:
        _CACHE.pop(key, None)
        _CACHE[key] = (result, size)
        while (len(_CACHE) > _CACHE_MAX_ENTRIES
               or sum(entry[1] for entry in _CACHE.values()) > _CACHE_MAX_BYTES):
            # Keep the base run: reverting to the scenario default should hit.
            victim = next((k for k in _CACHE if not _is_base_key(k)), None)
            if victim is None or len(_CACHE) == 1:
                break
            _CACHE.pop(victim)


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
    if slug in _SUMMARY_CACHE:
        return _SUMMARY_CACHE[slug]
    path = outputs_dir() / slug / "result.json"
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            summary = _summary_from_result(json.load(fh))
    except Exception:
        return None
    _SUMMARY_CACHE[slug] = summary
    return summary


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
        if slug in BENCHMARK_SLUGS:  # protected even when the file is absent here
            raise ApiError(403, f"Benchmark scenario '{slug}' is protected")
        if path.exists() and not overwrite:
            raise ApiError(409, f"Scenario already exists: {slug}")
        save_scenario(scenario, path)
        _evict(slug)
        _SUMMARY_CACHE.pop(slug, None)
        _SCENARIO_INDEX.clear()
    with _RUN_LOCK:
        result = evaluate(slug, {})
        out_dir = outputs_dir() / slug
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
    _SUMMARY_CACHE.pop(new_slug, None)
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
                shutil.rmtree(outputs_dir() / slug, ignore_errors=True)
    _evict(slug)
    _SUMMARY_CACHE.pop(slug, None)
    _SCENARIO_INDEX.clear()
    return {"deleted": slug}


RUN_ID_RE = re.compile(r"^[0-9a-f]{12}$")  # uuid4().hex[:12]


def _runs_dir(slug: str) -> Path:
    _scenario_file(slug)  # reject path separators before touching the filesystem
    return outputs_dir() / slug / "runs"


def _run_file(slug: str, run_id: str) -> Path:
    directory = _runs_dir(slug)
    if not RUN_ID_RE.match(str(run_id)):
        raise ApiError(400, f"Invalid run id: {run_id}")
    return directory / f"{run_id}.json"


def save_run(slug: str, overrides: dict | None = None, name: str | None = None) -> dict:
    """Evaluate a scenario with overrides and persist the result as a named run."""
    result = evaluate(slug, overrides or {})
    run_id = uuid4().hex[:12]
    meta = {"id": run_id, "name": str(name or "").strip() or f"Run {run_id[:4]}",
            "scenario": slug, "overrides": dict(overrides or {}),
            "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "kpis": result.get("kpis")}
    path = _run_file(slug, run_id)
    with _STUDIO_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({**meta, "result": public_result(result)}, fh, ensure_ascii=False)
        # The small sidecar keeps listing cheap: the full file can be tens of MB.
        with open(path.with_name(f"{run_id}.meta.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False)
    return meta


def _run_meta(raw: dict) -> dict:
    return {key: raw.get(key) for key in
            ("id", "name", "scenario", "overrides", "saved_at", "kpis")}


def list_runs(slug: str | None = None) -> list[dict]:
    """Saved run records, newest first; every scenario unless one is named."""
    directories = ([_runs_dir(slug)] if slug
                   else sorted(p for p in outputs_dir().glob("*/runs") if p.is_dir()))
    out = []
    for directory in directories:
        for path in directory.glob("*.json"):
            if path.name.endswith(".meta.json"):
                continue
            # Prefer the metadata sidecar; older runs without one are read whole.
            meta_path = path.with_name(f"{path.stem}.meta.json")
            try:
                with open(meta_path if meta_path.exists() else path,
                          "r", encoding="utf-8") as fh:
                    raw = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(raw, dict):
                out.append(_run_meta(raw))
    return sorted(out, key=lambda item: (str(item.get("saved_at") or ""),
                                         str(item.get("id") or "")), reverse=True)


def load_run(slug: str, run_id: str) -> dict:
    path = _run_file(slug, run_id)
    if not path.is_file():
        raise ApiError(404, f"Run not found: {run_id}")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def delete_run(slug: str, run_id: str) -> dict:
    path = _run_file(slug, run_id)
    with _STUDIO_LOCK:
        if not path.is_file():
            raise ApiError(404, f"Run not found: {run_id}")
        path.unlink()
        path.with_name(f"{path.stem}.meta.json").unlink(missing_ok=True)
    return {"deleted": run_id}


def portfolio_compare(slugs: list[str], budget_m: float | None = None) -> dict:
    """Compare scenarios as options: MCDA ranking, totals and staged decision."""
    from .portfolio import (compare_options, option_record, portfolio_summary,
                            staged_decision)

    slugs = [str(s).strip() for s in slugs if str(s).strip()][:8]
    if not slugs:
        raise ApiError(400, "Query parameter 'scenarios' is required")
    options = [option_record(evaluate(slug, {}), name=slug) for slug in slugs]
    return {"options": options, "comparison": compare_options(options),
            "summary": portfolio_summary(options, budget_m=budget_m),
            "staged": staged_decision(options)}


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
    # One key for the whole call: the scenario file may be saved mid-run, and
    # storing under the new stamp would serve a result built from the old file.
    key = _cache_key(slug, overrides)
    cached = _cached(slug, overrides, key)
    if cached is not None:
        return cached
    with _RUN_LOCK:  # one full run at a time; re-check because another request may have finished
        cached = _cached(slug, overrides, key)
        if cached is not None:
            return cached
        scenario = apply_overrides(load_scenario(slug), overrides)
        run = run_model(scenario)
        result = assemble_result(run)
        # CIVE70120: expose the Five Cases curriculum mapping alongside the
        # assembled blocks (assemble_result already nests it under each case).
        result.setdefault("five_cases", (run.get("appraisal") or {}).get("five_cases"))
        result["_run"] = run
        _store(slug, overrides, result, key)
        return result


def public_result(result: dict) -> dict:
    return {k: v for k, v in result.items() if not k.startswith("_")}


def _prune_jobs() -> None:
    """Drop the oldest finished job records; the caller holds _JOBS_LOCK."""
    finished = [key for key, entry in _JOBS.items() if entry["status"] != "running"]
    for key in finished[:max(0, len(finished) - _JOBS_KEEP_DONE)]:
        del _JOBS[key]


def _job_public(job: dict) -> dict:
    """A job record; the heavy result is only included once the job is done."""
    view = {key: job[key] for key in ("id", "status", "scenario")}
    if job.get("error"):
        view["error"] = job["error"]
    if job["status"] == "done":
        view["result"] = job["result"]
    return view


def _job_work(job_id: str, slug: str, overrides: dict) -> None:
    try:
        update = {"status": "done", "result": public_result(evaluate(slug, overrides))}
    except Exception as exc:  # noqa: BLE001 - the job record carries its own failure
        update = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    with _JOBS_LOCK:
        _JOBS[job_id].update(update)


def start_evaluate_job(slug: str, overrides: dict | None = None) -> dict:
    """Queue an appraisal on a worker thread and return its job record.

    The client polls ``GET /api/jobs/<id>`` until ``status`` is ``done`` (the
    result is included) or ``error``. Runs still serialise on the run lock, so
    a job is progress for the client, not parallel appraisal.
    """
    _scenario_file(slug)  # reject path separators before the thread starts
    job_id = uuid4().hex[:12]
    job = {"id": job_id, "status": "running", "scenario": slug,
           "overrides": dict(overrides or {})}
    with _JOBS_LOCK:
        _JOBS[job_id] = job
        _prune_jobs()
    threading.Thread(target=_job_work, args=(job_id, slug, job["overrides"]),
                     daemon=True, name=f"imperialtag-{job_id}").start()
    return _job_public(job)


def job_status(job_id: str) -> dict:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            raise ApiError(404, f"Unknown job: {job_id}")
        return _job_public(job)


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
    variants = scenario_junctions(scenario)
    # Export the do-something junction; a base-only scenario exports its first.
    block = next((v for v in variants if v.get("in_scheme")), variants[0] if variants else None)
    if not block:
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


class Handler(JsonHandlerMixin, BaseHTTPRequestHandler):
    server_version = f"ImperialTAG/{__version__}"
    protocol_version = "HTTP/1.1"

    # -- helpers -----------------------------------------------------------
    def _error(self, code: int, message: str, errors: list[str] | None = None) -> None:
        payload = {"error": message, "status": code}
        if errors:
            payload["errors"] = errors
        self._json(code, payload)

    def _cross_origin(self) -> bool:
        """True when a browser request comes from another site (CSRF guard)."""
        origin = self.headers.get("Origin")
        return bool(origin) and origin != f"http://{self.headers.get('Host', '')}"

    def _cross_site(self) -> bool:
        """True when the browser marks the request as coming from another site.

        GET has no Origin header, so the side-effect GET routes (export, tiles)
        use Sec-Fetch-Site instead.  Non-browser clients send no header and pass.
        """
        return (self.headers.get("Sec-Fetch-Site") or "").strip().lower() == "cross-site"

    def _local_host(self) -> bool:
        """True when the Host header is a loopback name or an IP literal (blocks DNS rebinding)."""
        return is_local_host(self.headers.get("Host"))

    # -- routing -----------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = api_version_path(urlparse(self.path).path)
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
                if self._cross_site():
                    return self._error(403, "Cross-site tile request rejected")
                return self._tile(*(int(g) for g in tile_match.groups()))
            if path == "/api/health":
                return self._json(200, {"status": "ok", "version": __version__})
            if path == "/api/openapi.json":
                return self._json(200, openapi_spec())
            if path == "/api/data":
                manifest = data_pipeline.load_manifest()
                return self._json(200, {"generated": manifest.get("generated"),
                                        "datasets": manifest.get("datasets", {})})
            if path == "/api/scenarios":
                return self._json(200, {"scenarios": list_scenarios()})
            if path == "/api/portfolio":
                query = parse_qs(urlparse(self.path).query)
                slugs = ",".join(query.get("scenarios", [])).split(",")
                budget = (query.get("budget", [""])[0] or "").strip()
                try:
                    budget_m = float(budget) if budget else None
                except ValueError:
                    return self._error(400, "Query parameter 'budget' must be numeric")
                return self._json(200, portfolio_compare(slugs, budget_m))
            if path == "/api/runs":
                query = parse_qs(urlparse(self.path).query)
                return self._json(200, {"runs": list_runs(
                    (query.get("scenario", [""])[0] or "").strip() or None)})
            if path.startswith("/api/runs/"):
                parts = path[len("/api/runs/"):].strip("/").split("/")
                if len(parts) != 2:
                    return self._error(404, f"Not found: {path}")
                return self._json(200, load_run(unquote(parts[0]), unquote(parts[1])))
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
                if ((lon is not None and not math.isfinite(lon))
                        or (lat is not None and not math.isfinite(lat))):
                    return self._error(400, "Query parameters 'lon' and 'lat' must be finite")
                if q is None and (lon is None or lat is None):
                    return self._error(400, "Query parameters 'lon' and 'lat' are required")
                return self._json(200, suggest_location(lon, lat, q,
                                                        query.get("scenario", [None])[0]))
            if path.startswith("/api/jobs/"):
                return self._json(200, job_status(
                    unquote(path[len("/api/jobs/"):]).strip("/")))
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
                if self._cross_site():
                    return self._error(403, "Cross-site export request rejected")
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
        path = api_version_path(urlparse(self.path).path)
        if not self._local_host():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Request Host is not local")
        if self._cross_origin():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Cross-origin request rejected")
        if not writes_allowed(self.client_address[0],
                              getattr(self.server, "allow_remote_writes", False)):
            discard_body(self)
            return self._error(403, "Remote writes are disabled")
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
                if payload.get("async"):
                    return self._json(202, {"job": start_evaluate_job(str(slug), overrides)})
                result = evaluate(str(slug), overrides)
                return self._json(200, {"result": public_result(result)})
            if path == "/api/runs":
                payload = self._read_json()
                if not isinstance(payload, dict):
                    return self._error(400, "Request body must be an object")
                slug = payload.get("scenario")
                if not slug:
                    return self._error(400, "Missing 'scenario'")
                overrides = payload.get("overrides") or {}
                if not isinstance(overrides, dict):
                    return self._error(400, "'overrides' must be an object")
                return self._json(201, save_run(str(slug), overrides, payload.get("name")))
            if path == "/api/scenarios":
                return self._json(201, create_scenario(self._read_json()))
            if path.startswith("/api/scenarios/") and path.endswith("/clone"):
                slug = unquote(path[len("/api/scenarios/"):-len("/clone")]).strip("/")
                payload = self._read_json()
                if not isinstance(payload, dict):
                    raise ApiError(422, "Invalid clone", ["payload must be a JSON object"])
                return self._json(201, clone_scenario(slug, payload))
            discard_body(self)  # nothing below reads it, and keep-alive would misparse it
            return self._error(404, f"Not found: {path}")
        except ApiError as exc:
            return self._error(exc.status, exc.message, exc.errors)
        except ScenarioError as exc:
            return self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            return self._error(500, f"{type(exc).__name__}: {exc}")

    def do_DELETE(self) -> None:  # noqa: N802
        path = api_version_path(urlparse(self.path).path)
        if not self._local_host():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Request Host is not local")
        if self._cross_origin():
            self._discard_body()
            self.close_connection = True
            return self._error(403, "Cross-origin request rejected")
        if not writes_allowed(self.client_address[0],
                              getattr(self.server, "allow_remote_writes", False)):
            return self._error(403, "Remote writes are disabled")
        try:
            if path.startswith("/api/runs/"):
                parts = path[len("/api/runs/"):].strip("/").split("/")
                if len(parts) != 2:
                    return self._error(404, f"Not found: {path}")
                return self._json(200, delete_run(unquote(parts[0]), unquote(parts[1])))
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
            out_dir = outputs_dir() / slug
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
          verbose: bool = False, allow_remote_writes: bool = False) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    server.verbose = verbose  # type: ignore[attr-defined]
    server.allow_remote_writes = allow_remote_writes  # type: ignore[attr-defined]
    if host not in LOOPBACK_HOSTS:
        print(f"warning: this API has no login; binding {host} exposes it beyond this machine.")
        if not allow_remote_writes:
            print("Mutating requests (POST/DELETE) stay loopback-only; pass "
                  "--allow-remote-writes to permit them from the network.")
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
