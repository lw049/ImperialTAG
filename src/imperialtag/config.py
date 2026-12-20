"""Scenario configuration: schema, defaults, validation and overrides.

A scenario is a single JSON document.  It is deliberately data-only so that a new
scheme can be scaffolded with ``python -m imperialtag init --name my-scheme`` and
edited without touching Python.
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from .params import DISCOUNT_VINTAGES, get as parameter, tree as parameter_tree

SCHEMA = "imperialtag.scenario/1"
# The one slug format: it is used as a directory name by the CLI and the web API.
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_ZONES = 500
MAX_POINTS = 2000

# Repository / package locations -------------------------------------------------
PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_DIR.parents[1]

DEFAULT_ASSUMPTIONS: dict[str, Any] = {
    # HM Treasury discounting from 28 October 2026 unless a scenario supplies
    # legacy rate_1/rate_2/switch_year or an explicit schedule.
    "discount": {"vintage": "2026",
                 "horizon_years": int(parameter("discount.horizon_years"))},
    "days_per_year": int(parameter("appraisal.defaults.days_per_year")),
    # Every value below is registered in params.py with its source, version and
    # effective date (tree() rebuilds the block from that registry).
    "values": {**parameter_tree("values.defaults"),
               # Stochastic-assignment and fare-cap levers from the main line.
               "dial_theta": 1.0, "probit_sigma": 0.15, "probit_draws": 8,
               "probit_seed": 2026, "probit_method": "monte_carlo",
               "max_fare_cap": 8.0},
    # CIVE70120 curriculum levers.  Every module reads these with .get(...)
    # defaults, so old scenario documents keep their original behaviour.
    "curriculum": {
        "category_analysis": False,
        "telework_share": 0.0,
        "deterrence": "exponential",       # exponential | power | tanner
        "mode_choice": "mnl",             # mnl | nested (adds walk + active nest)
        "assignment": "both",             # ue | so | both | off
        "column_generation": False,       # expand the path set at equilibrium
        "multi_class": False,             # multi-class MSA assignment
        "accessibility": "log_sum",       # log_sum | cumulative | hansen
        "access_threshold_min": 30.0,
        "lutm_enabled": False,
        "lutm_years": 5,
        "lutm_pop_elasticity": 0.15,
        "lutm_emp_elasticity": 0.10,
        "income_effect": 0.0,
        "declining_elasticity": False,
        "walking_appraisal": False,       # A5.1 walking health/safety from access legs
        "abm_demand": False,              # synthesise agents and validate against gravity
        "mcda_mode": "basic",             # basic | expert
        "future_mobility": "hybrid_work",
        "stakeholder_perspective": "predict_provide",
    },
    "appraisal": parameter_tree("appraisal.defaults"),
}


class ScenarioError(ValueError):
    """Raised when a scenario document is malformed."""


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def scenarios_dir(root: Path | None = None) -> Path:
    """Scenario directory path.  Write paths create it, read paths do not."""
    env = os.environ.get("IMPERIALTAG_SCENARIOS")
    if env:
        d = Path(env)
    else:
        root = root or PROJECT_ROOT
        d = root / "scenarios"
        if root == PROJECT_ROOT and not d.is_dir():
            # A wheel install has no scenarios beside the package: use the cwd.
            d = Path.cwd() / "scenarios"
    return d


def outputs_dir() -> Path:
    """Default output root: the checkout's outputs/, or ./outputs for a wheel install."""
    root = PROJECT_ROOT if (PROJECT_ROOT / "scenarios").is_dir() else Path.cwd()
    d = root / "outputs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def resolve_scenario_path(path: str | Path, root: Path | None = None) -> Path:
    p = Path(path)
    if p.is_file():
        return p
    directory = scenarios_dir(root)
    candidate = directory / (p.name if p.suffix else f"{p.name}.json")
    if candidate.exists():
        return candidate
    if not p.suffix:
        # Prefer the underscored file name before matching the slug field, so an
        # extra copy carrying the same slug cannot take over slug resolution.
        underscored = directory / f"{p.name.replace('-', '_')}.json"
        if underscored.exists():
            return underscored
    # A scenario file need not be named after its slug (e.g. monument_junction.json
    # holds slug "monument-junction"), so fall back to matching the slug field.
    # Packs live in subdirectories (scenarios/uk_packs/), searched after the top
    # level so a top-level scenario keeps precedence.
    if not p.suffix:
        candidates = sorted(directory.glob("*.json"))
        candidates += sorted(path for path in directory.glob("**/*.json")
                             if path.parent != directory)
        for other in candidates:
            try:
                raw = json.loads(other.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(raw, dict) and raw.get("slug") == p.name:
                return other
    raise ScenarioError(f"Scenario not found: {path}")


def load_scenario(path: str | Path, root: Path | None = None) -> dict:
    p = resolve_scenario_path(path, root)
    try:
        with open(p, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ScenarioError(f"Invalid scenario file {p.name}: {exc}") from exc
    scenario = normalise_scenario(raw)
    scenario["_path"] = str(p)
    return scenario


def normalise_scenario(raw: dict) -> dict:
    """Apply schema defaults and validate a raw scenario document.

    The schema string is always set to the current ImperialTAG schema, so a
    document written under an older name still loads and is canonicalised.
    """
    if not isinstance(raw, dict):
        raise ScenarioError("scenario must be a JSON object")
    scenario = _deep_merge({"schema": SCHEMA, "assumptions": DEFAULT_ASSUMPTIONS}, raw)
    scenario["schema"] = SCHEMA
    errors = validate_scenario(scenario)
    if errors:
        raise ScenarioError("Invalid scenario:\n  - " + "\n  - ".join(errors))
    return scenario


def save_scenario(scenario: dict, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    clean = {k: v for k, v in scenario.items() if not k.startswith("_")}
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=p.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(clean, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return p


# scenario["observed"] keys: the three observed datasets plus an optional
# exposure override for the STATS19 casualty-risk rates.
OBSERVED_SCENARIO_KEYS = ("traffic_counts", "bus_delays", "stats19", "exposure_by_group")


def _validate_observed(block) -> list[str]:
    """Schema errors for the optional scenario['observed'] block."""
    if not isinstance(block, dict):
        return ["'observed' must be an object"]
    errors: list[str] = []
    for key, value in block.items():
        if str(key).startswith("_"):
            continue
        if key not in OBSERVED_SCENARIO_KEYS:
            errors.append(f"'observed.{key}' is not a recognised observed-data key "
                          f"(expected one of {', '.join(OBSERVED_SCENARIO_KEYS)})")
            continue
        if key == "exposure_by_group":
            if not isinstance(value, dict):
                errors.append("'observed.exposure_by_group' must be an object of "
                              "group -> exposure")
                continue
            for group, raw in value.items():
                try:
                    number = float(raw)
                except (TypeError, ValueError):
                    errors.append(f"'observed.exposure_by_group.{group}' must be numeric")
                    continue
                if number < 0:
                    errors.append(f"'observed.exposure_by_group.{group}' must be >= 0")
            continue
        if isinstance(value, list):
            records = value
        elif isinstance(value, dict):
            if "records" in value and "path" in value:
                errors.append(f"'observed.{key}' must use 'records' or 'path', not both")
                continue
            if "records" in value:
                records = value["records"]
            elif "path" in value:
                if not isinstance(value["path"], str) or not value["path"].strip():
                    errors.append(f"'observed.{key}.path' must be a non-empty string")
                continue
            else:
                errors.append(f"'observed.{key}' needs 'records' or 'path'")
                continue
        else:
            errors.append(f"'observed.{key}' must be a list of records or an object")
            continue
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            errors.append(f"'observed.{key}.records' must be a list of objects")
    return errors


def validate_scenario(sc: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(sc, dict):
        return ["scenario must be a JSON object"]
    for key in ("name", "slug", "zones", "stations", "services"):
        if key not in sc or sc[key] in (None, "", []):
            errors.append(f"missing required field '{key}'")
    if errors:
        return errors
    for key in ("zones", "stations", "services"):
        if not isinstance(sc[key], list):
            errors.append(f"'{key}' must be a list")
        elif not all(isinstance(item, dict) for item in sc[key]):
            errors.append(f"every entry in '{key}' must be an object")
    for key, limit in (("zones", MAX_ZONES), ("stations", MAX_POINTS), ("services", MAX_POINTS)):
        if isinstance(sc.get(key), list) and len(sc[key]) > limit:
            errors.append(f"'{key}' must have at most {limit} entries")
    if "cases" in sc and not isinstance(sc["cases"], dict):
        errors.append("'cases' must be an object")
    if errors:
        return errors
    for key in ("name", "slug"):
        if not isinstance(sc[key], str) or not sc[key].strip():
            errors.append(f"'{key}' must be a non-empty string")
    if isinstance(sc.get("slug"), str) and sc["slug"].strip() \
            and not SLUG_RE.match(sc["slug"]):
        errors.append("'slug' must be lowercase letters, digits and hyphens (max 64)")
    for key in ("zones", "stations", "services"):
        for item in sc[key]:
            if not isinstance(item.get("id"), str) or not item["id"]:
                errors.append(f"every entry in '{key}' needs a non-empty string 'id'")
    for sv in sc["services"]:
        stops = sv.get("stops")
        if isinstance(stops, list) and not all(isinstance(stop, str) for stop in stops):
            errors.append(f"service {sv.get('id')}: every stop must be a string id")
    if errors:
        return errors

    zone_ids = [z.get("id") for z in sc["zones"]]
    if len(zone_ids) < 2:
        errors.append("at least two zones are required")
    if len(zone_ids) != len(set(zone_ids)):
        errors.append("zone ids must be unique")
    station_ids = [s.get("id") for s in sc["stations"]]
    if len(station_ids) != len(set(station_ids)):
        errors.append("station ids must be unique")
    service_ids = [s.get("id") for s in sc["services"]]
    if len(service_ids) != len(set(service_ids)):
        errors.append("service ids must be unique")

    zset, sset = set(zone_ids), set(station_ids)
    assumptions = sc.get("assumptions")
    if "assumptions" in sc and not isinstance(assumptions, dict):
        errors.append("'assumptions' must be an object")
    elif isinstance(assumptions, dict):
        for key in ("values", "appraisal", "discount"):
            if key in assumptions and not isinstance(assumptions[key], dict):
                errors.append(f"'assumptions.{key}' must be an object")
        appraisal = assumptions.get("appraisal")
        if isinstance(appraisal, dict):
            for field, minimum in (("capex_m", 0.0), ("opex_m_per_year", 0.0),
                                   ("optimism_bias_pct", 0.0), ("construction_years", 1.0)):
                if field not in appraisal:
                    continue
                try:
                    value = float(appraisal[field])
                except (TypeError, ValueError):
                    errors.append(f"'assumptions.appraisal.{field}' must be numeric")
                    continue
                if value < minimum:
                    errors.append(f"'assumptions.appraisal.{field}' must be >= {minimum}")
            register = appraisal.get("risk_register")
            if register is not None and not isinstance(register, list):
                errors.append("'assumptions.appraisal.risk_register' must be a list")
            elif isinstance(register, list):
                for i, entry in enumerate(register):
                    if not isinstance(entry, dict):
                        errors.append(f"'assumptions.appraisal.risk_register[{i}]' "
                                      "must be an object")
                        continue
                    try:
                        probability = float(entry.get("probability", 0.0))
                    except (TypeError, ValueError):
                        errors.append(f"'assumptions.appraisal.risk_register[{i}]"
                                      ".probability' must be numeric")
                    else:
                        if not 0.0 <= probability <= 1.0:
                            errors.append(f"'assumptions.appraisal.risk_register[{i}]"
                                          ".probability' must be within [0, 1]")
                    try:
                        impact = float(entry.get("impact_m", 0.0))
                    except (TypeError, ValueError):
                        errors.append(f"'assumptions.appraisal.risk_register[{i}]"
                                      ".impact_m' must be numeric")
                    else:
                        if not math.isfinite(impact):
                            errors.append(f"'assumptions.appraisal.risk_register[{i}]"
                                          ".impact_m' must be finite")
        discount = assumptions.get("discount")
        if isinstance(discount, dict):
            vintage = discount.get("vintage")
            if vintage is not None and vintage not in DISCOUNT_VINTAGES:
                errors.append("'assumptions.discount.vintage' must be one of "
                              + ", ".join(sorted(DISCOUNT_VINTAGES)))
            if "schedule" in discount:
                schedule = discount["schedule"]
                if not isinstance(schedule, list) or not schedule:
                    errors.append("'assumptions.discount.schedule' must be a non-empty "
                                  "list of [until_year, rate] pairs")
                else:
                    previous = 0.0
                    for i, row in enumerate(schedule):
                        try:
                            until, rate = float(row[0]), float(row[1])
                        except (TypeError, ValueError, IndexError, KeyError):
                            errors.append(f"'assumptions.discount.schedule[{i}]' must be "
                                          "an [until_year, rate] pair")
                            continue
                        if not math.isfinite(until) or until <= previous:
                            errors.append(f"'assumptions.discount.schedule[{i}]' until_year "
                                          "must be finite and increasing")
                        if not math.isfinite(rate) or rate <= -1.0:
                            errors.append(f"'assumptions.discount.schedule[{i}]' rate must "
                                          "be finite and > -1")
                        previous = until
            for field in ("rate_1", "rate_2"):
                if field not in discount:
                    continue
                try:
                    rate = float(discount[field])
                except (TypeError, ValueError):
                    errors.append(f"'assumptions.discount.{field}' must be numeric")
                    continue
                if not math.isfinite(rate):
                    errors.append(f"'assumptions.discount.{field}' must be finite")
                elif rate <= -1.0:
                    errors.append(f"'assumptions.discount.{field}' must be > -1")
            if "switch_year" in discount:
                try:
                    switch = float(discount["switch_year"])
                except (TypeError, ValueError):
                    errors.append("'assumptions.discount.switch_year' must be numeric")
                else:
                    if not math.isfinite(switch):
                        errors.append("'assumptions.discount.switch_year' must be finite")
                    elif switch < 0:
                        errors.append("'assumptions.discount.switch_year' must be >= 0")
            if "horizon_years" in discount:
                try:
                    horizon = int(discount["horizon_years"])
                except (TypeError, ValueError):
                    errors.append("'assumptions.discount.horizon_years' must be an integer")
                else:
                    if horizon < 1:
                        errors.append("'assumptions.discount.horizon_years' must be >= 1")
                    elif horizon > 200:
                        errors.append("'assumptions.discount.horizon_years' must be <= 200")
        values = assumptions.get("values")
        if isinstance(values, dict):
            for field, minimum, strict in (
                    ("walk_speed_kmh", 0.0, True), ("car_speed_kmh", 0.0, True),
                    ("cycle_speed_kmh", 0.0, True),
                    ("cycle_ivt_weight", 0.0, True),
                    ("cycle_ivt_weight_segregated", 0.0, True),
                    ("logit_lambda", 0.0, True), ("gravity_lambda", 0.0, True),
                    ("logsum_beta", 0.0, True), ("hansen_beta", 0.0, True),
                    ("trips_per_person_day", 0.0, True),
                    ("cycle_cost_per_km", 0.0, False), ("cycle_fixed_cost", 0.0, False),
                    ("cycle_junction_penalty_min", 0.0, False),
                    ("dial_theta", 0.0, False), ("probit_sigma", 0.0, False),
                    ("health_gbp_per_cycle_km", 0.0, False),
                    ("cycle_casualty_gbp_per_km", 0.0, False),
                    ("walk_weight", 0.0, False), ("wait_weight", 0.0, False),
                    ("interchange_penalty_min", 0.0, False),
                    ("crowding_alpha", 0.0, False),
                    ("crowding_peak_factor", 0.0, True),
                    ("service_hours_per_day", 0.0, True),
                    ("crowding_iterations", 0.0, False),
                    ("crowding_tolerance", 0.0, False),
                    ("vot_business_hr", 0.0, False), ("vot_commute_hr", 0.0, False),
                    ("vot_leisure_hr", 0.0, False), ("car_occupancy", 0.0, True)):
                if field not in values:
                    continue
                try:
                    number = float(values[field])
                except (TypeError, ValueError):
                    errors.append(f"'assumptions.values.{field}' must be numeric")
                    continue
                if not math.isfinite(number):
                    errors.append(f"'assumptions.values.{field}' must be finite")
                    continue
                if number < minimum or (strict and number == minimum):
                    bound = ">" if strict else ">="
                    errors.append(f"'assumptions.values.{field}' must be {bound} {minimum:g}")
            if "nest_mu" in values:
                try:
                    mu = float(values["nest_mu"])
                except (TypeError, ValueError):
                    errors.append("'assumptions.values.nest_mu' must be numeric")
                else:
                    if not 0.0 < mu <= 1.0:
                        errors.append("'assumptions.values.nest_mu' must lie in (0, 1]")
            if "nests" in values:
                from .nested_logit import resolve_nests

                try:
                    resolve_nests(values)
                except ValueError as exc:
                    errors.append(f"'assumptions.values.nests': {exc}")
            if "probit_draws" in values:
                try:
                    draws = int(values["probit_draws"])
                except (TypeError, ValueError):
                    errors.append("'assumptions.values.probit_draws' must be an integer")
                else:
                    if draws < 1:
                        errors.append("'assumptions.values.probit_draws' must be >= 1")
            if "probit_seed" in values:
                try:
                    int(values["probit_seed"])
                except (TypeError, ValueError):
                    errors.append("'assumptions.values.probit_seed' must be an integer")
            if "probit_method" in values and str(values["probit_method"]).lower() not in (
                    "auto", "analytical", "monte_carlo"):
                errors.append("'assumptions.values.probit_method' must be "
                              "'auto', 'analytical' or 'monte_carlo'")
            shares = values.get("purpose_shares")
            if isinstance(shares, dict):
                for key, raw in shares.items():
                    try:
                        share = float(raw)
                    except (TypeError, ValueError):
                        errors.append(f"'assumptions.values.purpose_shares.{key}' must be numeric")
                        continue
                    if share < 0:
                        errors.append(f"'assumptions.values.purpose_shares.{key}' must be >= 0")
            mode_targets = values.get("mode_targets")
            if mode_targets is not None and not isinstance(mode_targets, dict):
                errors.append("'assumptions.values.mode_targets' must be an object")
            elif isinstance(mode_targets, dict):
                for key, raw in mode_targets.items():
                    try:
                        share = float(raw)
                    except (TypeError, ValueError):
                        errors.append(f"'assumptions.values.mode_targets.{key}' must be numeric")
                        continue
                    if share < 0:
                        errors.append(f"'assumptions.values.mode_targets.{key}' must be >= 0")
        land_growth = appraisal.get("land_use_growth") if isinstance(appraisal, dict) else None
        if isinstance(appraisal, dict) and "land_use_growth" in appraisal \
                and not isinstance(land_growth, dict):
            errors.append("'assumptions.appraisal.land_use_growth' must be an object")
        if isinstance(land_growth, dict):
            for field in ("population_pct", "employment_pct"):
                if field not in land_growth:
                    continue
                try:
                    value = float(land_growth[field])
                except (TypeError, ValueError):
                    errors.append(
                        f"'assumptions.appraisal.land_use_growth.{field}' must be numeric")
                    continue
                if not -100.0 <= value <= 1000.0:
                    errors.append(f"'assumptions.appraisal.land_use_growth.{field}' "
                                  "must be within [-100, 1000]")
        if "days_per_year" in assumptions:
            try:
                days = float(assumptions["days_per_year"])
            except (TypeError, ValueError):
                errors.append("'assumptions.days_per_year' must be numeric")
            else:
                if not 0.0 < days <= 1000.0:
                    errors.append("'assumptions.days_per_year' must be within (0, 1000]")
    for z in sc["zones"]:
        for field in ("id", "name", "lon", "lat", "population", "employment", "car_ownership"):
            if field not in z:
                errors.append(f"zone {z.get('id', '?')}: missing '{field}'")
        if "imd_decile" not in z:
            errors.append(f"zone {z.get('id', '?')}: missing 'imd_decile'")
        for field in ("lon", "lat", "population", "employment"):
            if field in z:
                try:
                    number = float(z[field])
                except (TypeError, ValueError):
                    errors.append(f"zone {z.get('id', '?')}: {field} must be numeric")
                    continue
                if field in ("population", "employment") and number < 0:
                    errors.append(f"zone {z.get('id', '?')}: {field} must be >= 0")
    for s in sc["stations"]:
        for field in ("id", "name", "lon", "lat", "zone"):
            if field not in s:
                errors.append(f"station {s.get('id', '?')}: missing '{field}'")
        if s.get("zone") not in zset:
            errors.append(f"station {s.get('id')}: unknown zone {s.get('zone')}")
        for field in ("lon", "lat"):
            if field in s:
                try:
                    float(s[field])
                except (TypeError, ValueError):
                    errors.append(f"station {s.get('id', '?')}: {field} must be numeric")
    station_access = sc.get("station_access")
    if station_access is not None:
        if not isinstance(station_access, list):
            errors.append("'station_access' must be a list of station penalties")
        else:
            for i, row in enumerate(station_access):
                if not isinstance(row, dict):
                    errors.append(f"'station_access[{i}]' must be an object")
                    continue
                if row.get("station") not in sset:
                    errors.append(f"'station_access[{i}].station' must be a known station id")
                for field in ("base_min", "scheme_min"):
                    if field not in row:
                        continue
                    try:
                        minutes = float(row[field])
                    except (TypeError, ValueError):
                        errors.append(f"'station_access[{i}].{field}' must be numeric")
                        continue
                    if not math.isfinite(minutes) or minutes < 0:
                        errors.append(f"'station_access[{i}].{field}' must be finite and >= 0")
    car_network = sc.get("car_network")
    if car_network is not None:
        if not isinstance(car_network, list):
            errors.append("'car_network' must be a list of link penalties")
        else:
            for i, row in enumerate(car_network):
                if not isinstance(row, dict):
                    errors.append(f"'car_network[{i}]' must be an object")
                    continue
                for end in ("origin", "destination"):
                    if row.get(end) not in zset:
                        errors.append(f"'car_network[{i}].{end}' must be a known zone id")
                for field in ("in_base", "in_scheme"):
                    if field in row and not isinstance(row[field], bool):
                        errors.append(f"'car_network[{i}].{field}' must be true or false")
                try:
                    minutes = float(row.get("penalty_min", 0.0))
                except (TypeError, ValueError):
                    errors.append(f"'car_network[{i}].penalty_min' must be numeric")
                    continue
                if not math.isfinite(minutes) or minutes < 0:
                    errors.append(f"'car_network[{i}].penalty_min' must be finite and >= 0")
    for sv in sc["services"]:
        for field in ("id", "name", "mode", "stops", "headway_min", "speed_kmh", "fare"):
            if field not in sv:
                errors.append(f"service {sv.get('id', '?')}: missing '{field}'")
        if not isinstance(sv.get("stops"), list) or len(sv.get("stops", [])) < 2:
            errors.append(f"service {sv.get('id')}: needs at least two stops")
        for stop in sv.get("stops", []) if isinstance(sv.get("stops"), list) else []:
            if stop not in sset:
                errors.append(f"service {sv.get('id')}: unknown stop {stop}")
        if sv.get("mode") not in ("rail", "bus", "car", "cycle"):
            errors.append(f"service {sv.get('id')}: mode must be rail, bus, car or cycle")
        for field, minimum in (("headway_min", 0.0), ("speed_kmh", 0.0), ("fare", 0.0)):
            if field not in sv:
                continue
            try:
                value = float(sv[field])
            except (TypeError, ValueError):
                errors.append(f"service {sv.get('id')}: {field} must be numeric")
                continue
            if value <= minimum and field != "fare":
                errors.append(f"service {sv.get('id')}: {field} must be > {minimum}")
            elif value < minimum:
                errors.append(f"service {sv.get('id')}: {field} must be >= {minimum}")
        if "interchange_penalty_min" in sv:
            try:
                penalty = float(sv["interchange_penalty_min"])
            except (TypeError, ValueError):
                errors.append(f"service {sv.get('id')}: interchange_penalty_min must be numeric")
            else:
                if penalty < 0:
                    errors.append(f"service {sv.get('id')}: interchange_penalty_min must be >= 0")
    for z in sc["zones"]:
        zid = z.get("id")
        try:
            car = float(z.get("car_ownership", 0))
        except (TypeError, ValueError):
            errors.append(f"zone {zid}: car_ownership must be numeric")
        else:
            if not 0.0 <= car <= 1.0:
                errors.append(f"zone {zid}: car_ownership must be within [0, 1]")
        try:
            imd = int(z.get("imd_decile", 1))
        except (TypeError, ValueError):
            errors.append(f"zone {zid}: imd_decile must be an integer")
        else:
            if imd not in range(1, 11):
                errors.append(f"zone {zid}: imd_decile must be 1..10")
        for field in ("car_surcharge_gbp", "o_growth_pct", "d_growth_pct"):
            if field not in z:
                continue
            try:
                value = float(z[field])
            except (TypeError, ValueError):
                errors.append(f"zone {zid}: {field} must be numeric")
                continue
            if field == "car_surcharge_gbp" and value < 0:
                errors.append(f"zone {zid}: car_surcharge_gbp must be >= 0")
            if field != "car_surcharge_gbp" and not -100.0 <= value <= 1000.0:
                errors.append(f"zone {zid}: {field} must be within [-100, 1000]")
    for s in sc["stations"]:
        if "bypassed" in s and not isinstance(s["bypassed"], bool):
            errors.append(f"station {s.get('id')}: bypassed must be true or false")
    if "healthy_streets" in sc:
        from .healthy_streets import validate_healthy_streets

        errors.extend(validate_healthy_streets(sc["healthy_streets"]))
    if "safety" in sc and not isinstance(sc["safety"], dict):
        errors.append("'safety' must be an object")
    if "observed" in sc:
        errors.extend(_validate_observed(sc["observed"]))
    return errors


def apply_overrides(scenario: dict, overrides: dict | None) -> dict:
    """Return a scenario copy with UI/CLI policy levers applied.

    Supported levers (all optional):
      headway_factor      multiplies headway of policy-target services (>0)
      fare_factor         multiplies fare of policy-target services (>=0)
      vot_factor          multiplies all values of time (>0)
      capex_m             replaces appraisal capex in GBP millions (>=0)
      land_use_growth_pct replaces population and employment growth in percent
      nest_mu             replaces the nested-logit dissimilarity mu (0, 1]
      cycle_speed_kmh     replaces the cycle speed assumption (>0)
      cycle_ivt_weight    replaces the on-road cycle effort/risk weight (>0)
    """
    sc = copy.deepcopy(scenario)
    if not overrides:
        return sc

    def _num(key: str, minimum: float = 0.0) -> float | None:
        if key not in overrides or overrides[key] is None:
            return None
        try:
            value = float(overrides[key])
        except (TypeError, ValueError):
            raise ScenarioError(f"override '{key}' must be numeric") from None
        if not math.isfinite(value):
            raise ScenarioError(f"override '{key}' must be finite")
        if value < minimum:
            raise ScenarioError(f"override '{key}' must be >= {minimum}")
        return value

    headway = _num("headway_factor", 0.05)
    fare = _num("fare_factor", 0.0)
    vot = _num("vot_factor", 0.05)
    capex = _num("capex_m", 0.0)
    land = _num("land_use_growth_pct", -100.0)
    curriculum = overrides.get("curriculum")
    if curriculum is not None and not isinstance(curriculum, dict):
        raise ScenarioError("override 'curriculum' must be an object")
    nest_mu = _num("nest_mu", 0.0)
    cycle_speed = _num("cycle_speed_kmh", 0.5)
    cycle_ivt = _num("cycle_ivt_weight", 0.1)

    for sv in sc["services"]:
        if not sv.get("policy_target", False):
            continue
        if headway is not None:
            sv["headway_min"] = max(1.0, round(float(sv["headway_min"]) * headway, 4))
        if fare is not None:
            sv["fare"] = round(float(sv["fare"]) * fare, 4)

    values = sc["assumptions"]["values"]
    if vot is not None:
        for key in ("vot_business_hr", "vot_commute_hr", "vot_leisure_hr"):
            values[key] = round(float(values[key]) * vot, 4)
    if nest_mu is not None:
        if nest_mu <= 0.0 or nest_mu > 1.0:
            raise ScenarioError("override 'nest_mu' must lie in (0, 1]")
        values["nest_mu"] = round(nest_mu, 4)
    if cycle_speed is not None:
        values["cycle_speed_kmh"] = round(cycle_speed, 4)
    if cycle_ivt is not None:
        values["cycle_ivt_weight"] = round(cycle_ivt, 4)
    appraisal = sc["assumptions"]["appraisal"]
    if capex is not None:
        appraisal["capex_m"] = capex
    if land is not None:
        appraisal["land_use_growth"] = {"population_pct": land, "employment_pct": land}
    if isinstance(curriculum, dict):
        sc["assumptions"].setdefault("curriculum", {}).update(copy.deepcopy(curriculum))
    return sc


def scenario_services(sc: dict, variant: str) -> list[dict]:
    """Services available in the 'base' or 'scheme' network variant.

    Stops flagged ``bypassed`` are skipped in the scheme network only, which
    feeds the severance/equity audit through the reduced stop access.
    """
    key = "in_base" if variant == "base" else "in_scheme"
    out = []
    for sv in sc["services"]:
        if sv.get(key, not sv.get("scheme_only", False)):
            out.append(sv)
    if variant == "scheme":
        bypassed = {s["id"] for s in sc.get("stations", []) if s.get("bypassed")}
        if bypassed:
            kept = []
            for sv in out:
                stops = [st for st in sv["stops"] if st not in bypassed]
                if len(stops) == len(sv["stops"]):
                    kept.append(sv)
                elif len(stops) >= 2:
                    kept.append(dict(sv, stops=stops))
                # else: fewer than two stops remain, so drop the service rather
                # than keep serving a stop the scheme bypasses.
            out = kept
    return out


def scenario_junctions(sc: dict) -> list[dict]:
    """Junction variants from ``scenario['junction']`` (object or list).

    Each returned copy carries ``in_base``/``in_scheme`` flags.  A bare object
    keeps the legacy meaning - the scheme junction only - so existing scenarios
    are unchanged; list entries default the same way and set ``"in_base": true``
    for a do-minimum variant.
    """
    raw = sc.get("junction")
    if not raw:
        return []
    out = []
    for block in raw if isinstance(raw, list) else [raw]:
        if not isinstance(block, dict):
            continue
        variant = dict(block)
        variant.setdefault("in_base", False)
        variant.setdefault("in_scheme", True)
        out.append(variant)
    return out


def scenario_station_access(sc: dict, variant: str) -> dict[str, float]:
    """Station access/egress penalty minutes for the 'base' or 'scheme' variant.

    ``station_access`` is a list of ``{"station": id, "base_min": x,
    "scheme_min": y}`` rows; a missing or zero value means no penalty.  The
    penalty represents the extra effort of an inaccessible station (stairs,
    no lift) and enters door-to-door cost as walking-equivalent minutes.
    """
    field = "base_min" if variant == "base" else "scheme_min"
    out: dict[str, float] = {}
    for row in sc.get("station_access") or []:
        if not isinstance(row, dict) or not row.get("station"):
            continue
        try:
            minutes = float(row.get(field, 0.0) or 0.0)
        except (TypeError, ValueError):
            continue
        if minutes > 0:
            out[str(row["station"])] = minutes
    return out


def scenario_car_penalties(sc: dict, variant: str) -> dict[tuple[str, str], float]:
    """Extra car in-vehicle minutes by (origin, destination) zone pair.

    ``car_network`` rows are ``{"origin": id, "destination": id,
    "penalty_min": x, "in_base": bool, "in_scheme": bool}``; the flags default
    to both cases.  The model's car network is zone-to-zone, so this penalises
    the OD pair, not a geometric link - a bridge closure is modelled by
    penalising the pairs that cross it.
    """
    key = "in_base" if variant == "base" else "in_scheme"
    out: dict[tuple[str, str], float] = {}
    for row in sc.get("car_network") or []:
        if not isinstance(row, dict) or not row.get(key, True):
            continue
        try:
            minutes = float(row.get("penalty_min", 0.0) or 0.0)
        except (TypeError, ValueError):
            continue
        origin, destination = row.get("origin"), row.get("destination")
        if not origin or not destination or minutes <= 0:
            continue
        pair = (str(origin), str(destination))
        out[pair] = out.get(pair, 0.0) + minutes
    return out


def scenario_zones(sc: dict, variant: str) -> list[dict]:
    zones = [dict(z) for z in sc["zones"]]
    if variant != "scheme":
        return zones
    growth = sc["assumptions"]["appraisal"].get("land_use_growth", {})
    pop_f = 1.0 + float(growth.get("population_pct", 0.0)) / 100.0
    emp_f = 1.0 + float(growth.get("employment_pct", 0.0)) / 100.0
    for z in zones:
        o_f = 1.0 + float(z.get("o_growth_pct", 0.0)) / 100.0
        d_f = 1.0 + float(z.get("d_growth_pct", 0.0)) / 100.0
        z["population"] = float(z["population"]) * pop_f * o_f
        z["employment"] = float(z["employment"]) * emp_f * d_f
    return zones


def template_scenario(name: str) -> dict:
    """Rapid tomorrow-morning scaffolding: a tiny but fully valid scenario."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or "scenario"
    return {
        "schema": SCHEMA,
        "name": name,
        "slug": slug,
        "description": f"{name} - scaffolded by ImperialTAG. Edit the scaffold network and zones for your scheme.",
        "study_area": {"centre": [-2.2426, 53.4808], "bbox": [-2.55, 53.35, -1.95, 53.60]},
        "zones": [
            {"id": "Z1", "name": "Origin", "lon": -2.2426, "lat": 53.4808, "population": 60000,
             "employment": 25000, "car_ownership": 0.45, "imd_decile": 5, "borough": "Manchester"},
            {"id": "Z2", "name": "Destination", "lon": -2.293, "lat": 53.487, "population": 50000,
             "employment": 60000, "car_ownership": 0.30, "imd_decile": 4, "borough": "Salford"},
        ],
        "stations": [
            {"id": "S1", "name": "Origin Stop", "lon": -2.2426, "lat": 53.4808, "zone": "Z1"},
            {"id": "S2", "name": "Destination Stop", "lon": -2.293, "lat": 53.487, "zone": "Z2"},
        ],
        "services": [
            {"id": "existing-bus", "name": "Existing bus", "mode": "bus", "stops": ["S1", "S2"],
             "headway_min": 10, "speed_kmh": 18, "fare": 1.75, "in_base": True, "in_scheme": True},
            {"id": "new-express", "name": "New express service", "mode": "bus", "stops": ["S1", "S2"],
             "headway_min": 12, "speed_kmh": 30, "fare": 1.75, "in_base": False, "in_scheme": True,
             "policy_target": True},
        ],
        "assumptions": {
            "appraisal": {"capex_m": 50.0, "opex_m_per_year": 2.0,
                          "construction_years": 2, "optimism_bias_pct": 30.0},
        },
    }
