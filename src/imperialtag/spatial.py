"""Spatial analysis: network walksheds, Hansen accessibility and equity audit.

Distances are network distances.  When an OpenStreetMap walk graph is cached by
the data pipeline it is used (points snapped to the nearest node); otherwise a
deterministic pedestrian network is built from the scenario's zones and stops
with a 1.3 network-detour factor, which is the standard London pedestrian
detour assumption for a fine-grained grid.
"""

from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

WALK_THRESHOLDS_M = (400, 800)
DETOUR_FACTOR = 1.3
_METRES_PER_DEGREE = 111320.0


def _ring_margin_m(ring: int, lat: float) -> float:
    """Conservative metres guaranteed covered by rings 0..ring around a cell."""
    per_deg = _METRES_PER_DEGREE * min(1.0, max(0.01, math.cos(math.radians(lat))))
    return ring * per_deg


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    r = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def project_km(lon: float, lat: float, lon0: float, lat0: float) -> tuple[float, float]:
    """Equirectangular projection to kilometres around an origin."""
    x = math.radians(lon - lon0) * 6371.0088 * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * 6371.0088
    return x, y


def dijkstra(adj: dict, sources: dict) -> tuple[dict, dict]:
    """Dijkstra with multiple sources. ``adj[u] = [(v, w), ...]``."""
    dist: dict = {}
    prev: dict = {}
    pq = []
    for node, d in sources.items():
        dist[node] = d
        heapq.heappush(pq, (d, node))
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, math.inf) + 1e-12:
            continue
        for v, w in adj.get(u, ()):
            nd = d + w
            if nd < dist.get(v, math.inf) - 1e-12:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
    return dist, prev


@dataclass
class WalkNetwork:
    """Pedestrian network over scenario zones and stations."""

    coords: dict[str, tuple[float, float]]
    adj: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    source: str = "synthetic"
    _cache: dict[str, dict[str, float]] = field(default_factory=dict, repr=False)

    @classmethod
    def from_scenario(cls, scenario: dict, osm_graph=None) -> "WalkNetwork":
        coords = {z["id"]: (float(z["lon"]), float(z["lat"])) for z in scenario["zones"]}
        coords.update({s["id"]: (float(s["lon"]), float(s["lat"])) for s in scenario["stations"]})
        if osm_graph is not None and osm_graph.number_of_nodes() > 0:
            try:
                return cls._from_osm(coords, osm_graph)
            except Exception:
                pass
        adj: dict[str, list[tuple[str, float]]] = {n: [] for n in coords}
        ids = list(coords)
        for i, a in enumerate(ids):
            ax, ay = coords[a]
            for b in ids[i + 1:]:
                bx, by = coords[b]
                d = haversine_m(ax, ay, bx, by) * DETOUR_FACTOR
                if d <= 3000:
                    adj[a].append((b, d))
                    adj[b].append((a, d))
        return cls(coords=coords, adj=adj, source="synthetic")

    @classmethod
    def _from_osm(cls, coords: dict[str, tuple[float, float]], graph) -> "WalkNetwork":
        import networkx as nx

        und = graph.to_undirected()
        snap = {}
        for name, (lon, lat) in coords.items():
            best = min(und.nodes, key=lambda n: (float(und.nodes[n].get("x", 0)) - lon) ** 2
                       + (float(und.nodes[n].get("y", 0)) - lat) ** 2)
            bx, by = float(und.nodes[best].get("x", 0)), float(und.nodes[best].get("y", 0))
            if haversine_m(lon, lat, bx, by) > 1500:
                raise ValueError(f"OSM graph does not cover {name}")
            snap[name] = str(best)
        # One Dijkstra per snapped point over the OSM graph, then keep only the
        # distances between our points of interest.
        dists = {}
        for name, node in snap.items():
            lengths = nx.single_source_dijkstra_path_length(und, node, weight="length", cutoff=3000)
            dists[name] = lengths
        adj = {n: [] for n in coords}
        ids = list(coords)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                d = dists[a].get(snap[b], math.inf)
                if d < math.inf:
                    adj[a].append((b, d))
                    adj[b].append((a, d))
        return cls(coords=coords, adj=adj, source="osm")

    def distances_from(self, node: str) -> dict[str, float]:
        if node not in self._cache:
            self._cache[node] = dijkstra(self.adj, {node: 0.0})[0]
        return self._cache[node]

    def distance(self, a: str, b: str) -> float:
        if a == b:
            return 0.0
        return self.distances_from(a).get(b, math.inf)


def walksheds(network: WalkNetwork, stations: Iterable[str], zones: dict[str, dict],
              thresholds: tuple[int, ...] = WALK_THRESHOLDS_M) -> dict[str, dict[int, dict]]:
    """For each stop: population and zone ids reachable within each network threshold."""
    out: dict[str, dict[int, dict]] = {}
    for stop in stations:
        dist = network.distances_from(stop)
        entry: dict[int, dict] = {}
        for t in thresholds:
            zones_in = [zid for zid in zones if dist.get(zid, math.inf) <= t]
            entry[t] = {
                "zones": sorted(zones_in),
                "population": sum(float(zones[z]["population"]) for z in zones_in),
                "employment": sum(float(zones[z]["employment"]) for z in zones_in),
            }
        out[stop] = entry
    return out


def hansen_accessibility(origin_ids: list[str], dest_ids: list[str], costs: dict[tuple[str, str], float],
                         employment: dict[str, float], beta: float) -> dict[str, float]:
    """Hansen accessibility A_i = sum_j E_j * exp(-beta * c_ij)."""
    out = {}
    for i in origin_ids:
        total = 0.0
        for j in dest_ids:
            c = costs.get((i, j), math.inf)
            if math.isfinite(c):
                total += float(employment.get(j, 0.0)) * math.exp(-beta * c)
        out[i] = total
    return out


def _od_values(origin_ids: list[str], dest_ids: list[str], values, default: float = math.inf) -> np.ndarray:
    """(n_origins, n_dests) matrix from a {(i, j): value} mapping or a 2-D array."""
    arr = np.full((len(origin_ids), len(dest_ids)), default, dtype=float)
    if isinstance(values, dict):
        row = {i: a for a, i in enumerate(origin_ids)}
        col = {j: b for b, j in enumerate(dest_ids)}
        for (i, j), v in values.items():
            a, b = row.get(i), col.get(j)
            if a is not None and b is not None:
                arr[a, b] = float(v)
        return arr
    src = np.asarray(values, dtype=float)
    if src.shape != arr.shape:
        raise ValueError(f"expected a ({len(origin_ids)}, {len(dest_ids)}) matrix, got {src.shape}")
    return src.copy()


def log_sum_accessibility(origin_ids: list[str], dest_ids: list[str], utility, theta: float,
                          beta: float | None = None) -> dict[str, float]:
    """Log-sum accessibility A_i = (1/beta) * ln(sum_j exp(theta * U_ij)) (15-minute-city style)."""
    beta = theta if beta is None else beta
    if beta == 0:
        raise ValueError("beta must be non-zero")
    u = _od_values(origin_ids, dest_ids, utility, default=-math.inf)
    usable = np.isfinite(u)
    scaled = np.where(usable, u, 0.0) * theta
    scaled[~usable] = -np.inf
    peak = scaled.max(axis=1) if scaled.size else np.full(len(origin_ids), -np.inf)
    safe_peak = np.where(np.isfinite(peak), peak, 0.0)
    mass = np.exp(scaled - safe_peak[:, None]).sum(axis=1)
    with np.errstate(divide="ignore"):
        value = (safe_peak + np.log(mass)) / beta
    value[~np.isfinite(peak)] = -math.inf
    return {i: float(value[a]) for a, i in enumerate(origin_ids)}


def cumulative_opportunity(origin_ids: list[str], dest_ids: list[str], costs, opportunities,
                           threshold_min: float = 30.0,
                           boundary_epsilon: float = 0.5) -> dict:
    """Cumulative-opportunity accessibility within a threshold, flagging its discontinuity."""
    cost = _od_values(origin_ids, dest_ids, costs)
    if isinstance(opportunities, dict):
        opp = np.array([float(opportunities.get(j, 0.0)) for j in dest_ids], dtype=float)
    else:
        opp = np.asarray(opportunities, dtype=float).reshape(-1)
        if opp.size != len(dest_ids):
            raise ValueError("opportunities must have one value per destination")
    reachable = np.isfinite(cost) & (cost <= threshold_min)
    access = (reachable * opp[None, :]).sum(axis=1)
    boundary = int(np.sum(np.isfinite(cost) & (np.abs(cost - threshold_min) <= boundary_epsilon)))
    flag = boundary > 0
    note = (f"{boundary} OD pair(s) within +/-{boundary_epsilon:g} min of the "
            f"{threshold_min:g}-min threshold: opportunity counts jump discontinuously "
            f"at the boundary." if flag else
            f"No OD pairs within +/-{boundary_epsilon:g} min of the {threshold_min:g}-min threshold.")
    return {
        "access": {i: float(access[a]) for a, i in enumerate(origin_ids)},
        "threshold_min": threshold_min,
        "boundary_pairs": boundary,
        "discontinuity_flag": flag,
        "note": note,
    }


def composite_cost(mode_costs: dict[str, float], lam: float) -> float:
    """Logsum composite cost over available modes (infinite modes dropped)."""
    finite = [c for c in mode_costs.values() if math.isfinite(c)]
    if not finite:
        return math.inf
    m = min(finite)
    # numerically stable: -(1/lam) * ln(sum exp(-lam*(c-m))) + m
    s = sum(math.exp(-lam * (c - m)) for c in finite)
    return m - math.log(s) / lam


def equity_severance_audit(zones: list[dict], access_base: dict[str, float],
                           access_scheme: dict[str, float], loss_threshold: float = 0.05) -> list[dict]:
    """Flag deprived or car-free zones that lose stop access.

    Access is frequency-weighted: sum_s f_s * exp(-dist_s / 400m).
    """
    flags = []
    for z in zones:
        zid = z["id"]
        a0 = access_base.get(zid, 0.0)
        a1 = access_scheme.get(zid, 0.0)
        if a0 <= 0:
            change = 0.0 if a1 <= 0 else 1.0
        else:
            change = (a1 - a0) / a0
        vulnerable = int(z.get("imd_decile", 10)) <= 3 or float(z.get("car_ownership", 1)) < 0.30
        if vulnerable and change < -loss_threshold:
            severity = "major" if change < -0.20 else "moderate"
            flags.append({
                "zone": zid, "name": z["name"], "imd_decile": int(z.get("imd_decile", 10)),
                "car_ownership": float(z.get("car_ownership", 0)),
                "access_base": round(a0, 4), "access_scheme": round(a1, 4),
                "change_pct": round(100 * change, 2), "severity": severity,
                "reason": "deprived" if int(z.get("imd_decile", 10)) <= 3 else "car-free",
            })
    flags.sort(key=lambda f: f["change_pct"])
    return flags


def stop_access_scores(station_ids: Iterable[str], services: list[dict], network: WalkNetwork,
                       zones: dict[str, dict], decay_m: float = 400.0) -> dict[str, float]:
    """Zonal frequency-weighted stop access used by the severance audit."""
    freq: dict[str, float] = {s: 0.0 for s in station_ids}
    for sv in services:
        f = 60.0 / max(float(sv["headway_min"]), 0.1)
        for stop in sv["stops"]:
            if stop in freq:
                freq[stop] += f
    access = {}
    for zid in zones:
        score = 0.0
        for stop, f in freq.items():
            if f <= 0:
                continue
            d = network.distance(zid, stop)
            if math.isfinite(d):
                score += f * math.exp(-d / decay_m)
        access[zid] = score
    return access


class NearestIndex:
    """Grid-bucket nearest-neighbour index over lon/lat points.

    Points are bucketed into integer degree cells, so a query only scans the
    cells around it (expanding a ring at a time until one holds a hit) instead
    of every point.  ``items`` are the original dicts or ``(id, lon, lat)``
    tuples; ``nearest`` returns the item plus its great-circle distance.
    """

    def __init__(self, items: Iterable):
        self._cells: dict[tuple[int, int], list[tuple[float, float, object]]] = {}
        self._items: list = []
        for item in items:
            if isinstance(item, dict):
                lon, lat = float(item["lon"]), float(item["lat"])
            else:
                _, lon, lat = item[0], float(item[1]), float(item[2])
            self._items.append(item)
            cell = (math.floor(lon), math.floor(lat))
            self._cells.setdefault(cell, []).append((lon, lat, item))

    def __len__(self) -> int:
        return len(self._items)

    def _rings(self, lon: float, lat: float):
        """Yield (ring, candidates) with every cell of the ring already scanned."""
        cx, cy = math.floor(lon), math.floor(lat)
        seen: set[tuple[int, int]] = set()
        ring = 0
        while seen or ring == 0:
            candidates = []
            for dx in range(-ring, ring + 1):
                for dy in range(-ring, ring + 1):
                    if max(abs(dx), abs(dy)) != ring:
                        continue
                    cell = (cx + dx, cy + dy)
                    if cell in seen or cell not in self._cells:
                        continue
                    candidates.extend(self._cells[cell])
            seen.update((cx + dx, cy + dy) for dx in range(-ring, ring + 1)
                        for dy in range(-ring, ring + 1) if max(abs(dx), abs(dy)) == ring)
            yield ring, candidates
            if ring > 180:
                return
            ring += 1

    def nearest(self, lon: float, lat: float):
        """(item, distance_m) of the closest point, or (None, inf) when empty."""
        best = None
        best_d = math.inf
        for ring, candidates in self._rings(lon, lat):
            for plon, plat, item in candidates:
                d = haversine_m(lon, lat, plon, plat)
                if d < best_d:
                    best, best_d = item, d
            # One more ring guarantees correctness: a closer point can only sit
            # within the current best distance, whose cells have been scanned.
            margin_m = _ring_margin_m(ring, lat)
            if best is not None and best_d <= margin_m:
                break
        return best, best_d

    def nearest_k(self, lon: float, lat: float, k: int = 5) -> list[tuple[object, float]]:
        """The k closest (item, distance_m) pairs, nearest first."""
        heap: list[tuple[float, int, object]] = []
        counter = 0
        for ring, candidates in self._rings(lon, lat):
            for plon, plat, item in candidates:
                counter += 1
                d = haversine_m(lon, lat, plon, plat)
                heapq.heappush(heap, (-d, counter, item))
                if len(heap) > k:
                    heapq.heappop(heap)
            if len(heap) == k:
                # Same margin argument as nearest(): one extra ring is enough.
                if -heap[0][0] <= _ring_margin_m(ring, lat):
                    break
        return [(item, -neg) for neg, _, item in sorted(heap, reverse=True)]

