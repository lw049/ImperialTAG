"""Traffic assignment: User Equilibrium (Beckmann MP1) and System Optimal (MP2).

CIVE70120: on a congested network the equilibrium link flows solve Beckmann's
mathematical programme

    MP1  min Z(v) = sum_a int_0^{v_a} t_a(w) dw   s.t. v = P h, h >= 0, OD demands met

while the system-optimal flow minimises total travel time
``sum_a v_a t_a(v_a)`` (MP2).  Both are solved with Frank-Wolfe: an
all-or-nothing (AON) direction on travel times (UE) or marginal costs (SO),
followed by an exact 1-D bisection line search on the convex objective.
The Price of Anarchy compares the two.

Gap definitions (contract):
    UE: (TSTT - SPTT) / TSTT, SPTT from AON on current times.
    SO: (mc . v - mc . y) / (mc . v), y the AON load on marginal cost.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

import numpy as np


@dataclass
class Link:
    id: str
    tail: str
    head: str
    t0: float          # free-flow time (min)
    capacity: float    # veh/h
    alpha: float = 0.15
    gamma: float = 4.0


def bpr_time(flow, t0, capacity, alpha=0.15, gamma=4.0) -> np.ndarray:
    """BPR travel time t_a(v) = t0 * (1 + alpha * (v/C)**gamma) (CIVE70120 volume-delay function)."""
    v = np.asarray(flow, dtype=float)
    cap = np.asarray(capacity, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.divide(v, cap, out=np.zeros_like(v), where=cap > 0)
    return np.asarray(t0, dtype=float) * (1.0 + alpha * ratio ** gamma)


def bpr_marginal_time(flow, t0, capacity, alpha=0.15, gamma=4.0) -> np.ndarray:
    """Marginal cost t_a(v) + v * t_a'(v) for the System Optimal problem (MP2)."""
    v = np.asarray(flow, dtype=float)
    cap = np.asarray(capacity, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.divide(v, cap, out=np.zeros_like(v), where=cap > 0)
    return np.asarray(t0, dtype=float) * (1.0 + alpha * (1.0 + gamma) * ratio ** gamma)


def path_link_incidence(paths: list[list[str]], link_ids: list[str]) -> np.ndarray:
    """(n_links, n_paths) 0/1 matrix from link-id paths (CIVE70120 path incidence)."""
    index = {lid: i for i, lid in enumerate(link_ids)}
    inc = np.zeros((len(link_ids), len(paths)))
    for p, path in enumerate(paths):
        for lid in path:
            if lid not in index:
                raise ValueError(f"path uses unknown link id {lid!r}")
            inc[index[lid], p] = 1.0
    return inc


def network_load(path_incidence: np.ndarray, path_flows: np.ndarray) -> np.ndarray:
    """Link flows v_a = sum_p p_ap * h_p (CIVE70120 network loading)."""
    return np.asarray(path_incidence, dtype=float) @ np.asarray(path_flows, dtype=float)


def shortest_path(links: list[Link], origin: str, destination: str,
                  times=None) -> list[str] | None:
    """Dijkstra link-id path from origin to destination (free-flow times unless ``times`` is given)."""
    if origin == destination:
        return []
    if times is None:
        cost = {link.id: float(link.t0) for link in links}
    elif isinstance(times, dict):
        cost = {link.id: float(times.get(link.id, link.t0)) for link in links}
    else:
        arr = np.asarray(times, dtype=float).ravel()
        if arr.size != len(links):
            raise ValueError("times must be a dict of link times or one value per link")
        cost = {link.id: float(arr[i]) for i, link in enumerate(links)}
    adj: dict[str, list[tuple[str, str]]] = {}
    for link in links:
        adj.setdefault(link.tail, []).append((link.head, link.id))
    dist = {origin: 0.0}
    prev: dict[str, tuple[str, str]] = {}
    pq: list[tuple[float, str]] = [(0.0, origin)]
    settled: set[str] = set()
    while pq:
        d, node = heapq.heappop(pq)
        if node in settled:
            continue
        settled.add(node)
        if node == destination:
            break
        for head, lid in adj.get(node, []):
            nd = d + cost[lid]
            if nd < dist.get(head, math.inf) - 1e-12:
                dist[head] = nd
                prev[head] = (node, lid)
                heapq.heappush(pq, (nd, head))
    if destination not in settled:
        return None
    path: list[str] = []
    node = destination
    while node != origin:
        node, lid = prev[node]
        path.append(lid)
    return path[::-1]


def _aon_path_flows(P: np.ndarray, od: np.ndarray, group: int,
                    times: np.ndarray) -> np.ndarray:
    """All-or-nothing path flows: each OD sends all demand to its fastest path."""
    h = np.zeros(P.shape[1])
    if od.size == 0 or group <= 0:
        return h
    path_times = P.T @ times
    best = np.argmin(path_times.reshape(od.size, group), axis=1)
    h[np.arange(od.size) * group + best] = od
    return h


def _path_shares(path_flows: np.ndarray, n_od: int, group: int) -> np.ndarray:
    """Normalise path flows to per-OD shares (each OD row sums to one)."""
    h = np.asarray(path_flows, dtype=float)
    if h.size == 0 or n_od <= 0 or group <= 0:
        return np.zeros_like(h)
    rows = h.reshape(n_od, group)
    totals = rows.sum(axis=1, keepdims=True)
    return np.divide(rows, totals, out=np.zeros_like(rows), where=totals > 0).ravel()


def _beckmann_value(v: np.ndarray, t0: np.ndarray, capacity: np.ndarray,
                    alpha: np.ndarray, gamma: np.ndarray) -> float:
    """Beckmann integral sum_a int_0^{v_a} t_a(w) dw (CIVE70120 MP1 objective)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.divide(v, capacity, out=np.zeros_like(v), where=capacity > 0)
    return float(np.sum(t0 * (v + alpha / (gamma + 1.0) * ratio ** gamma * v)))


def _bisection_line_search(v: np.ndarray, delta: np.ndarray, t0: np.ndarray,
                           capacity: np.ndarray, alpha: np.ndarray,
                           gamma: np.ndarray, objective: str,
                           steps: int = 50) -> float:
    """Bisect d/ds Z(v + s*delta) on s in [0, 1] (CIVE70120 Frank-Wolfe step)."""
    def derivative(s: float) -> float:
        u = v + s * delta
        if objective == "ue":
            return float(bpr_time(u, t0, capacity, alpha, gamma) @ delta)
        return float(bpr_marginal_time(u, t0, capacity, alpha, gamma) @ delta)

    if derivative(0.0) >= 0.0:
        return 0.0
    if derivative(1.0) <= 0.0:
        return 1.0
    lo, hi = 0.0, 1.0
    for _ in range(steps):
        mid = 0.5 * (lo + hi)
        if derivative(mid) > 0.0:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


def frank_wolfe(links: list[Link], paths: list[list[str]], od_flows,
                objective: str = "ue", max_iter: int = 200,
                tol: float = 1e-6) -> dict:
    """Beckmann MP1 User Equilibrium ('ue') or MP2 System Optimal ('so') by Frank-Wolfe.

    ``paths`` must be grouped by OD pair (all paths of OD 0, then OD 1, ...) when
    ``od_flows`` holds one demand per OD; one entry per path is also accepted
    (each path is then its own commodity).

    Besides the link solution the result carries teaching traces:
    ``path_flows`` - the convex combination of all-or-nothing path loadings
    that reproduces ``link_flows`` (``P @ path_flows == link_flows``);
    ``path_shares`` - those flows normalised within each OD; and
    ``convergence`` - one ``{"iteration", "gap", "objective_value"}`` row per
    iteration, where the gap is measured on the AON direction at the current
    flows (the returned ``gap`` is re-evaluated on the returned flows).
    """
    if objective not in ("ue", "so"):
        raise ValueError("objective must be 'ue' or 'so'")
    link_ids = [link.id for link in links]
    P = path_link_incidence(paths, link_ids)
    t0 = np.array([link.t0 for link in links], dtype=float)
    cap = np.array([link.capacity for link in links], dtype=float)
    alpha = np.array([link.alpha for link in links], dtype=float)
    gamma = np.array([link.gamma for link in links], dtype=float)
    od = np.asarray(od_flows, dtype=float).ravel()
    n_paths = P.shape[1]
    if od.size == n_paths:
        group = 1
    elif od.size > 0 and n_paths % od.size == 0:
        group = n_paths // od.size
    else:
        raise ValueError("od_flows must have one entry per path or divide the path set")

    v = np.zeros(len(links))
    h = np.zeros(n_paths)
    if n_paths and od.size:
        # shortcut: fixed path set (no column generation); adequate while the
        # OD path set comes from build_od_network.
        h = _aon_path_flows(P, od, group, bpr_time(v, t0, cap, alpha, gamma))
        v = network_load(P, h)

    def gap_of(t: np.ndarray, mc: np.ndarray, y: np.ndarray) -> float:
        if objective == "ue":
            tstt = float(v @ t)
            sptt = float(y @ t)
            return (tstt - sptt) / tstt if tstt > 0 else 0.0
        mc_v = float(mc @ v)
        mc_y = float(mc @ y)
        return (mc_v - mc_y) / mc_v if mc_v > 0 else 0.0

    it = 0
    converged = False
    gap = math.inf
    gap_history: list[float] = []
    convergence: list[dict] = []
    while it < max_iter:
        it += 1
        t = bpr_time(v, t0, cap, alpha, gamma)
        mc = bpr_marginal_time(v, t0, cap, alpha, gamma)
        direction = _aon_path_flows(P, od, group, mc if objective == "so" else t)
        y = network_load(P, direction)
        gap = gap_of(t, mc, y)
        gap_history.append(float(gap))
        convergence.append({
            "iteration": it, "gap": float(gap),
            "objective_value": float(_beckmann_value(v, t0, cap, alpha, gamma)
                                     if objective == "ue" else float(v @ t))})
        if gap < tol:
            converged = True
            break
        delta = y - v
        s = _bisection_line_search(v, delta, t0, cap, alpha, gamma, objective)
        v = v + s * delta
        # Keep the path decomposition consistent with the link flows.
        h = h + s * (direction - h)

    # Report the gap of the returned flows, not of the pre-update iterate.
    t = bpr_time(v, t0, cap, alpha, gamma)
    mc = bpr_marginal_time(v, t0, cap, alpha, gamma)
    y = network_load(P, _aon_path_flows(P, od, group, mc if objective == "so" else t))
    gap = gap_of(t, mc, y)
    if gap_history:
        gap_history.append(float(gap))
    total_time = float(v @ t)
    objective_value = (_beckmann_value(v, t0, cap, alpha, gamma)
                       if objective == "ue" else total_time)
    return {"objective": objective, "link_flows": v, "link_times": t,
            "total_time": total_time, "total_cost": total_time,
            "iterations": it, "gap": float(gap), "converged": bool(converged),
            "objective_value": objective_value, "gap_history": gap_history,

            "path_flows": h, "path_shares": _path_shares(h, od.size, group),
            "convergence": convergence}


def relative_gap(link_flows, link_times, od_path_costs) -> float:
    """Relative UE gap (TSTT - SPTT) / TSTT; od_path_costs maps an OD pair to (demand, least path cost)."""
    v = np.asarray(link_flows, dtype=float)
    t = np.asarray(link_times, dtype=float)
    tstt = float(v @ t)
    if tstt <= 0:
        return 0.0
    sptt = sum(float(q) * float(c) for q, c in od_path_costs.values())
    return (tstt - sptt) / tstt


def _path_cost(path: list[str], times: dict[str, float]) -> float:
    """Sum of link times along a link-id path."""
    return float(sum(times[lid] for lid in path))


def _k_shortest_paths(links: list[Link], origin: str, destination: str,
                      k: int) -> list[list[str]]:
    """Distinct paths by repeated Dijkstra with a growing penalty on already-used links."""
    paths: list[list[str]] = []
    penalty: dict[str, float] = {}
    for _ in range(max(1, int(k))):
        times = {link.id: link.t0 * penalty.get(link.id, 1.0) for link in links}
        path = shortest_path(links, origin, destination, times)
        if path is None or path in paths:
            break
        paths.append(path)
        for lid in path:
            penalty[lid] = penalty.get(lid, 1.0) * 2.0
    return paths


def _flatten_groups(groups: list[list[list[str]]]) -> list[list[str]]:
    """Flatten OD path groups, padding each with its first path to equal size for Frank-Wolfe."""
    size = max(len(group) for group in groups)
    return [p for group in groups for p in group + [group[0]] * (size - len(group))]


def column_generation(links: list[Link], od_pairs, od_flows,
                      k: int = 2, max_iter: int = 20, tol: float = 1e-4) -> dict:
    """Frank-Wolfe UE with path column generation from k shortest paths per OD pair."""
    flows = np.asarray(od_flows, dtype=float).ravel()
    pairs = [tuple(pair) for pair in od_pairs]
    if len(pairs) != flows.size:
        raise ValueError("od_pairs and od_flows must have the same length")
    groups: list[list[list[str]]] = []
    used_pairs: list[tuple[str, str]] = []
    used_flows: list[float] = []
    for (origin, destination), q in zip(pairs, flows):
        if q <= 0 or origin == destination:
            continue
        init = _k_shortest_paths(links, origin, destination, k)
        if not init:
            continue  # unreachable OD pairs carry no assignable demand
        groups.append(init)
        used_pairs.append((origin, destination))
        used_flows.append(float(q))

    t0 = np.array([link.t0 for link in links], dtype=float)
    capacity = np.array([link.capacity for link in links], dtype=float)
    alpha = np.array([link.alpha for link in links], dtype=float)
    gamma = np.array([link.gamma for link in links], dtype=float)
    v = np.zeros(len(links))
    t = bpr_time(v, t0, capacity, alpha, gamma)
    gap_history: list[float] = []
    added_paths: list[list[str]] = []
    iterations = 0
    gap = 0.0
    converged = not groups
    while groups and iterations < max_iter:
        iterations += 1
        ue = frank_wolfe(links, _flatten_groups(groups), used_flows,
                         objective="ue", max_iter=200, tol=1e-6)
        v = np.asarray(ue["link_flows"], dtype=float)
        t = np.asarray(ue["link_times"], dtype=float)
        times = {link.id: float(t[i]) for i, link in enumerate(links)}
        shortest: dict[tuple[str, str], tuple[float, float]] = {}
        grew = False
        for i, (origin, destination) in enumerate(used_pairs):
            path = shortest_path(links, origin, destination, times)
            if path is None:
                continue
            cost = _path_cost(path, times)
            best = min(_path_cost(p, times) for p in groups[i])
            shortest[used_pairs[i]] = (used_flows[i], cost)
            if best > 0 and (best - cost) / best > tol and path not in groups[i]:
                groups[i].append(path)
                added_paths.append(path)
                grew = True
        gap = relative_gap(v, t, shortest)
        gap_history.append(gap)
        if gap <= tol:
            converged = True
            break
        if not grew:
            break

    path_od = [i for i, group in enumerate(groups) for _ in group]
    return {"paths": [p for group in groups for p in group],
            "path_od": path_od,
            "od_pairs": used_pairs,
            "od_flows": np.asarray(used_flows, dtype=float),
            "link_flows": v, "link_times": t,
            "total_time": float(v @ t),
            "iterations": iterations, "gap": float(gap),
            "converged": bool(converged),
            "added_paths": added_paths, "gap_history": gap_history}


def _logit_path_flows(P: np.ndarray, od: np.ndarray, group: int,
                      times: np.ndarray, theta: float) -> np.ndarray:
    """Stochastic loading: each OD spreads demand over paths by logit.

    P(path) proportional to exp(-theta * path_time), so unlike
    :func:`_aon_path_flows` every feasible path carries some flow.  Rows with
    no feasible path keep zero demand.
    """
    h = np.zeros(P.shape[1])
    if od.size == 0 or group <= 0 or not math.isfinite(theta) or theta <= 0:
        return h
    path_times = (P.T @ times).reshape(od.size, group)
    with np.errstate(invalid="ignore"):
        z = np.where(np.isfinite(path_times), -theta * path_times, -np.inf)
    top = np.max(z, axis=1, keepdims=True)
    top = np.where(np.isfinite(top), top, 0.0)
    weights = np.exp(z - top)
    totals = weights.sum(axis=1, keepdims=True)
    weights = np.divide(weights, totals, out=np.zeros_like(weights), where=totals > 0)
    return (weights * od[:, None]).ravel()


def _expected_min_cost(P: np.ndarray, od: np.ndarray, group: int,
                       times: np.ndarray, theta: float) -> np.ndarray:
    """Expected minimum perceived path cost per OD: logit log-sum in cost units."""
    path_times = (P.T @ times).reshape(od.size, group)
    out = np.zeros(od.size)
    for i in range(od.size):
        costs = path_times[i][np.isfinite(path_times[i])]
        if costs.size == 0:
            continue
        low = float(costs.min())
        out[i] = low - math.log(float(np.sum(np.exp(-theta * (costs - low))))) / theta
    return out


def stochastic_user_equilibrium(links: list[Link], paths: list[list[str]], od_flows,
                                theta: float = 1.0, max_iter: int = 1000,
                                tol: float = 1e-4) -> dict:
    """Logit Stochastic User Equilibrium by the method of successive averages.

    Path choice is multinomial logit with scale ``theta`` (larger = closer to
    deterministic user equilibrium; smaller = more dispersion).  The reported
    ``gap`` is the relative fixed-point error of the logit loading,
    ``sum_a |y_a - v_a| / sum_a v_a``, which tends to zero at the SUE solution;
    ``expected_min_cost`` reports the log-sum expected minimum perceived cost.
    """
    link_ids = [link.id for link in links]
    P = path_link_incidence(paths, link_ids)
    t0 = np.array([link.t0 for link in links], dtype=float)
    cap = np.array([link.capacity for link in links], dtype=float)
    alpha = np.array([link.alpha for link in links], dtype=float)
    gamma = np.array([link.gamma for link in links], dtype=float)
    od = np.asarray(od_flows, dtype=float).ravel()
    n_paths = P.shape[1]
    if od.size == n_paths:
        group = 1
    elif od.size > 0 and n_paths % od.size == 0:
        group = n_paths // od.size
    else:
        raise ValueError("od_flows must have one entry per path or divide the path set")
    if not math.isfinite(theta) or theta <= 0:
        raise ValueError("theta must be positive")

    v = np.zeros(len(links))
    if n_paths and od.size:
        v = network_load(P, _logit_path_flows(
            P, od, group, bpr_time(v, t0, cap, alpha, gamma), theta))

    def gap_of(t: np.ndarray) -> float:
        """Relative fixed-point error of the logit loading at current costs."""
        y = network_load(P, _logit_path_flows(P, od, group, t, theta))
        total = float(v.sum())
        return float(np.abs(y - v).sum() / total) if total > 0 else 0.0

    it = 0
    converged = False
    for it in range(1, max_iter + 1):
        t = bpr_time(v, t0, cap, alpha, gamma)
        y = network_load(P, _logit_path_flows(P, od, group, t, theta))
        if gap_of(t) < tol:
            converged = True
            break
        v = v + (y - v) / (it + 1)

    t = bpr_time(v, t0, cap, alpha, gamma)
    sptt = float(np.dot(od, _expected_min_cost(P, od, group, t, theta)))
    tstt = float(v @ t)
    return {"objective": "sue", "theta": float(theta), "link_flows": v,
            "link_times": t, "total_time": tstt, "total_cost": tstt,
            "expected_min_cost": sptt, "iterations": it,
            "gap": float(gap_of(t)), "converged": bool(converged),
            "objective_value": sptt}


# ---------------------------------------------------------------------------
# Multi-class assignment: every class shares the BPR link times of the total
# flow but values time at its own rate, so its perceived path cost is
# sum_a t_a(v) * vot_c.  Method of successive averages with Blum's 1/k step.
# ---------------------------------------------------------------------------
def _class_path_group(n_paths: int, od: np.ndarray) -> int:
    """Paths per OD pair for one class's demand vector (the frank_wolfe convention)."""
    if od.size == n_paths:
        return 1
    if od.size > 0 and n_paths % od.size == 0:
        return n_paths // od.size
    raise ValueError("od_flows must have one entry per path or divide the path set")


def multi_class_msa(links: list[Link], paths: list[list[str]],
                    od_flows_by_class: dict[str, list[float] | np.ndarray],
                    value_of_time_by_class: dict[str, float] | None = None,
                    max_iter: int = 500, tol: float = 1e-4) -> dict:
    """Multi-class user equilibrium by MSA: shared BPR times, class-specific value of time."""
    link_ids = [link.id for link in links]
    P = path_link_incidence(paths, link_ids)
    t0 = np.array([link.t0 for link in links], dtype=float)
    cap = np.array([link.capacity for link in links], dtype=float)
    alpha = np.array([link.alpha for link in links], dtype=float)
    gamma = np.array([link.gamma for link in links], dtype=float)
    votes = value_of_time_by_class or {}
    names = list(od_flows_by_class)
    vot: dict[str, float] = {}
    od: dict[str, np.ndarray] = {}
    group: dict[str, int] = {}
    for name in names:
        w = float(votes.get(name, 1.0))
        if not math.isfinite(w) or w <= 0:
            raise ValueError(f"value of time for class {name!r} must be positive")
        vot[name] = w
        od[name] = np.asarray(od_flows_by_class[name], dtype=float).ravel()
        group[name] = _class_path_group(P.shape[1], od[name])

    n_links = len(links)
    class_flows = {name: np.zeros(n_links) for name in names}
    v = np.zeros(n_links)
    t = bpr_time(v, t0, cap, alpha, gamma)
    for name in names:
        if od[name].size and od[name].sum() > 0:
            class_flows[name] = network_load(
                P, _aon_path_flows(P, od[name], group[name], t * vot[name]))
            v = v + class_flows[name]

    def aon_gaps(times: np.ndarray) -> tuple[dict[str, np.ndarray], dict[str, float]]:
        """All-or-nothing loads and relative gaps per class at the given link times."""
        loads: dict[str, np.ndarray] = {}
        gaps: dict[str, float] = {}
        for name in names:
            if od[name].size == 0 or od[name].sum() <= 0:
                loads[name] = np.zeros(n_links)
                gaps[name] = 0.0
                continue
            cost = times * vot[name]
            y = network_load(P, _aon_path_flows(P, od[name], group[name], cost))
            loaded = float(class_flows[name] @ cost)
            shortest = float(y @ cost)
            loads[name] = y
            gaps[name] = (loaded - shortest) / loaded if loaded > 0 else 0.0
        return loads, gaps

    it = 0
    converged = False
    while it < max_iter:
        it += 1
        t = bpr_time(v, t0, cap, alpha, gamma)
        loads, gaps = aon_gaps(t)
        if max(gaps.values(), default=0.0) < tol:
            converged = True
            break
        for name in names:
            class_flows[name] = class_flows[name] + (loads[name] - class_flows[name]) / it
        v = np.zeros(n_links)
        for name in names:
            v = v + class_flows[name]

    t = bpr_time(v, t0, cap, alpha, gamma)
    _, gaps = aon_gaps(t)
    classes = {}
    for name in names:
        q = float(od[name].sum())
        total = float(class_flows[name] @ t)
        classes[name] = {"link_flows": class_flows[name], "total_time": total,
                         "mean_path_cost": vot[name] * total / q if q > 0 else 0.0}
    return {"classes": classes, "link_flows": v, "link_times": t,
            "total_time": float(v @ t), "iterations": it,
            "gap": float(max(gaps.values(), default=0.0)),
            "per_class_gap": {name: float(gaps[name]) for name in names},
            "converged": bool(converged), "vot": vot}


def class_share_summary(result: dict) -> list[dict]:
    """Per-class report rows: flow share, mean travel time (min) and value of time."""
    total = float(np.asarray(result.get("link_flows", []), dtype=float).sum())
    votes = result.get("vot", {})
    rows = []
    for name, block in result.get("classes", {}).items():
        w = float(votes.get(name, 1.0))
        flow = float(np.asarray(block["link_flows"], dtype=float).sum())
        cost = float(block.get("mean_path_cost", 0.0))
        rows.append({"class": name,
                     "link_vkm_share": flow / total if total > 0 else 0.0,
                     "mean_time_min": cost / w if w > 0 else 0.0,
                     "vot": w})
    return rows


def price_of_anarchy(ue_result: dict, so_result: dict) -> dict:
    """Price of Anarchy UE/SO (CIVE70120 inefficiency of selfish routing).

    The theoretical bound TTT(SO) <= TTT(UE) is only used to order the
    reported ``so_total_time`` against Frank-Wolfe termination noise:
    ``so_total_time_raw`` keeps the solver's value and ``bound_violation``
    flags when it exceeded UE.  The raw solver results are never modified.
    """
    ue = float(ue_result["total_time"])
    raw = float(so_result["total_time"])
    so = min(raw, ue)
    poa = ue / so if so > 0 else 1.0
    return {"ue_total_time": ue, "so_total_time": so,
            "so_total_time_raw": raw, "bound_violation": bool(raw > ue),
            "poa": poa,
            "efficiency_loss_pct": (ue - so) / so * 100.0 if so > 0 else 0.0}


def _od_group(n_paths: int, od: np.ndarray) -> int:
    """Paths per OD when od_flows holds one entry per OD (or per path)."""
    if od.size == n_paths:
        return 1
    if od.size > 0 and n_paths % od.size == 0:
        return n_paths // od.size
    raise ValueError("od_flows must have one entry per path or divide the path set")


def _dial_topology(links: list[Link]):
    """Node ids plus outgoing/incoming link lists for Dial's DAG propagation."""
    node_ids: dict[str, int] = {}
    for link in links:
        node_ids.setdefault(link.tail, len(node_ids))
        node_ids.setdefault(link.head, len(node_ids))
    n_nodes = len(node_ids)
    outgoing: list[list[tuple[int, int]]] = [[] for _ in range(n_nodes)]
    incoming: list[list[tuple[int, int]]] = [[] for _ in range(n_nodes)]
    for index, link in enumerate(links):
        tail, head = node_ids[link.tail], node_ids[link.head]
        outgoing[tail].append((head, index))
        incoming[head].append((tail, index))
    return node_ids, outgoing, incoming


def _dijkstra_costs(outgoing: list[list[tuple[int, int]]], times: np.ndarray,
                    origin: int, n_nodes: int) -> np.ndarray:
    """Shortest travel times from ``origin`` on the current link times."""
    dist = np.full(n_nodes, np.inf)
    dist[origin] = 0.0
    pq: list[tuple[float, int]] = [(0.0, origin)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u] + 1e-12:
            continue
        for head, link_index in outgoing[u]:
            nd = d + float(times[link_index])
            if nd < dist[head] - 1e-12:
                dist[head] = nd
                heapq.heappush(pq, (nd, head))
    return dist


def _dial_link_loading(links: list[Link], od_pairs: list[tuple[str, str]],
                       od_flows: np.ndarray, times: np.ndarray, theta: float,
                       topology) -> np.ndarray:
    """Dial's stochastic loading for one time slice.

    For each destination, demand is propagated backwards through the
    shortest-path DAG with link likelihood
    ``exp(-theta * (t_a - (d_j - d_i)))``, which is at most one on efficient
    links and zero on backtracking links, so no path enumeration is needed.
    """
    node_ids, outgoing, incoming = topology
    n_nodes = len(node_ids)
    flow = np.zeros(len(links))
    for (origin_id, destination_id), demand in zip(od_pairs, od_flows, strict=True):
        demand = float(demand)
        origin = node_ids.get(origin_id)
        destination = node_ids.get(destination_id)
        if demand <= 0 or origin is None or destination is None or origin == destination:
            continue
        dist = _dijkstra_costs(outgoing, times, origin, n_nodes)
        if not math.isfinite(dist[destination]):
            continue
        node_flow = np.zeros(n_nodes)
        node_flow[destination] = demand
        order = [int(j) for j in np.argsort(-dist)
                 if math.isfinite(dist[j]) and dist[j] <= dist[destination] + 1e-9]
        for j in order:
            if node_flow[j] <= 0:
                continue
            candidates = []
            for tail, link_index in incoming[j]:
                if dist[tail] < dist[j] - 1e-12:
                    weight = math.exp(-theta * (float(times[link_index])
                                               - (dist[j] - dist[tail])))
                    candidates.append((tail, link_index, weight))
            total = sum(weight for _, _, weight in candidates)
            if total <= 0:
                continue
            for tail, link_index, weight in candidates:
                share = node_flow[j] * weight / total
                flow[link_index] += share
                node_flow[tail] += share
    return flow


def _od_endpoints(links: list[Link], paths: list[list[str]], group: int,
                  od_size: int) -> list[tuple[str, str]]:
    """Origin/destination node ids of each OD group from its first path."""
    by_id = {link.id: link for link in links}
    pairs: list[tuple[str, str]] = []
    for g in range(od_size):
        chunk = paths[g * group:(g + 1) * group]
        if not chunk or not chunk[0]:
            pairs.append(("", ""))
            continue
        pairs.append((by_id[chunk[0][0]].tail, by_id[chunk[0][-1]].head))
    return pairs


def dial(links: list[Link], paths: list[list[str]], od_flows,
         theta: float = 1.0, max_iter: int = 100, tol: float = 1e-4) -> dict:
    """Dial stochastic assignment by the method of successive averages.

    Dial propagates demand backwards through the shortest-path DAG, so only
    efficient paths (no backtracking) carry flow and no path enumeration is
    needed.  ``theta`` scales dispersion: larger is closer to all-or-nothing,
    zero is uniform over efficient paths.  The gap is the relative fixed-point
    error ``sum|y-v|/sum v`` and ``convergence`` records it per iteration.
    """
    theta = float(theta)
    if not math.isfinite(theta) or theta < 0:
        raise ValueError("theta must be non-negative")
    link_ids = [link.id for link in links]
    P = path_link_incidence(paths, link_ids)
    od = np.asarray(od_flows, dtype=float).ravel()
    group = _od_group(P.shape[1], od)
    od_pairs = _od_endpoints(links, paths, group, od.size)
    t0 = np.array([link.t0 for link in links], dtype=float)
    cap = np.array([link.capacity for link in links], dtype=float)
    alpha = np.array([link.alpha for link in links], dtype=float)
    gamma = np.array([link.gamma for link in links], dtype=float)
    convergence: list[dict] = []
    converged = False
    gap = math.inf
    if P.shape[1] == 0 or od.size == 0:
        v = np.zeros(len(links))
        it = 0
    else:
        topology = _dial_topology(links)
        # Seed with the free-flow loading so the first gap is informative.
        v = _dial_link_loading(links, od_pairs, od,
                               bpr_time(np.zeros(len(links)), t0, cap, alpha, gamma),
                               theta, topology)
        it = 0
        for it in range(1, max_iter + 1):
            t = bpr_time(v, t0, cap, alpha, gamma)
            y = _dial_link_loading(links, od_pairs, od, t, theta, topology)
            total = float(v.sum())
            gap = float(np.abs(y - v).sum() / total) if total > 0 else math.inf
            convergence.append({"iteration": it, "gap": gap,
                                "objective_value": float(v @ t)})
            if gap < tol:
                converged = True
                break
            v = v + (y - v) / it
    t = bpr_time(v, t0, cap, alpha, gamma)
    total_time = float(v @ t)
    return {"objective": "dial", "theta": theta, "link_flows": v,
            "link_times": t, "total_time": total_time, "total_cost": total_time,
            "iterations": it, "gap": float(gap), "converged": bool(converged),
            "objective_value": total_time, "convergence": convergence}


def stochastic_user_equilibrium_probit(links: list[Link], paths: list[list[str]],
                                       od_flows, sigma: float = 0.15,
                                       draws: int = 8, seed: int = 2026,
                                       max_iter: int = 100,
                                       tol: float = 1e-4,
                                       method: str = "auto") -> dict:
    """Probit Stochastic User Equilibrium by the method of successive averages.

    ``method`` selects the stochastic loader:

    * ``"monte_carlo"`` (and ``"auto"``, the default, for backward
      compatibility) - each draw perturbs every link time with a normal
      multiplicative error, ``t_a * max(0, 1 + sigma * z_a)``, loads
      all-or-nothing on the perceived times and averages the draws.
      ``seed`` makes the result reproducible; ``sigma = 0`` reduces to
      AON-MSA.  ``draws`` must be at least one.
    * ``"analytical"`` - no sampling: path costs are jointly normal with the
      shared-link covariance (:func:`path_cost_covariance`) and each OD's
      path shares come from Clark's approximation of the minimum
      (:func:`_clark_min`).  Deterministic by construction; ``draws`` and
      ``seed`` are ignored.

    The gap is ``sum|y-v|/sum v`` and ``convergence`` records it per
    iteration for both methods.
    """
    sigma = float(sigma)
    if not math.isfinite(sigma) or sigma < 0:
        raise ValueError("sigma must be non-negative")
    method = str(method or "auto").strip().lower()
    if method == "auto":
        method = "monte_carlo"
    if method not in ("monte_carlo", "analytical"):
        raise ValueError("method must be 'auto', 'analytical' or 'monte_carlo'")
    if method == "monte_carlo" and int(draws) < 1:
        raise ValueError("draws must be at least 1")
    link_ids = [link.id for link in links]
    P = path_link_incidence(paths, link_ids)
    od = np.asarray(od_flows, dtype=float).ravel()
    group = _od_group(P.shape[1], od)
    t0 = np.array([link.t0 for link in links], dtype=float)
    cap = np.array([link.capacity for link in links], dtype=float)
    alpha = np.array([link.alpha for link in links], dtype=float)
    gamma = np.array([link.gamma for link in links], dtype=float)
    rng = np.random.default_rng(int(seed)) if method == "monte_carlo" else None

    def loading(times: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        if method == "analytical":
            path_flow = _probit_path_flows(P, od, group, times, sigma)
            return network_load(P, path_flow), path_flow
        link_total = np.zeros(len(links))
        path_total = np.zeros(P.shape[1])
        for _ in range(int(draws)):
            z = rng.standard_normal(times.size)
            perceived = np.maximum(times * (1.0 + sigma * z), 0.0)
            direction = _aon_path_flows(P, od, group, perceived)
            link_total += network_load(P, direction)
            path_total += direction
        return link_total / int(draws), path_total / int(draws)

    convergence: list[dict] = []
    converged = False
    gap = math.inf
    if P.shape[1] == 0 or od.size == 0:
        v, h, it = np.zeros(len(links)), np.zeros(P.shape[1]), 0
    else:
        v, h = loading(bpr_time(np.zeros(len(links)), t0, cap, alpha, gamma))
        it = 0
        for it in range(1, max_iter + 1):
            t = bpr_time(v, t0, cap, alpha, gamma)
            y, yh = loading(t)
            total = float(v.sum())
            gap = float(np.abs(y - v).sum() / total) if total > 0 else math.inf
            convergence.append({"iteration": it, "gap": gap,
                                "objective_value": float(v @ t)})
            if gap < tol:
                converged = True
                break
            v = v + (y - v) / it
            h = h + (yh - h) / it
    t = bpr_time(v, t0, cap, alpha, gamma)
    total_time = float(v @ t)
    result = {"objective": "sue_probit", "method": method, "sigma": sigma,
              "link_flows": v, "link_times": t,
              "total_time": total_time, "total_cost": total_time,
              "iterations": it, "gap": float(gap), "converged": bool(converged),
              "objective_value": total_time, "path_flows": h,
              "path_shares": _path_shares(h, od.size, group),
              "convergence": convergence}
    if method == "monte_carlo":
        result["draws"] = int(draws)
        result["seed"] = int(seed)
    return result


def _norm_cdf(x: float) -> float:
    """Standard normal CDF."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def path_cost_covariance(path_incidence: np.ndarray, link_times,
                         sigma: float) -> np.ndarray:
    """Covariance of probit path costs from shared links.

    The stochastic loader perturbs each link time multiplicatively,
    ``t_a * (1 + sigma * z_a)`` with independent standard normal ``z_a``, so
    ``Cov(C_p, C_q) = sigma^2 * sum_{a in p and q} t_a^2``: paths that overlap
    on a link are positively correlated.
    """
    P = np.asarray(path_incidence, dtype=float)
    times = np.asarray(link_times, dtype=float)
    variance = (float(sigma) * times) ** 2
    return (P * variance[:, None]).T @ P


def _clark_min(means: np.ndarray, covariance: np.ndarray) -> tuple[float, float, np.ndarray]:
    """Clark's approximation of the minimum of correlated normals.

    Alternatives are merged two at a time with the exact two-normal moment
    formulas for the minimum.  The returned weights are the derivative of the
    approximate expected minimum with respect to each mean, so they are
    non-negative and sum to one; they are the approximate choice
    probabilities.  The covariance between the merged minimum and the next
    alternative is the mixture of the original covariances under those
    weights.  Exact for two alternatives, a documented approximation beyond
    that, and order dependent - hence the stable sort by mean.
    """
    means = np.asarray(means, dtype=float)
    n = means.size
    if n == 0:
        return 0.0, 0.0, np.zeros(0)
    order = np.argsort(means, kind="stable")
    first = int(order[0])
    m, v = float(means[first]), float(covariance[first, first])
    weights = np.zeros(n)
    weights[first] = 1.0
    for idx in order[1:]:
        idx = int(idx)
        mx, vx = float(means[idx]), float(covariance[idx, idx])
        c = float(weights @ covariance[:, idx])
        s2 = v + vx - 2.0 * c
        if s2 <= 1e-15:
            # Perfectly correlated alternatives: the lower mean wins outright.
            if mx < m - 1e-12:
                m, v = mx, vx
                weights = np.zeros(n)
                weights[idx] = 1.0
            continue
        s = math.sqrt(s2)
        a = (mx - m) / s
        pa, pb = _norm_cdf(a), _norm_cdf(-a)
        ph = math.exp(-0.5 * a * a) / math.sqrt(2.0 * math.pi)
        new_m = m * pa + mx * pb - s * ph
        new_v = ((v + m * m) * pa + (vx + mx * mx) * pb
                 - (m + mx) * s * ph - new_m * new_m)
        weights = pa * weights
        weights[idx] += pb
        m, v = new_m, max(new_v, 0.0)
    return m, v, weights


def _probit_path_flows(P: np.ndarray, od: np.ndarray, group: int,
                       times: np.ndarray, sigma: float) -> np.ndarray:
    """Analytical probit loading: Clark path shares instead of sampled draws.

    Path costs are jointly normal with the shared-link covariance from
    :func:`path_cost_covariance`; each OD's choice probabilities come from
    :func:`_clark_min`.  Identical paths (the padded path sets of
    :func:`build_od_network`) are merged into one alternative so a perfectly
    correlated duplicate cannot make the merge singular; the first occurrence
    carries the flow, matching the all-or-nothing tie-break.
    """
    h = np.zeros(P.shape[1])
    if od.size == 0 or group <= 0:
        return h
    covariance = path_cost_covariance(P, times, sigma)
    path_times = (P.T @ times).reshape(od.size, group)
    for i in range(od.size):
        if od[i] <= 0:
            continue
        costs = path_times[i]
        reps: list[int] = []
        seen: set[bytes] = set()
        for p in np.flatnonzero(np.isfinite(costs)):
            key = P[:, int(p)].tobytes()
            if key in seen:
                continue
            seen.add(key)
            reps.append(int(p))
        if not reps:
            continue
        mu = costs[reps]
        cov = covariance[np.ix_(reps, reps)]
        _, _, probabilities = _clark_min(mu, cov)
        probabilities = np.clip(probabilities, 0.0, None)
        total = float(probabilities.sum())
        if total <= 0:
            continue
        for rep, probability in zip(reps, probabilities, strict=True):
            h[rep] += od[i] * float(probability) / total
    return h


def _distance_km_matrix(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Great-circle distance matrix in km (haversine)."""
    radius = 6371.0088
    lo, la = np.radians(lon), np.radians(lat)
    dlon = lo[:, None] - lo[None, :]
    dlat = la[:, None] - la[None, :]
    a = (np.sin(dlat / 2.0) ** 2
         + np.cos(la)[:, None] * np.cos(la)[None, :] * np.sin(dlon / 2.0) ** 2)
    return 2.0 * radius * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _cost_array(cost_matrix, ids: list[str]) -> np.ndarray:
    """Coerce an (n, n) array or a {(origin, destination): cost} dict to an array."""
    n = len(ids)
    if isinstance(cost_matrix, dict):
        index = {z: i for i, z in enumerate(ids)}
        arr = np.full((n, n), np.inf)
        for key, value in cost_matrix.items():
            if isinstance(key, tuple) and len(key) == 2:
                a, b = key
                if a in index and b in index:
                    arr[index[a], index[b]] = float(value)
        return arr
    arr = np.asarray(cost_matrix, dtype=float)
    if arr.shape != (n, n):
        raise ValueError(f"cost_matrix must be ({n}, {n}) or a dict keyed by zone pairs")
    return arr


def _demand_array(od_matrix, ids: list[str]) -> np.ndarray:
    """Coerce an OD matrix to (n, n); missing pairs and non-finite values are zero."""
    n = len(ids)
    if isinstance(od_matrix, dict):
        index = {z: i for i, z in enumerate(ids)}
        arr = np.zeros((n, n))
        for key, value in od_matrix.items():
            if isinstance(key, tuple) and len(key) == 2:
                a, b = key
                if a in index and b in index:
                    arr[index[a], index[b]] = float(value)
    else:
        arr = np.asarray(od_matrix, dtype=float)
        if arr.shape != (n, n):
            raise ValueError(f"od_matrix must be ({n}, {n}) or a dict keyed by zone pairs")
        arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    if np.any(arr < 0):
        raise ValueError("od_matrix must be non-negative")
    return arr


def build_od_network(zones: list[dict], cost_matrix, k: int = 2,
                     speed_kmh: float = 30.0, od_matrix=None) -> dict:
    """Derive a link network + shortest-path OD paths from zone geometry and a cost matrix.

    Each zone joins its ``k`` nearest neighbours (bidirectional links), then for
    every reachable OD pair ``k`` paths are produced (shortest path plus
    alternatives obtained by re-weighting the first path's links) so the
    returned paths are grouped by OD for :func:`frank_wolfe`.

    ``od_matrix`` optionally supplies an ``(n, n)`` array or
    ``{(origin, destination): trips}`` mapping aligned to ``zones`` (for example
    car person-trips from ``DemandResult``).  Positive cells replace the
    synthetic 1%-of-residents OD flows and zero cells are dropped;
    ``od_matrix=None`` keeps the original synthetic flows exactly.
    """
    ids = [z["id"] for z in zones]
    n = len(ids)
    if n < 2:
        return {"links": [], "paths": [], "od_flows": np.zeros(0), "od_pairs": []}
    lon = np.array([float(z["lon"]) for z in zones])
    lat = np.array([float(z["lat"]) for z in zones])
    dist_km = _distance_km_matrix(lon, lat)
    pop = np.array([float(z.get("population", 0.0)) for z in zones])
    emp = np.array([float(z.get("employment", 0.0)) for z in zones])
    if emp.sum() <= 0:
        emp = pop.copy()
    demand = None if od_matrix is None else _demand_array(od_matrix, ids)

    kk = max(1, min(int(k), n - 1))
    edges = set()
    for i in range(n):
        ranking = np.argsort(np.where(np.arange(n) == i, np.inf, dist_km[i]))[:kk]
        for j in ranking:
            edges.add((min(i, int(j)), max(i, int(j))))

    links: list[Link] = []
    adj: dict[int, list[tuple[int, str]]] = {i: [] for i in range(n)}
    for a, b in sorted(edges):
        km = max(float(dist_km[a, b]), 1e-6)
        t0 = max(km / max(speed_kmh, 1.0) * 60.0, 0.5)
        # Capacity scales with the smaller end of the corridor.
        capacity = max(600.0, 0.05 * float(min(pop[a], pop[b])))
        for tail, head in ((a, b), (b, a)):
            lid = f"{ids[tail]}->{ids[head]}"
            links.append(Link(id=lid, tail=ids[tail], head=ids[head], t0=t0,
                              capacity=capacity))
            adj[tail].append((head, lid))
    link_time = {link.id: link.t0 for link in links}

    def shortest(source: int, penalty: dict[str, float]):
        dist = np.full(n, np.inf)
        prev = np.full(n, -1, dtype=int)
        prev_link: dict[int, str] = {}
        dist[source] = 0.0
        pq: list[tuple[float, int]] = [(0.0, source)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u] + 1e-12:
                continue
            for w, lid in adj[u]:
                nd = d + link_time[lid] * penalty.get(lid, 1.0)
                if nd < dist[w] - 1e-12:
                    dist[w] = nd
                    prev[w] = u
                    prev_link[w] = lid
                    heapq.heappush(pq, (nd, w))
        return dist, prev, prev_link

    def path_to(source: int, target: int, prev: np.ndarray,
                prev_link: dict[int, str]) -> list[str] | None:
        path: list[str] = []
        node = target
        while node != source:
            if node not in prev_link or prev[node] < 0:
                return None
            path.append(prev_link[node])
            node = int(prev[node])
        return path[::-1]

    C = _cost_array(cost_matrix, ids)
    # shortcut: 1% of residents travelling in the modelled period keeps the
    # BPR problem well conditioned; used only when no OD matrix is supplied.
    OD_PER_RESIDENT = 0.01
    od_pairs: list[tuple[str, str]] = []
    od_flows: list[float] = []
    paths: list[list[str]] = []
    for i in range(n):
        avail = [j for j in range(n) if j != i and np.isfinite(C[i, j])]
        if not avail:
            continue
        if demand is None:
            weights = emp[avail] * np.exp(-0.1 * np.minimum(C[i, avail], 700.0))
            weights = np.maximum(weights, 1e-12)
            weights = weights / weights.sum()
        else:
            weights = demand[i, avail]
        dist, prev, prev_link = shortest(i, {})
        for pos, j in enumerate(avail):
            if not np.isfinite(dist[j]):
                continue
            flow = (OD_PER_RESIDENT * float(pop[i]) * float(weights[pos])
                    if demand is None else float(demand[i, j]))
            if flow <= 0:
                continue
            first = path_to(i, j, prev, prev_link)
            if not first:
                continue
            group = [first]
            dist2, prev2, prev_link2 = shortest(i, {lid: 2.0 for lid in first})
            alt = path_to(i, j, prev2, prev_link2)
            if alt and alt != first:
                group.append(alt)
            while len(group) < kk:  # pad so every OD owns exactly k paths
                group.append(first)
            od_pairs.append((ids[i], ids[j]))
            od_flows.append(flow)
            paths.extend(group)
    return {"links": links, "paths": paths,
            "od_flows": np.asarray(od_flows, dtype=float), "od_pairs": od_pairs}


def link_lengths_km(links: list[Link], speed_kmh: float) -> np.ndarray:
    """Link length in km from free-flow time at the network's free-flow speed."""
    return np.array([link.t0 / 60.0 * max(float(speed_kmh), 1.0) for link in links],
                    dtype=float)


def displaced_car_traffic(zones: list[dict], cost_base, cost_scheme,
                          base_od, scheme_od, k: int = 2, speed_kmh: float = 30.0,
                          occupancy: float = 1.0, top: int = 10,
                          base_factors: dict[str, float] | None = None,
                          scheme_factors: dict[str, float] | None = None) -> dict:
    """Reassign base and scheme car demand and report link-level displaced car-km.

    ``base_od``/``scheme_od`` are car person-trip matrices (n x n or
    ``{(origin, destination): trips}``); they are divided by ``occupancy`` to
    get vehicle demand.  ``cost_base``/``cost_scheme`` are the matching
    generalised-cost matrices, so each case is assigned on its own network while
    the zone-centroid link geometry stays shared and comparable.
    ``base_factors``/``scheme_factors`` are optional junction cost factors
    (approach id -> factor) applied to each case's links.

    ``displaced_vkm`` is the sum of per-link decreases (car traffic removed or
    displaced), ``induced_vkm`` the sum of increases, and
    ``net_vkm = scheme - base = induced - displaced``.  ``top_links`` ranks
    links by displaced vehicle-km.
    """
    ids = [z["id"] for z in zones]
    occupancy = max(float(occupancy), 1e-9)
    base_arr = _demand_array(base_od, ids) / occupancy
    scheme_arr = _demand_array(scheme_od, ids) / occupancy
    base_net = build_od_network(zones, cost_base, k=k, speed_kmh=speed_kmh,
                                od_matrix=base_arr)
    base_avail = np.isfinite(_cost_array(cost_base, ids))
    scheme_avail = np.isfinite(_cost_array(cost_scheme, ids))
    if np.array_equal(base_avail, scheme_avail):
        # The same reachable OD pairs give the same path set, so only the demand
        # differs: reuse the network instead of running every Dijkstra twice.
        position = {zone_id: i for i, zone_id in enumerate(ids)}
        scheme_net = {**base_net,
                      "od_flows": np.array([scheme_arr[position[o], position[d]]
                                            for o, d in base_net["od_pairs"]], dtype=float)}
    else:
        scheme_net = build_od_network(zones, cost_scheme, k=k, speed_kmh=speed_kmh,
                                      od_matrix=scheme_arr)
    if base_factors or scheme_factors:
        from .junction import apply_capacity_restraint  # lazy: no module-level dependency

        base_net["links"] = apply_capacity_restraint(base_net["links"], base_factors or {})
        scheme_net["links"] = apply_capacity_restraint(scheme_net["links"], scheme_factors or {})
    base_ids = [link.id for link in base_net["links"]]
    if base_ids != [link.id for link in scheme_net["links"]]:
        raise ValueError("base and scheme networks must share link geometry")

    ue_base = frank_wolfe(base_net["links"], base_net["paths"], base_net["od_flows"],
                          objective="ue", max_iter=200, tol=1e-6)
    ue_scheme = frank_wolfe(scheme_net["links"], scheme_net["paths"],
                            scheme_net["od_flows"], objective="ue",
                            max_iter=200, tol=1e-6)
    lengths = link_lengths_km(base_net["links"], speed_kmh)
    base_flow = np.asarray(ue_base["link_flows"], dtype=float)
    scheme_flow = np.asarray(ue_scheme["link_flows"], dtype=float)
    delta = scheme_flow - base_flow
    displaced = np.maximum(-delta, 0.0)
    induced = np.maximum(delta, 0.0)
    rows = [{"link": link_id, "length_km": round(float(lengths[i]), 6),
             "base_flow": round(float(base_flow[i]), 4),
             "scheme_flow": round(float(scheme_flow[i]), 4),
             "delta_flow": round(float(delta[i]), 4),
             "displaced_vkm": round(float(displaced[i] * lengths[i]), 4),
             "induced_vkm": round(float(induced[i] * lengths[i]), 4)}
            for i, link_id in enumerate(base_ids)]
    rows.sort(key=lambda row: (-row["displaced_vkm"], row["link"]))
    base_vkm = float(base_flow @ lengths)
    scheme_vkm = float(scheme_flow @ lengths)
    return {
        "unit": "vehicle-km per modelled period",
        "base_vkm": round(base_vkm, 4), "scheme_vkm": round(scheme_vkm, 4),
        "net_vkm": round(scheme_vkm - base_vkm, 4),
        "displaced_vkm": round(float(displaced @ lengths), 4),
        "induced_vkm": round(float(induced @ lengths), 4),
        "n_links": len(rows),
        "top_links": rows[:max(1, int(top))],
        "converged": bool(ue_base["converged"] and ue_scheme["converged"]),
        "gap": round(max(float(ue_base["gap"]), float(ue_scheme["gap"])), 6),
    }


# ---------------------------------------------------------------------------
# Time-of-day assignment: departure-time choice with schedule delay and peak
# spreading (three-period logit; see the strategy layer documentation).
# ---------------------------------------------------------------------------
PERIODS = ("peak", "shoulder", "off-peak")

# Default do-something profile for a London-style radial corridor.  Values are
# minutes (ivt, wait, schedule delay, reliability sd) and pounds (fare).
DEFAULT_PERIOD_PROFILE: dict[str, dict] = {
    "peak": {"ivt_min": 32.0, "wait_min": 4.0, "sde_min": 3.0, "sdl_min": 7.0,
             "reliability_sd_min": 5.0, "fare_gbp": 3.60},
    "shoulder": {"ivt_min": 27.0, "wait_min": 6.0, "sde_min": 5.0, "sdl_min": 3.5,
                 "reliability_sd_min": 3.0, "fare_gbp": 3.30},
    "off-peak": {"ivt_min": 24.0, "wait_min": 8.0, "sde_min": 7.0, "sdl_min": 2.0,
                 "reliability_sd_min": 1.5, "fare_gbp": 3.00},
}


def _period_cost(profile: dict, values: dict, real_time_info: float) -> float:
    """Generalised cost in pounds for one period under the schedule-delay model."""
    v = float(values.get("vot_commute_hr", 7.0)) / 60.0
    w_wait = float(values.get("wait_weight", 2.0))
    beta_sde = float(values.get("schedule_early_factor", 0.6)) * v
    beta_sdl = float(values.get("schedule_late_factor", 2.0)) * v
    beta_rel = float(values.get("reliability_factor", 1.2)) * v
    rti = max(0.0, min(1.0, float(real_time_info)))
    wait_discount = 1.0 - rti * (1.0 - float(values.get("rti_wait_discount", 0.85)))
    rel_discount = 1.0 - rti * float(values.get("rti_reliability_share", 0.2))
    return (float(profile.get("fare_gbp", 0.0))
            + v * (float(profile.get("ivt_min", 0.0))
                   + w_wait * float(profile.get("wait_min", 0.0)) * wait_discount)
            + beta_sde * float(profile.get("sde_min", 0.0))
            + beta_sdl * float(profile.get("sdl_min", 0.0))
            + beta_rel * float(profile.get("reliability_sd_min", 0.0)) * rel_discount)


def _shares_and_costs(profile: dict, values: dict, real_time_info: float) -> tuple[dict, dict]:
    costs = {p: _period_cost(profile.get(p, {}), values, real_time_info) for p in PERIODS}
    floor = min(costs.values())
    terms = {p: math.exp(-(c - floor)) for p, c in costs.items()}
    total = sum(terms.values())
    shares = {p: terms[p] / total for p in PERIODS}
    return shares, costs


def departure_time_choice(values: dict, periods: dict | None = None,
                          real_time_info: float = 0.0,
                          baseline_periods: dict | None = None) -> dict:
    """Peak / shoulder / off-peak shares with schedule-delay penalties.

    ``real_time_info`` is the reliability of real-time disruption information
    (0 = none, 1 = perfect).  ``baseline_periods`` is the do-minimum profile
    used to report peak-spreading relief; it defaults to ``periods`` with no
    real-time information.
    """
    profile = periods or DEFAULT_PERIOD_PROFILE
    shares, costs = _shares_and_costs(profile, values, real_time_info)
    baseline_profile = baseline_periods or profile
    base_shares, _ = _shares_and_costs(baseline_profile, values, 0.0)

    h = 0.05
    lo, hi = max(0.0, real_time_info - h), min(1.0, real_time_info + h)
    s_lo = _shares_and_costs(profile, values, lo)[0]["peak"]
    s_hi = _shares_and_costs(profile, values, hi)[0]["peak"]
    if s_lo > 0 and s_hi > 0 and hi > lo:
        elasticity = (math.log(s_hi) - math.log(s_lo)) / (hi - lo)
    else:
        elasticity = 0.0

    peak = shares["peak"]
    relief = ((base_shares["peak"] - peak) / base_shares["peak"] * 100.0
              if base_shares["peak"] > 0 else 0.0)
    expected_delay = sum(shares[p] * (float(profile.get(p, {}).get("sde_min", 0.0))
                                     + float(profile.get(p, {}).get("sdl_min", 0.0)))
                         for p in PERIODS)
    return {
        "periods": list(PERIODS),
        "shares": {p: round(s, 6) for p, s in shares.items()},
        "costs_gbp": {p: round(c, 4) for p, c in costs.items()},
        "expected_cost_gbp": round(sum(shares[p] * costs[p] for p in PERIODS), 4),
        "expected_schedule_delay_min": round(expected_delay, 4),
        "peak_share": round(peak, 6),
        "no_info_peak_share": round(base_shares["peak"], 6),
        "peak_spreading_relief_pct": round(relief, 4),
        "info_elasticity_peak_share": round(elasticity, 4),
        "real_time_info": round(float(real_time_info), 4),
    }


def assign_departure_periods(od_matrix, shares: dict):
    """Split an OD matrix across periods by share, conserving the total.

    Returns ``{period: matrix}`` with ``sum_p matrix_p == od_matrix``.
    """
    matrix = np.asarray(od_matrix, dtype=float)
    return {p: matrix * float(shares.get(p, 0.0)) for p in PERIODS}
