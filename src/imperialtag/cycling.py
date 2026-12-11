"""Latent cycling demand for active-travel appraisal.

The operational mode choice has no cycle alternative (``MODES`` is rail, bus,
car), so cycling demand is suppressed to zero by construction.  This module
estimates the demand that would appear if a cycle alternative existed:

* :func:`cycle_level_of_service` turns a list of street segments into a
  length-weighted level of service (0 = hostile, 1 = protected);
* :func:`cycle_generalised_cost` values cycle time plus the stress of riding
  in mixed traffic, in pounds;
* :func:`latent_cycle_probability` is a binary logit between cycling and the
  best motorised alternative, tapered by a distance propensity;
* :func:`latent_cycling_demand` aggregates that over zones into latent trips,
  distance bands and health (MET-minutes).

All values are sketch-level research estimates, not observed cycle counts.
"""

from __future__ import annotations

import math

from .spatial import haversine_m

# Free-flow cycling speed in London traffic, km/h.
CYCLE_SPEED_KMH = 15.0
# Beyond this distance almost nobody cycles; the propensity tapers to zero.
MAX_CYCLE_KM = 15.0
# Distance at which the propensity starts to fall (most cycle trips are short).
FULL_PROPENSITY_KM = 3.0
# Extra minutes per km of riding in the worst traffic, expressed as stress.
MAX_STRESS_MIN_PER_KM = 3.0
# MET value for utility cycling and the minutes in a MET-minute.
CYCLE_MET = 6.8

# Segment classes: quality (0..1) of the cycling experience.
SEGMENT_QUALITY = {
    "protected": 1.0,
    "painted": 0.6,
    "quiet": 0.75,
    "shared": 0.35,
    "hostile": 0.1,
}


def cycle_level_of_service(segments: list[dict]) -> dict:
    """Length-weighted cycle level of service from street segments.

    Each segment is ``{"km": float, "class": "protected"|"painted"|"quiet"|
    "shared"|"hostile"}`` (a numeric ``quality`` overrides the class).
    Returns ``{"quality", "km", "km_by_class", "stress_km"}`` where ``stress_km``
    is km ridden below 0.5 quality.
    """
    km_by_class: dict[str, float] = {}
    quality_km = 0.0
    stress_km = 0.0
    total = 0.0
    for seg in segments:
        km = float(seg.get("km", 0.0))
        if km < 0:
            raise ValueError("segment km must be non-negative")
        cls = str(seg.get("class", "shared"))
        quality = seg.get("quality")
        if quality is None:
            if cls not in SEGMENT_QUALITY:
                raise ValueError(f"unknown cycle segment class: {cls!r}")
            quality = SEGMENT_QUALITY[cls]
        quality = min(1.0, max(0.0, float(quality)))
        km_by_class[cls] = km_by_class.get(cls, 0.0) + km
        quality_km += quality * km
        stress_km += km * max(0.0, 0.5 - quality) / 0.5
        total += km
    quality = quality_km / total if total > 0 else 0.0
    return {"quality": round(quality, 6), "km": round(total, 6),
            "km_by_class": {k: round(v, 6) for k, v in sorted(km_by_class.items())},
            "stress_km": round(stress_km, 6)}


def cycle_generalised_cost(distance_km: float, vot_hr: float, quality: float = 0.5,
                           stress_min_per_km: float = MAX_STRESS_MIN_PER_KM,
                           fixed_cost_gbp: float = 0.0) -> float:
    """Cycle generalised cost in pounds: time cost plus traffic-stress cost.

    ``c = fixed + v * (t + stress)`` with ``t = d / 15 km/h`` and
    ``stress = (1 - quality) * stress_min_per_km * d``.
    """
    if distance_km < 0:
        raise ValueError("distance_km must be non-negative")
    if not 0.0 <= quality <= 1.0:
        raise ValueError("quality must lie in [0, 1]")
    v = float(vot_hr) / 60.0
    minutes = distance_km / CYCLE_SPEED_KMH * 60.0
    stress = (1.0 - quality) * float(stress_min_per_km) * distance_km
    return float(fixed_cost_gbp) + v * (minutes + stress)


def distance_propensity(distance_km: float, full_km: float = FULL_PROPENSITY_KM,
                        max_km: float = MAX_CYCLE_KM) -> float:
    """Share of the population willing to consider a cycle trip of this length.

    1 up to ``full_km``, then linear to 0 at ``max_km``; 0 beyond.
    """
    if distance_km < 0:
        raise ValueError("distance_km must be non-negative")
    if distance_km <= full_km:
        return 1.0
    if distance_km >= max_km:
        return 0.0
    return (max_km - distance_km) / (max_km - full_km)


def latent_cycle_probability(distance_km: float, gc_cycle: float, gc_alt: float,
                             lam: float = 0.08) -> float:
    """Probability of cycling: propensity(d) * binary logit against the alternative."""
    if lam <= 0:
        raise ValueError("lam must be positive")
    if not math.isfinite(gc_cycle):
        # No cycle alternative on this OD pair: nothing can be latent.
        return 0.0
    if not math.isfinite(gc_alt):
        # No motorised alternative at all: cycle if the distance is plausible.
        return distance_propensity(distance_km)
    p = distance_propensity(distance_km)
    if p <= 0:
        return 0.0
    diff = -lam * (gc_cycle - gc_alt)
    return p / (1.0 + math.exp(-max(-700.0, min(700.0, diff))))


def _pair_get(values, key: tuple[str, str], default: float = math.inf) -> float:
    if isinstance(values, dict):
        return float(values.get(key, default))
    raise ValueError("cost inputs must be dicts keyed by (origin, destination)")


def latent_cycling_demand(zones: list[dict], cycle_costs: dict, alternative_costs: dict,
                          trips: dict, lam: float = 0.08,
                          quality: float = 0.5) -> dict:
    """Latent cycle trips over all zone pairs.

    ``cycle_costs`` / ``alternative_costs`` are ``{(o, d): GBP}`` and ``trips``
    is ``{(o, d): intrazonal-OD trip total}`` (for example a gravity matrix
    total).  The latent demand is the cycle share times the trip total, i.e.
    the trips that the current three-mode choice set cannot represent.

    Returns ``{"latent_trips", "share_of_trips", "by_distance_band",
    "mean_distance_km", "met_minutes", "quality"}``.
    """
    if not zones:
        return {"latent_trips": 0.0, "share_of_trips": 0.0, "by_distance_band": {},
                "mean_distance_km": 0.0, "met_minutes": 0.0, "quality": float(quality)}
    coords = {z["id"]: (float(z["lon"]), float(z["lat"])) for z in zones}

    def km(a: str, b: str) -> float:
        return haversine_m(*coords[a], *coords[b]) / 1000.0 * 1.25  # network detour

    bands = {"0-2 km": (0.0, 2.0), "2-5 km": (2.0, 5.0),
             "5-10 km": (5.0, 10.0), "10-15 km": (10.0, 15.0)}
    band_trips = {b: 0.0 for b in bands}
    band_latent = {b: 0.0 for b in bands}
    total = latent = weighted_km = met = 0.0
    for (o, d), demand in trips.items():
        if o == d or o not in coords or d not in coords:
            continue
        demand = float(demand)
        if demand <= 0:
            continue
        distance = km(o, d)
        total += demand
        p = latent_cycle_probability(distance, _pair_get(cycle_costs, (o, d)),
                                     _pair_get(alternative_costs, (o, d)), lam)
        latent_p = demand * p
        latent += latent_p
        weighted_km += latent_p * distance
        met += latent_p * distance / CYCLE_SPEED_KMH * 60.0 * CYCLE_MET
        for band, (lo, hi) in bands.items():
            if lo <= distance < hi or (band == "10-15 km" and distance == hi):
                band_trips[band] += demand
                band_latent[band] += latent_p
                break
    return {
        "latent_trips": round(latent, 3),
        "share_of_trips": round(latent / total, 6) if total > 0 else 0.0,
        "by_distance_band": {
            b: {"trips": round(band_trips[b], 3), "latent": round(band_latent[b], 3),
                "latent_share": round(band_latent[b] / band_trips[b], 6)
                if band_trips[b] > 0 else 0.0}
            for b in bands},
        "mean_distance_km": round(weighted_km / latent, 4) if latent > 0 else 0.0,
        "met_minutes": round(met, 2),
        "quality": round(float(quality), 6),
    }
