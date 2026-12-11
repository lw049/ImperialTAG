"""Observed-data schemas for the transport survey and sensor sources.

The appraisal is scenario-driven, so this module is the front door for real
observations: it validates and normalises one record set per source into a
tidy list of dicts that later calibration can consume.

Supported kinds (``OBSERVATION_SCHEMAS``):

* ``ltds`` - London Travel Demand Survey travel-diary trips;
* ``link_counts`` - observed link or screenline counts;
* ``stated_preference`` - SP choice tasks;
* ``turning_counts`` - junction turning counts;
* ``signal_timings`` - stage-based signal timings;
* ``conflict_sensor`` - AI conflict-sensor events (with a TTC severity);
* ``ibus_avl`` - TfL iBus automatic vehicle location;
* ``gps`` - raw GPS traces;
* ``active_counts`` - automated cycle and pedestrian counts.

Nothing here reaches the network: ``normalise_observations`` returns records,
counts and per-field errors, so a caller can decide whether a data set is
trustworthy before it touches a model.
"""

from __future__ import annotations

import math
from datetime import datetime

# Modes accepted in an LTDS diary (TfL's own categories, condensed).
LTDS_MODES = frozenset({"walk", "cycle", "bus", "rail", "underground", "dlr",
                        "tram", "car", "taxi", "other"})
TURNING_MOVEMENTS = frozenset({"left", "through", "right", "u_turn"})
ACTIVE_MODES = frozenset({"cycle", "pedestrian"})

# TTC thresholds in seconds for the conflict-severity bands.
TTC_SEVERE_S = 1.5
TTC_MODERATE_S = 3.0


def _num(value, field: str, errors: list, index: int, minimum=None) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        errors.append({"index": index, "field": field, "message": "must be numeric"})
        return None
    if not math.isfinite(out):
        errors.append({"index": index, "field": field, "message": "must be finite"})
        return None
    if minimum is not None and out < minimum:
        errors.append({"index": index, "field": field,
                       "message": f"must be >= {minimum:g}"})
        return None
    return out


def _text(record: dict, field: str, errors: list, index: int) -> str | None:
    value = record.get(field)
    if value is None or str(value).strip() == "":
        errors.append({"index": index, "field": field, "message": "is required"})
        return None
    return str(value).strip()


def _lat_lon(record: dict, errors: list, index: int) -> tuple[float, float] | None:
    lat = _num(record.get("lat"), "lat", errors, index)
    lon = _num(record.get("lon"), "lon", errors, index)
    if lat is None or lon is None:
        return None
    if not -90.0 <= lat <= 90.0:
        errors.append({"index": index, "field": "lat", "message": "must be within [-90, 90]"})
        return None
    if not -180.0 <= lon <= 180.0:
        errors.append({"index": index, "field": "lon", "message": "must be within [-180, 180]"})
        return None
    return lon, lat


def time_to_collision(proximity_m: float, speed_a_kmh: float,
                      speed_b_kmh: float) -> float:
    """TTC in seconds: gap divided by the closing speed.

    The closing speed is proxied by the faster of the two road users, which is
    conservative when they travel in the same direction and correct for a
    head-on approach.  Returns ``inf`` when neither is moving.
    """
    if proximity_m < 0 or speed_a_kmh < 0 or speed_b_kmh < 0:
        raise ValueError("distance and speeds must be non-negative")
    closing_mps = max(speed_a_kmh, speed_b_kmh) / 3.6
    return proximity_m / closing_mps if closing_mps > 0 else math.inf


def conflict_severity(ttc_s: float) -> str:
    """Severity band from the time to collision: severe/moderate/minor."""
    if ttc_s < TTC_SEVERE_S:
        return "severe"
    if ttc_s < TTC_MODERATE_S:
        return "moderate"
    return "minor"


# ---------------------------------------------------------------------------
# Per-kind normalisers: each returns a tidy record or raises via ``errors``.
# ---------------------------------------------------------------------------
def _ltds(record: dict, index: int, errors: list) -> dict | None:
    mode = _text(record, "mode", errors, index)
    if mode is not None and mode not in LTDS_MODES:
        errors.append({"index": index, "field": "mode",
                       "message": f"unknown LTDS mode {mode!r}"})
        return None
    depart = _num(record.get("depart_min"), "depart_min", errors, index, 0.0)
    arrive = _num(record.get("arrive_min"), "arrive_min", errors, index, 0.0)
    if depart is not None and arrive is not None and arrive < depart:
        errors.append({"index": index, "field": "arrive_min",
                       "message": "must not precede depart_min"})
        return None
    out = {"household_id": _text(record, "household_id", errors, index),
           "person_id": _text(record, "person_id", errors, index),
           "trip_id": _text(record, "trip_id", errors, index),
           "mode": mode, "purpose": _text(record, "purpose", errors, index),
           "origin": _text(record, "origin", errors, index),
           "destination": _text(record, "destination", errors, index),
           "depart_min": depart, "arrive_min": arrive,
           "distance_km": _num(record.get("distance_km"), "distance_km", errors,
                               index, 0.0),
           "weight": _num(record.get("weight", 1.0), "weight", errors, index, 0.0)}
    return None if errors else out


def _link_counts(record: dict, index: int, errors: list) -> dict | None:
    return {"link_id": _text(record, "link_id", errors, index),
            "count": _num(record.get("count"), "count", errors, index, 0.0),
            "period": record.get("period", "all"),
            "minutes": _num(record.get("minutes", 60.0), "minutes", errors, index, 0.0)}


def _stated_preference(record: dict, index: int, errors: list) -> dict | None:
    chosen = record.get("chosen")
    if not isinstance(chosen, (bool, int)):
        errors.append({"index": index, "field": "chosen", "message": "must be boolean"})
        return None
    attributes = record.get("attributes")
    if attributes is not None and not isinstance(attributes, dict):
        errors.append({"index": index, "field": "attributes", "message": "must be an object"})
        return None
    return {"respondent_id": _text(record, "respondent_id", errors, index),
            "task_id": _text(record, "task_id", errors, index),
            "alternative_id": _text(record, "alternative_id", errors, index),
            "chosen": bool(chosen),
            "travel_time_min": _num(record.get("travel_time_min"), "travel_time_min",
                                    errors, index, 0.0),
            "cost_gbp": _num(record.get("cost_gbp"), "cost_gbp", errors, index, 0.0),
            "attributes": dict(attributes or {})}


def _turning_counts(record: dict, index: int, errors: list) -> dict | None:
    movement = _text(record, "movement", errors, index)
    if movement is not None and movement not in TURNING_MOVEMENTS:
        errors.append({"index": index, "field": "movement",
                       "message": f"must be one of {sorted(TURNING_MOVEMENTS)}"})
        return None
    return {"site_id": _text(record, "site_id", errors, index),
            "approach": _text(record, "approach", errors, index),
            "movement": movement,
            "period": _text(record, "period", errors, index),
            "minutes": _num(record.get("minutes", 60.0), "minutes", errors, index, 0.0),
            "count": _num(record.get("count"), "count", errors, index, 0.0)}


def _signal_timings(record: dict, index: int, errors: list) -> dict | None:
    cycle = _num(record.get("cycle_s"), "cycle_s", errors, index, 1.0)
    green = _num(record.get("green_s"), "green_s", errors, index, 0.0)
    lost = _num(record.get("lost_time_s", 0.0), "lost_time_s", errors, index, 0.0)
    if cycle is not None and green is not None and lost is not None and green + lost > cycle:
        errors.append({"index": index, "field": "green_s",
                       "message": "green_s + lost_time_s must not exceed cycle_s"})
        return None
    return {"junction_id": _text(record, "junction_id", errors, index),
            "stage_id": _text(record, "stage_id", errors, index),
            "cycle_s": cycle, "green_s": green, "lost_time_s": lost}


def _conflict_sensor(record: dict, index: int, errors: list) -> dict | None:
    proximity = _num(record.get("proximity_m"), "proximity_m", errors, index, 0.0)
    speed_a = _num(record.get("speed_a_kmh", 0.0), "speed_a_kmh", errors, index, 0.0)
    speed_b = _num(record.get("speed_b_kmh", 0.0), "speed_b_kmh", errors, index, 0.0)
    if proximity is None or speed_a is None or speed_b is None:
        return None
    ttc = time_to_collision(proximity, speed_a, speed_b)
    return {"sensor_id": _text(record, "sensor_id", errors, index),
            "timestamp": _text(record, "timestamp", errors, index),
            "road_user_a": _text(record, "road_user_a", errors, index),
            "road_user_b": _text(record, "road_user_b", errors, index),
            "proximity_m": proximity, "speed_a_kmh": speed_a, "speed_b_kmh": speed_b,
            "ttc_s": None if math.isinf(ttc) else round(ttc, 4),
            "severity": conflict_severity(ttc),
            "conflict_type": record.get("conflict_type")}


def _ibus_avl(record: dict, index: int, errors: list) -> dict | None:
    coords = _lat_lon(record, errors, index)
    if coords is None:
        return None
    return {"vehicle_id": _text(record, "vehicle_id", errors, index),
            "route_id": _text(record, "route_id", errors, index),
            "trip_id": _text(record, "trip_id", errors, index),
            "stop_id": _text(record, "stop_id", errors, index),
            "timestamp": _text(record, "timestamp", errors, index),
            "scheduled_time": record.get("scheduled_time"),
            "lon": coords[0], "lat": coords[1]}


def _gps(record: dict, index: int, errors: list) -> dict | None:
    coords = _lat_lon(record, errors, index)
    if coords is None:
        return None
    return {"device_id": _text(record, "device_id", errors, index),
            "timestamp": _text(record, "timestamp", errors, index),
            "lon": coords[0], "lat": coords[1],
            "speed_kmh": _num(record.get("speed_kmh", 0.0), "speed_kmh", errors,
                             index, 0.0),
            "mode": record.get("mode"), "heading_deg": record.get("heading_deg")}


def _active_counts(record: dict, index: int, errors: list) -> dict | None:
    mode = _text(record, "mode", errors, index)
    if mode is not None and mode not in ACTIVE_MODES:
        errors.append({"index": index, "field": "mode",
                       "message": f"must be one of {sorted(ACTIVE_MODES)}"})
        return None
    return {"site_id": _text(record, "site_id", errors, index),
            "timestamp": _text(record, "timestamp", errors, index),
            "direction": record.get("direction", "both"),
            "mode": mode, "count": _num(record.get("count"), "count", errors,
                                        index, 0.0),
            "interval_min": _num(record.get("interval_min", 15.0), "interval_min",
                                 errors, index, 0.0)}


# kind -> (normaliser, description)
OBSERVATION_SCHEMAS: dict[str, dict] = {
    "ltds": {"description": "London Travel Demand Survey diary trips",
             "normaliser": _ltds, "source": "LTDS"},
    "link_counts": {"description": "observed link or screenline counts",
                    "normaliser": _link_counts, "source": "traffic counts"},
    "stated_preference": {"description": "stated-preference choice tasks",
                          "normaliser": _stated_preference, "source": "SP survey"},
    "turning_counts": {"description": "junction turning counts",
                       "normaliser": _turning_counts, "source": "manual/ATC"},
    "signal_timings": {"description": "stage-based signal timings",
                       "normaliser": _signal_timings, "source": "SCOOT"},
    "conflict_sensor": {"description": "AI conflict-sensor events",
                        "normaliser": _conflict_sensor, "source": "VivaCity"},
    "ibus_avl": {"description": "TfL iBus automatic vehicle location",
                 "normaliser": _ibus_avl, "source": "iBus AVL"},
    "gps": {"description": "GPS traces", "normaliser": _gps, "source": "GPS"},
    "active_counts": {"description": "automated cycle and pedestrian counts",
                      "normaliser": _active_counts, "source": "ATC"},
}


def observation_kinds() -> list[str]:
    """The supported observation kinds, in registry order."""
    return list(OBSERVATION_SCHEMAS)


def normalise_observations(kind: str, records: list[dict]) -> dict:
    """Validate and coerce one record set.

    Returns ``{"kind", "source", "count", "valid", "records", "errors"}`` where
    ``records`` keeps only the valid rows and ``errors`` lists
    ``{"index", "field", "message"}`` for every rejected field.
    """
    if kind not in OBSERVATION_SCHEMAS:
        raise ValueError(f"unknown observation kind: {kind!r}")
    if not isinstance(records, list):
        raise ValueError("records must be a list of objects")
    schema = OBSERVATION_SCHEMAS[kind]
    clean: list[dict] = []
    errors: list[dict] = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append({"index": index, "field": None,
                           "message": "record must be an object"})
            continue
        row_errors: list[dict] = []
        out = schema["normaliser"](record, index, row_errors)
        errors.extend(row_errors)
        if out is not None and not row_errors:
            clean.append(out)
    return {"kind": kind, "source": schema["source"],
            "count": len(records), "valid": len(clean),
            "records": clean, "errors": errors}


def parse_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 timestamp (the schema's timestamp convention)."""
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"not an ISO-8601 timestamp: {value!r}") from None
