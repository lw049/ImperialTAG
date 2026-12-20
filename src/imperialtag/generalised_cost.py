"""Generalised cost and mode shift.

Implements the ImperialTAG cost specification::

    c_ijk = m_ijk + v * (t_ivt + w_walk*t_walk + w_wait*t_wait + w_int*N_int)

with purpose-specific values of time (Business GBP 35/h, Commute GBP 7/h,
Leisure GBP 7/h) and the WebTAG Unit M2.1 incremental logit::

    P1_ijk proportional to P0_ijk * exp(-lambda * delta_c_ijk)

The proportionality constant is the normalising sum over modes, so P1 sums to 1.
"""

from __future__ import annotations

import heapq
import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from .spatial import haversine_m

MODES = ("rail", "bus", "car", "cycle")
PURPOSES = ("commute", "business", "leisure")

# Dwell time per intermediate stop, minutes.
DWELL_MIN = 0.5
# On-road cycling follows the road network rather than the crow-flies distance.
CYCLE_ROUTE_FACTOR = 1.2

INF = math.inf


def mode_index(mode: str) -> int:
    """Position of ``mode`` in MODES, with a clear error when it is absent."""
    try:
        return MODES.index(mode)
    except ValueError:
        raise ValueError(f"mode {mode!r} is not in MODES={MODES}") from None


# ---------------------------------------------------------------------------
# Values of time
# ---------------------------------------------------------------------------
def vot_gbp_per_hour(values: dict, purpose: str) -> float:
    key = {"commute": "vot_commute_hr", "business": "vot_business_hr",
           "leisure": "vot_leisure_hr"}[purpose]
    return float(values[key])


def generalised_cost(leg, vot_hr: float, values: dict) -> float:
    """c = m + v*(ict*ivt + w_walk*walk + rti*w_wait*wait + w_int*N_int), pounds.

    ``ict_ivt_discount`` discounts in-vehicle time on ICT-equipped vehicles
    (Wi-Fi/USB rail or express bus), and ``rti_wait_discount`` discounts wait
    time where real-time passenger information is available.  Both default to
    1.0 (no discount) when the leg carries no such equipment.
    """
    if not isinstance(leg, dict):
        leg = leg.as_dict()
    if not leg.get("available", False):
        return INF
    v = vot_hr / 60.0  # GBP per minute
    ict = float(values.get("ict_ivt_discount", 1.0)) if leg.get("ict_equipped") else 1.0
    rti = float(values.get("rti_wait_discount", 1.0)) if leg.get("real_time_info") else 1.0
    # Cycling effort/risk is a multiplier on in-vehicle time (WebTAG A5.1);
    # every other mode keeps the neutral 1.0.
    effort = float(leg.get("ivt_weight", 1.0) or 1.0)
    penalty_min = leg.get("interchange_penalty_min")
    if penalty_min is None:  # legacy legs: the global value per interchange
        penalty_min = float(values["interchange_penalty_min"]) * float(leg["interchanges"])
    return (float(leg["fare"])
            + v * (ict * effort * float(leg["ivt_min"])
                   + float(values["walk_weight"]) * float(leg["walk_min"])
                   + rti * float(values["wait_weight"]) * float(leg["wait_min"])
                   + float(penalty_min)))


def healthy_streets_adjusted_values(values: dict, walk_factor: float,
                                    interchange_factor: float) -> dict:
    """Copy of ``values`` with the Healthy Streets junction uplift applied.

    ``walk_factor`` scales the walking weight and ``interchange_factor`` the
    interchange penalty (both in minutes); every other assumption is kept.
    """
    adjusted = dict(values)
    adjusted["walk_weight"] = float(values["walk_weight"]) * float(walk_factor)
    adjusted["interchange_penalty_min"] = (float(values["interchange_penalty_min"])
                                           * float(interchange_factor))
    return adjusted


# ---------------------------------------------------------------------------
# Network routing per mode
# ---------------------------------------------------------------------------
@dataclass
class Leg:
    mode: str
    available: bool = False
    ivt_min: float = 0.0
    walk_min: float = 0.0
    wait_min: float = 0.0
    interchanges: int = 0
    fare: float = 0.0
    distance_km: float = 0.0
    services: tuple = field(default_factory=tuple)
    ict_equipped: bool = False
    real_time_info: bool = False
    ivt_weight: float = 1.0
    interchange_penalty_min: float | None = None

    def as_dict(self) -> dict:
        return {"mode": self.mode, "available": self.available,
                "ivt_min": round(self.ivt_min, 4), "walk_min": round(self.walk_min, 4),
                "wait_min": round(self.wait_min, 4), "interchanges": self.interchanges,
                "fare": round(self.fare, 4), "distance_km": round(self.distance_km, 4),
                "services": list(self.services), "ict_equipped": self.ict_equipped,
                "real_time_info": self.real_time_info, "ivt_weight": self.ivt_weight,
                "interchange_penalty_min": self.interchange_penalty_min}


def service_is_ict_equipped(service: dict) -> bool:
    """True when a service offers productive-travel amenities (Wi-Fi/USB)."""
    return bool(service.get("ict_equipped") or service.get("wifi") or service.get("usb"))


def service_has_real_time_info(service: dict) -> bool:
    """True when a service publishes real-time passenger information."""
    return bool(service.get("real_time_info"))


def _segment_time_min(a: dict, b: dict, speed_kmh: float) -> float:
    km = haversine_m(float(a["lon"]), float(a["lat"]),
                     float(b["lon"]), float(b["lat"])) / 1000.0
    return km / max(speed_kmh, 1.0) * 60.0 + DWELL_MIN


def _build_mode_adjacency(services: list[dict], stations: dict[str, dict],
                         mode: str, values: dict, vot_hr: float) -> tuple[dict, dict, dict]:
    """State graph over (stop, service). Returns adjacency, at_stop, headways."""
    adj: dict[tuple[str, str], list[tuple[tuple[str, str], float, str, float]]] = defaultdict(list)
    at_stop: dict[str, list[str]] = defaultdict(list)
    headway: dict[str, float] = {}
    v = vot_hr / 60.0
    for svc in services:
        if svc["mode"] != mode:
            continue
        sid = svc["id"]
        headway[sid] = float(svc["headway_min"])
        stops = svc["stops"]
        for stop in stops:
            at_stop[stop].append(sid)
        for a, b in zip(stops[:-1], stops[1:], strict=False):
            t = _segment_time_min(stations[a], stations[b], float(svc["speed_kmh"]))
            adj[(a, sid)].append(((b, sid), v * t, "ride", t))
            adj[(b, sid)].append(((a, sid), v * t, "ride", t))
    penalty = float(values["interchange_penalty_min"])
    w_wait = float(values["wait_weight"])
    fares = {sv["id"]: float(sv["fare"]) for sv in services if sv["mode"] == mode}
    penalties = {sv["id"]: float(sv.get("interchange_penalty_min", penalty)) for sv in services}
    for stop, svcs in at_stop.items():
        for s1 in svcs:
            for s2 in svcs:
                if s1 == s2:
                    continue
                # Bus transfers are free under the Hopper fare; rail interchange
                # pays a 50% marginal fare (a zonal-cap approximation).  An
                # inaccessible station adds its access penalty to the transfer.
                fare_inc = 0.0 if mode == "bus" else 0.5 * fares.get(s2, 0.0)
                access_penalty = float(stations[stop].get("access_penalty_min", 0.0))
                transfer_cost = v * (penalties.get(s2, penalty) + w_wait * 0.5 * headway[s2]
                                     + access_penalty) + fare_inc
                adj[(stop, s1)].append(((stop, s2), transfer_cost, "transfer", 0.5 * headway[s2]))
    # Ensure isolated states exist.
    for stop, svcs in at_stop.items():
        for sid in svcs:
            adj.setdefault((stop, sid), [])
    return adj, at_stop, headway


def _nearby(network, point: str, candidates: list[str], limit_m: float) -> list[tuple[str, float]]:
    out = []
    dist = network.distances_from(point)
    for c in candidates:
        d = dist.get(c, INF)
        if math.isfinite(d) and d <= limit_m:
            out.append((c, d))
    out.sort(key=lambda x: x[1])
    return out


def _route_transit(services: list[dict], stations: dict[str, dict], zones: list[dict],
                   network, mode: str, values: dict, vot_hr: float,
                   max_walk_m: float = 2000.0) -> dict:
    """Return {(origin zone, destination zone): Leg} for one transit mode and VoT."""
    adj, at_stop, headway = _build_mode_adjacency(services, stations, mode, values, vot_hr)
    if not at_stop:
        return {}
    svc_by_id = {s["id"]: s for s in services if s["mode"] == mode}
    walk_speed_kmh = float(values["walk_speed_kmh"])
    w_walk = float(values["walk_weight"])
    w_wait = float(values["wait_weight"])
    penalty = float(values["interchange_penalty_min"])
    penalties = {s["id"]: float(s.get("interchange_penalty_min", penalty))
                 for s in services}
    v = vot_hr / 60.0
    station_ids = sorted(at_stop)
    # Egress depends only on the destination, so compute it once per zone.
    egress_by_zone = {destination["id"]: _nearby(network, destination["id"], station_ids,
                                                 max_walk_m) for destination in zones}
    results: dict[tuple[str, str], Leg] = {}

    for origin in zones:
        oid = origin["id"]
        access = _nearby(network, oid, station_ids, max_walk_m)
        if not access:
            continue
        # Label = (cost, ivt, wait, interchanges, services, access_walk, interchange_penalty).
        # Carrying the components in the label keeps them exactly consistent
        # with the optimal path (no post-hoc path reconstruction).
        labels: dict[tuple[str, str], tuple] = {}
        pq: list = []
        counter = 0
        for stop, dist_m in access:
            walk_min = (dist_m / 1000.0 / walk_speed_kmh * 60.0
                        + float(stations[stop].get("access_penalty_min", 0.0)))
            for sid in at_stop[stop]:
                fare = float(next(s for s in services if s["id"] == sid)["fare"])
                cost = v * (w_walk * walk_min + w_wait * 0.5 * headway[sid]) + fare
                key = (stop, sid)
                if key not in labels or cost < labels[key][0] - 1e-12:
                    labels[key] = (cost, 0.0, 0.5 * headway[sid], 0, (sid,), walk_min, 0.0)
                    counter += 1
                    heapq.heappush(pq, (cost, counter, key))
        while pq:
            d, _, u = heapq.heappop(pq)
            label = labels.get(u)
            if label is None or d > label[0] + 1e-12:
                continue
            for nxt, w, kind, raw in adj.get(u, ()):
                nd = d + w
                old = labels.get(nxt)
                if old is not None and nd >= old[0] - 1e-12:
                    continue
                if kind == "ride":
                    new = (nd, label[1] + raw, label[2], label[3], label[4], label[5], label[6])
                else:  # transfer
                    new = (nd, label[1], label[2] + raw, label[3] + 1,
                           label[4] + (nxt[1],), label[5],
                           label[6] + penalties.get(nxt[1], penalty))
                labels[nxt] = new
                counter += 1
                heapq.heappush(pq, (nd, counter, nxt))
        for destination in zones:
            did = destination["id"]
            if did == oid:
                continue
            egress = egress_by_zone.get(did, [])
            if not egress:
                continue
            best = None
            for stop, dist_m in egress:
                walk_min = (dist_m / 1000.0 / walk_speed_kmh * 60.0
                            + float(stations[stop].get("access_penalty_min", 0.0)))
                for sid in at_stop[stop]:
                    state = (stop, sid)
                    if state not in labels:
                        continue
                    label = labels[state]
                    total = label[0] + v * w_walk * walk_min
                    if best is None or total < best[0]:
                        best = (total, state, walk_min)
            if best is None:
                continue
            total, state, egress_walk = best
            _, ivt, wait, inter, boarded, access_walk, inter_penalty = labels[state]
            boarded_svcs = [svc_by_id[b] for b in boarded]
            fares = {s["id"]: float(s["fare"]) for s in boarded_svcs}
            fare = fares[boarded[0]]
            for b in boarded[1:]:
                fare += 0.0 if mode == "bus" else 0.5 * fares[b]
            leg = Leg(mode=mode, available=True, ivt_min=ivt,
                      walk_min=access_walk + egress_walk, wait_min=wait,
                      interchanges=inter, fare=fare,
                      distance_km=0.0, services=tuple(boarded),
                      ict_equipped=any(service_is_ict_equipped(s) for s in boarded_svcs),
                      real_time_info=any(service_has_real_time_info(s) for s in boarded_svcs),
                      interchange_penalty_min=inter_penalty)
            results[(oid, did)] = leg
    return results


def _route_car(zones: list[dict], values: dict,
               penalties: dict | None = None) -> dict:
    speed = float(values["car_speed_kmh"])
    per_km = float(values["car_cost_per_km"])
    fixed = float(values["car_fixed_cost"])
    route_factor = 1.25
    out = {}
    for o in zones:
        for d in zones:
            if o["id"] == d["id"]:
                continue
            km = haversine_m(float(o["lon"]), float(o["lat"]),
                             float(d["lon"]), float(d["lat"])) / 1000.0 * route_factor
            surcharge = float(o.get("car_surcharge_gbp", 0.0) or 0.0)
            extra_min = float((penalties or {}).get((o["id"], d["id"]), 0.0))
            out[(o["id"], d["id"])] = Leg(
                mode="car", available=True, ivt_min=km / speed * 60.0 + extra_min,
                walk_min=0.0, wait_min=0.0, interchanges=0,
                fare=fixed + per_km * km + surcharge, distance_km=km, services=("car",))
    return out


def _cycle_infrastructure(services: list[dict], stations: dict[str, dict]) -> dict:
    """Undirected dedicated-cycle graph: stop -> [(stop, km, minutes, junction-treated)]."""
    adj: dict[str, list[tuple[str, float, float, bool]]] = defaultdict(list)
    for svc in services:
        if svc.get("mode") != "cycle":
            continue
        speed = max(float(svc.get("speed_kmh", 15.5)), 1.0)
        treated = bool(svc.get("asl") or svc.get("cycle_gate")
                       or svc.get("junction_treatment"))
        stops = [s for s in svc.get("stops", []) if s in stations]
        for a, b in zip(stops[:-1], stops[1:], strict=False):
            km = haversine_m(float(stations[a]["lon"]), float(stations[a]["lat"]),
                             float(stations[b]["lon"]), float(stations[b]["lat"])) / 1000.0
            minutes = km / speed * 60.0
            adj[a].append((b, km, minutes, treated))
            adj[b].append((a, km, minutes, treated))
    return adj


def _cycle_path(adj, origin_stops: list[str],
                destination_stops: list[str]) -> tuple[float, float, float] | None:
    """Fastest dedicated cycle route: (km, minutes, treated-km share) or None."""
    if not origin_stops or not destination_stops:
        return None
    dest = set(destination_stops)
    # label = (minutes, km, treated km); multi-source Dijkstra over the lane graph.
    best: dict[str, tuple[float, float, float]] = {}
    pq: list = []
    counter = 0
    for stop in origin_stops:
        best[stop] = (0.0, 0.0, 0.0)
        heapq.heappush(pq, (0.0, counter, stop))
        counter += 1
    while pq:
        minutes, _, u = heapq.heappop(pq)
        label = best.get(u)
        if label is None or minutes > label[0] + 1e-12:
            continue
        if u in dest:
            _, km, treated_km = label
            return km, minutes, (treated_km / km if km > 0 else 0.0)
        for v, seg_km, seg_min, treated in adj.get(u, ()):
            nxt = (minutes + seg_min, label[1] + seg_km,
                   label[2] + (seg_km if treated else 0.0))
            old = best.get(v)
            if old is not None and nxt[0] >= old[0] - 1e-12:
                continue
            best[v] = nxt
            counter += 1
            heapq.heappush(pq, (nxt[0], counter, v))
    return None


def _route_cycle(zones: list[dict], services: list[dict], stations: dict[str, dict],
                 values: dict, variant: str = "base") -> dict:
    """On-road / dedicated-lane cycle legs for one network variant (WebTAG A5.1).

    The do-minimum is on-road at ``cycle_speed_kmh * 0.85`` with the on-road
    effort weight.  The scheme uses dedicated ``mode: "cycle"`` services where
    they connect an O-D pair (segregated effort weight, ASL/cycle-gate junction
    relief), otherwise improved on-road links when cycle infrastructure exists.
    """
    speed = float(values.get("cycle_speed_kmh", 15.5))
    per_km = float(values.get("cycle_cost_per_km", 0.02))
    fixed = float(values.get("cycle_fixed_cost", 0.0))
    w_road = float(values.get("cycle_ivt_weight", 1.35))
    w_seg = float(values.get("cycle_ivt_weight_segregated", 0.95))
    junction = float(values.get("cycle_junction_penalty_min", 1.5))
    has_infra = any(sv.get("mode") == "cycle" for sv in services)
    adj = _cycle_infrastructure(services, stations) if has_infra else {}
    zone_stops: dict[str, list[str]] = defaultdict(list)
    for sid, st in stations.items():
        zone_stops[st.get("zone")].append(sid)
    out = {}
    for o in zones:
        for d in zones:
            if o["id"] == d["id"]:
                continue
            road_km = haversine_m(float(o["lon"]), float(o["lat"]),
                                  float(d["lon"]), float(d["lat"])) / 1000.0 \
                * CYCLE_ROUTE_FACTOR
            fare = fixed + per_km * road_km
            ivt = road_km / max(speed * 0.85, 1.0) * 60.0 + junction
            weight = w_road
            services_used: tuple = ()
            distance = road_km
            if variant == "scheme" and has_infra:
                path = _cycle_path(adj, zone_stops.get(o["id"], []),
                                   zone_stops.get(d["id"], []))
                if path is not None:
                    distance, minutes, treated = path
                    ivt = minutes + junction * (1.0 - 0.5 * treated)
                    weight = w_seg
                    fare = fixed + per_km * distance
                    services_used = ("cycle-infra",)
                else:
                    ivt = road_km / max(speed, 1.0) * 60.0 + junction * 0.8
            out[(o["id"], d["id"])] = Leg(
                mode="cycle", available=True, ivt_min=ivt, walk_min=0.0,
                wait_min=0.0, interchanges=0, fare=fare, distance_km=distance,
                services=services_used, ivt_weight=weight)
    return out


@dataclass
class TransportModel:
    """Leg costs and mode-choice model for one network variant."""

    zones: list[dict]
    stations: dict[str, dict]
    services: list[dict]
    network: object
    values: dict
    legs: dict[str, dict[str, dict[tuple[str, str], Leg]]] = field(default_factory=dict)
    _path_cache: dict = field(default_factory=dict, repr=False)
    _segment_cache: dict = field(default_factory=dict, repr=False)
    # None derives the switch from this variant's own services/targets; run_model
    # passes one scenario-wide flag so base and scheme always share the choice set.
    cycle_enabled: bool | None = None
    variant: str = "base"
    car_penalties: dict = field(default_factory=dict)
    # service id -> in-vehicle-time multiplier from crowding feedback
    crowding_multipliers: dict = field(default_factory=dict)

    def build(self) -> "TransportModel":
        enabled = self.cycle_enabled
        if enabled is None:
            enabled = (any(sv.get("mode") == "cycle" for sv in self.services)
                       or float((self.values.get("mode_targets") or {}).get("cycle", 0.0)
                                or 0.0) > 0.0)
        # Cycle legs do not depend on purpose: route once and share the dict.
        cycle_legs = (_route_cycle(self.zones, self.services, self.stations,
                                   self.values, self.variant) if enabled else {})
        for purpose in PURPOSES:
            vot = vot_gbp_per_hour(self.values, purpose)
            per_purpose: dict[str, dict[tuple[str, str], Leg]] = {}
            for mode in MODES:
                if mode == "car":
                    per_purpose[mode] = _route_car(self.zones, self.values,
                                                   self.car_penalties)
                elif mode == "cycle":
                    per_purpose[mode] = cycle_legs
                else:
                    per_purpose[mode] = _route_transit(self.services, self.stations, self.zones,
                                                       self.network, mode, self.values, vot)
            self.legs[purpose] = per_purpose
        return self

    # -- costs -----------------------------------------------------------
    def _crowding_factor(self, services) -> float:
        """Mean in-vehicle-time multiplier over a leg's boarded services."""
        if not self.crowding_multipliers or not services:
            return 1.0
        factors = [float(self.crowding_multipliers.get(sid, 1.0)) for sid in services]
        return sum(factors) / len(factors)

    def cost_matrix(self, purpose: str) -> dict[str, dict[tuple[str, str], float]]:
        v = vot_gbp_per_hour(self.values, purpose)
        legs = self.legs.get(purpose, {})
        out = {}
        for mode in MODES:
            rows = {}
            for key, leg in legs.get(mode, {}).items():
                factor = self._crowding_factor(leg.services)
                if factor == 1.0:
                    rows[key] = generalised_cost(leg, v, self.values)
                else:
                    adjusted = leg.as_dict()
                    adjusted["ivt_min"] = float(adjusted["ivt_min"]) * factor
                    rows[key] = generalised_cost(adjusted, v, self.values)
            out[mode] = rows
        return out

    def available_modes(self, purpose: str = "commute") -> list[str]:
        return [m for m in MODES if self.legs.get(purpose, {}).get(m)]

    def _service_segments(self) -> dict[str, list[tuple[str, str, float]]]:
        """Per-service consecutive-stop segments and lengths (km), computed once."""
        if "segments" not in self._segment_cache:
            coords = {sid: (float(st["lon"]), float(st["lat"]))
                      for sid, st in self.stations.items()}
            segments = {}
            for service in self.services:
                stops = service.get("stops", [])
                segments[service["id"]] = [
                    (a, b, haversine_m(*coords[a], *coords[b]) / 1000.0)
                    for a, b in zip(stops[:-1], stops[1:])
                    if a in coords and b in coords]
            self._segment_cache["segments"] = segments
        return self._segment_cache["segments"]

    # -- path size -------------------------------------------------------
    def path_links(self, purpose: str = "commute") -> dict[tuple[str, str], dict[str, dict]]:
        """Per OD pair, each available mode's link->length footprint.

        A link is a consecutive stop pair on a boarded service (for car, the
        OD itself), so modes sharing a corridor share links and their Path
        Size factors fall below one.
        """
        if purpose in self._path_cache:
            return self._path_cache[purpose]
        segments_by_service = self._service_segments()
        out: dict[tuple[str, str], dict[str, dict]] = {}
        for mode in MODES:
            for (o, d), leg in self.legs.get(purpose, {}).get(mode, {}).items():
                if not leg.available:
                    continue
                links: dict = {}
                if mode == "car":
                    links[("car", o, d)] = max(float(leg.distance_km), 1e-6)
                else:
                    for sid in leg.services:
                        for a, b, km in segments_by_service.get(sid, ()):
                            key = (a, b) if a <= b else (b, a)
                            links[key] = links.get(key, 0.0) + km
                if not links:
                    continue
                out.setdefault((o, d), {})[mode] = links
        self._path_cache[purpose] = out
        return out

    def path_size_extra(self, purpose: str = "commute", beta_ps: float = 1.0) -> np.ndarray:
        """(n*n, M) utility correction beta_ps*ln(PS_k), zero where unavailable."""
        zids = [z["id"] for z in self.zones]
        index = {z: i for i, z in enumerate(zids)}
        n = len(zids)
        extra = np.zeros((n * n, len(MODES)))
        for (o, d), paths in self.path_links(purpose).items():
            if o not in index or d not in index:
                continue
            ps = path_size_factors(paths)
            row = index[o] * n + index[d]
            for m, mode in enumerate(MODES):
                if mode in ps:
                    extra[row, m] = beta_ps * math.log(max(ps[mode], 1e-12))
        return extra

    def mean_path_size(self, purpose: str = "commute") -> dict[str, float]:
        """Average PS_k per mode over the OD pairs where the mode has links."""
        totals: dict[str, float] = {}
        counts: dict[str, int] = {}
        for paths in self.path_links(purpose).values():
            ps = path_size_factors(paths)
            for mode, value in ps.items():
                totals[mode] = totals.get(mode, 0.0) + value
                counts[mode] = counts.get(mode, 0) + 1
        return {m: round(totals[m] / counts[m], 4) if counts[m] else 1.0 for m in totals}


# ---------------------------------------------------------------------------
# Logit, calibration and incremental mode shift
# ---------------------------------------------------------------------------
def _stable_softmax(utilities: dict[str, float]) -> dict[str, float]:
    finite = {k: u for k, u in utilities.items() if math.isfinite(u)}
    if not finite:
        return {}
    m = max(finite.values())
    exps = {k: math.exp(u - m) for k, u in finite.items()}
    total = sum(exps.values())
    return {k: e / total for k, e in exps.items()}


def logit_shares(costs: dict[str, float], lam: float, asc: dict[str, float] | None = None,
                 extra_utility: dict[str, float] | None = None) -> dict[str, float]:
    """Multinomial logit shares: P_k = exp(-lam*c_k + ASC_k) / sum."""
    asc = asc or {}
    extra = extra_utility or {}
    utilities = {k: -lam * c + asc.get(k, 0.0) + extra.get(k, 0.0)
                 for k, c in costs.items() if math.isfinite(c)}
    return _stable_softmax(utilities)


def incremental_logit(p0: dict[str, float], c0: dict[str, float], c1: dict[str, float],
                      lam: float) -> dict[str, float]:
    """WebTAG M2.1 incremental logit: P1_k proportional to P0_k*exp(-lam*delta_c_k)."""
    terms = {}
    for k, p in p0.items():
        if p <= 0 or not math.isfinite(c0.get(k, INF)) or not math.isfinite(c1.get(k, INF)):
            continue
        terms[k] = p * math.exp(-lam * (c1[k] - c0[k]))
    total = sum(terms.values())
    if total <= 0:
        return dict(p0)
    return {k: v / total for k, v in terms.items()}


def composite_cost(mode_costs: dict[str, float], lam: float, beta: float | None = None) -> float:
    """Composite logsum impedance C_ij = -(1/beta)*ln(sum_k exp(-lambda*c_ijk)).

    ``beta`` defaults to ``lambda``, which makes C the standard logsum.
    """
    beta = lam if beta is None else beta
    finite = [c for c in mode_costs.values() if math.isfinite(c)]
    if not finite:
        return INF
    m = min(finite)
    s = sum(math.exp(-lam * (c - m)) for c in finite)
    return (lam * m - math.log(s)) / beta


def composite_cost_gamma(mode_costs: dict[str, float], lam: float, beta: float,
                         gamma: float = 1.0) -> float:
    """Generalised logsum impedance with a Tanner-type cost transformation.

    C = -(1/beta) * ln(sum_k exp(-lam * c_k**gamma)); ``gamma = 1`` recovers
    :func:`composite_cost`, ``gamma > 1`` penalises long/high-cost trips more
    (CIVE70120: Tanner deterrence inside the logsum).
    """
    finite = [c for c in mode_costs.values() if math.isfinite(c)]
    if not finite:
        return INF
    # shortcut: costs are floored at zero before the power transform so a
    # negative generalised cost cannot produce a complex value.
    transformed = [max(c, 0.0) ** gamma for c in finite]
    m = min(transformed)
    s = sum(math.exp(-lam * (t - m)) for t in transformed)
    return (lam * m - math.log(s)) / beta
# ---------------------------------------------------------------------------
# Path Size Logit (PSL) overlap correction
# ---------------------------------------------------------------------------
def path_size(link_lengths: dict, link_usage: dict) -> float:
    """Path Size factor PS_k = sum_{a in k} (l_a / L_k) / N_a.

    ``link_lengths`` maps each link on path k to its length ``l_a``;
    ``link_usage`` maps a link to ``N_a``, the number of alternatives in the
    choice set that use it.  A path with no shared links has PS = 1; a path
    fully duplicated by another alternative has PS = 0.5.
    """
    total = sum(float(v) for v in link_lengths.values())
    if total <= 0:
        return 1.0
    return sum((float(length) / total) / max(int(link_usage.get(link, 1)), 1)
               for link, length in link_lengths.items())


def path_size_factors(paths: dict[str, dict]) -> dict[str, float]:
    """PS_k for every alternative, with N_a counted across the choice set."""
    usage: dict = {}
    for links in paths.values():
        for link in links:
            usage[link] = usage.get(link, 0) + 1
    return {alt: path_size(links, usage) for alt, links in paths.items()}


def path_size_logit(costs: dict[str, float], paths: dict[str, dict], lam: float,
                    asc: dict[str, float] | None = None, beta_ps: float = 1.0) -> dict[str, float]:
    """MNL with the PSL correction: U_k = -lam*c_k + ASC_k + beta_ps*ln(PS_k).

    ``paths[k]`` is the link->length footprint of alternative k.  The ln(PS_k)
    term penalises alternatives that share links with their competitors,
    removing the IIA over-prediction for overlapping corridors.
    """
    asc = asc or {}
    ps = path_size_factors(paths)
    utilities = {}
    for k, c in costs.items():
        if not math.isfinite(c):
            continue
        utilities[k] = (-lam * c + asc.get(k, 0.0)
                        + beta_ps * math.log(max(ps.get(k, 1.0), 1e-12)))
    return _stable_softmax(utilities)
