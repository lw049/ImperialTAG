"""Signalised junction analysis.

Native, deterministic Webster timing, delay, queue, bus, pedestrian and
conflict measures for a signalised junction.  Pure stdlib - no solver,
network or randomness - so every figure is reproducible.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import combinations

# Webster cycle bounds: outside 40-120 s a signal plan is rarely practical.
MIN_CYCLE_S, MAX_CYCLE_S = 40.0, 120.0
# Practical capacity ceiling: above Y (or v/c) = 0.95 Webster's formula explodes.
MAX_ACCEPTABLE_Y = 0.95

# HCM control-delay level-of-service upper bounds, seconds per vehicle.
LOS_BANDS = (("A", 10.0), ("B", 20.0), ("C", 35.0), ("D", 55.0), ("E", 80.0))

# Default pedestrian walking speed, clearance interval and bus stop dwell.
WALKING_SPEED_MPS, CLEARANCE_S, DWELL_S, BUS_OCCUPANCY = 1.2, 4.0, 20.0, 45.0


@dataclass
class Approach:
    """One traffic movement: demand, per-lane saturation flow and crossing."""
    id: str
    flow_vph: float
    saturation_vph: float
    lanes: int = 1
    bus_share: float = 0.0
    pedestrian_crossing_m: float = 0.0
    conflicting_with: tuple[str, ...] = ()


@dataclass
class SignalStage:
    """A green phase serving a set of approach movements."""
    id: str
    movements: tuple[str, ...]
    min_green_s: float = 8.0


@dataclass
class Junction:
    """Signalised junction with a stage plan and per-stage lost time."""
    id: str
    approaches: Sequence[Approach]
    stages: Sequence[SignalStage]
    lost_time_s: float = 5.0
    cycle_s: float | None = None


def _by_id(junction: Junction) -> dict[str, Approach]:
    return {approach.id: approach for approach in junction.approaches}


def _saturation_flow(approach: Approach) -> float:
    """Effective saturation flow (veh/h): per-lane rate times lane count."""
    return max(float(approach.saturation_vph), 0.0) * max(int(approach.lanes), 0)


def _flow(approach: Approach) -> float:
    return max(float(approach.flow_vph), 0.0)


def _los(delay_s: float) -> str:
    """HCM level-of-service band from average control delay."""
    return next((band for band, upper in LOS_BANDS if delay_s <= upper), "F")


def _split_green(critical_y: Sequence[float], available: float,
                 min_green: Sequence[float]) -> list[float]:
    """Water-fill effective green proportional to y, never below a minimum."""
    n = len(critical_y)
    if not critical_y:
        return []
    if available <= 0:
        return [0.0] * n
    minimum = sum(min_green)
    if minimum >= available:
        if minimum - available <= 1e-9:
            return [float(m) for m in min_green]  # rounding only: honour the minimums
        weights = list(min_green) if minimum > 0 else [1.0] * n
        total = sum(weights)
        return [available * weight / total for weight in weights]
    greens = [0.0] * n
    free = set(range(n))
    remaining = available
    while free:
        total_y = sum(critical_y[i] for i in free)
        def share(i: int) -> float:
            return critical_y[i] / total_y if total_y > 0 else 1.0 / len(free)
        below = [i for i in free if remaining * share(i) < min_green[i]]
        if not below:
            for i in free:
                greens[i] = remaining * share(i)
            break
        for i in below:
            greens[i] = min_green[i]
            remaining -= min_green[i]
            free.remove(i)
    return greens


def _control_delay(flow_vph: float, capacity_vph: float, cycle_s: float,
                   green_s: float) -> float:
    """Webster uniform plus overflow delay (s/veh), capped when oversaturated."""
    if flow_vph <= 0:
        return 0.0
    if capacity_vph <= 0 or cycle_s <= 0:
        return math.inf
    lam = min(max(green_s / cycle_s, 0.0), 1.0)
    x = flow_vph / capacity_vph
    xc = min(x, MAX_ACCEPTABLE_Y)
    d1 = 0.5 * cycle_s * (1.0 - lam) ** 2 / (1.0 - lam * xc)
    # x^2 / (2q(1-x)) with q in veh/s: multiply the vph form by 3600/2 = 1800.
    d2 = 1800.0 * xc ** 2 / (flow_vph * (1.0 - xc))
    if x > 1.0:
        d2 += (x - 1.0) * cycle_s  # one cycle of unmet demand
    return d1 + d2


def webster_timing(junction: Junction) -> dict:
    """Webster critical flow ratios, cycle, green split, capacity and v/c."""
    y_by_approach = {}
    for approach in junction.approaches:
        saturation = _saturation_flow(approach)
        if saturation <= 0:
            raise ValueError(f"approach '{approach.id}': saturation flow must be positive")
        y_by_approach[approach.id] = _flow(approach) / saturation

    critical_y = {}
    for stage in junction.stages:
        served = [y_by_approach[m] for m in stage.movements if m in y_by_approach]
        critical_y[stage.id] = max(served) if served else 0.0

    y_total = sum(critical_y.values())
    lost_time = max(float(junction.lost_time_s), 0.0) * len(junction.stages)
    denominator = max(1.0 - y_total, 1.0 - MAX_ACCEPTABLE_Y)
    webster_cycle = (1.5 * lost_time + 5.0) / denominator
    mins = [max(float(stage.min_green_s), 0.0) for stage in junction.stages]
    if junction.cycle_s is not None:
        cycle = float(junction.cycle_s)
    else:
        cycle = min(max(webster_cycle, MIN_CYCLE_S), MAX_CYCLE_S)
        # Design minimums beat the practical 120 s ceiling: a stage never gets
        # less green than stated just because Webster wants a short cycle.
        cycle = max(cycle, lost_time + sum(mins))
    if cycle <= 0:
        raise ValueError("cycle time must be positive")

    available = max(cycle - lost_time, 0.0)
    greens = _split_green([critical_y[s.id] for s in junction.stages], available, mins)
    green_by_stage = {stage.id: green for stage, green in zip(junction.stages, greens, strict=True)}

    green_by_approach = {approach.id: 0.0 for approach in junction.approaches}
    for stage in junction.stages:
        for movement in stage.movements:
            if movement in green_by_approach:
                green_by_approach[movement] += green_by_stage[stage.id]

    capacity_vph = {a.id: _saturation_flow(a) * green_by_approach[a.id] / cycle
                    for a in junction.approaches}
    degree_of_saturation = {
        a.id: (_flow(a) / capacity_vph[a.id] if capacity_vph[a.id] > 0 else math.inf)
        for a in junction.approaches}

    return {
        "cycle_s": cycle,
        "critical_y": critical_y,
        "y_total": y_total,
        "lost_time_s": lost_time,
        "green_by_stage": green_by_stage,
        "green_by_approach": green_by_approach,
        "capacity_vph": capacity_vph,
        "degree_of_saturation": degree_of_saturation,
        "oversaturated": y_total >= MAX_ACCEPTABLE_Y,
    }


def simulate_junction(junction: Junction, arrivals_vph: dict[str, float] | None = None) -> dict:
    """Webster delay, queue and level of service for every approach."""
    timing = webster_timing(junction)
    cycle = timing["cycle_s"]
    arrivals = dict(arrivals_vph or {})
    rows = {}
    for approach in junction.approaches:
        flow = max(float(arrivals.get(approach.id, approach.flow_vph)), 0.0)
        capacity = timing["capacity_vph"][approach.id]
        green = timing["green_by_approach"][approach.id]
        degree = flow / capacity if capacity > 0 else math.inf
        delay = _control_delay(flow, capacity, cycle, green)
        rows[approach.id] = {
            "flow_vph": flow,
            "capacity_vph": capacity,
            "degree_of_saturation": degree,
            "green_s": green,
            "delay_s": delay,
            "queue_avg_veh": delay * flow / 3600.0,  # Little's law
            "queue_max_veh": (flow * max(cycle - green, 0.0)
                              + max(flow - capacity, 0.0) * cycle) / 3600.0,
            "los": _los(delay),
        }

    total_flow = sum(row["flow_vph"] for row in rows.values())
    total_delay = sum(row["delay_s"] * row["flow_vph"] for row in rows.values())
    worst = max(rows, key=lambda key: (rows[key]["degree_of_saturation"], key)) if rows else None
    return {
        "cycle_s": cycle,
        "approaches": rows,
        "total_flow_vph": total_flow,
        "total_capacity_vph": sum(row["capacity_vph"] for row in rows.values()),
        "average_delay_s": total_delay / total_flow if total_flow else 0.0,
        "total_delay_veh_h": total_delay / 3600.0,
        "max_degree_of_saturation": max(
            (row["degree_of_saturation"] for row in rows.values()), default=0.0),
        "worst_approach": worst,
        "junction_los": _los(total_delay / total_flow) if total_flow else "A",
        "oversaturated": timing["oversaturated"] or any(
            row["degree_of_saturation"] > 1.0 for row in rows.values()),
    }


def bus_delay(junction: Junction, result: dict, bus_share: dict[str, float] | float | None = None,
              dwell_s: float = DWELL_S, bus_occupancy: float = BUS_OCCUPANCY) -> dict:
    """Bus delay = signal queue delay + stop dwell, passenger-weighted."""
    dwell = max(float(dwell_s), 0.0)
    rows = {}
    for approach in junction.approaches:
        row = result["approaches"].get(approach.id)
        if row is None:
            continue
        if isinstance(bus_share, dict):
            raw_share = bus_share.get(approach.id, approach.bus_share)
        else:
            raw_share = approach.bus_share if bus_share is None else bus_share
        share = min(max(float(raw_share), 0.0), 1.0)
        bus_flow = row["flow_vph"] * share
        total = row["delay_s"] + dwell
        rows[approach.id] = {
            "bus_share": share,
            "bus_flow_vph": bus_flow,
            "queue_delay_s": row["delay_s"],
            "dwell_s": dwell,
            "total_delay_s": total,
            "passenger_delay_hr": bus_flow * total * float(bus_occupancy) / 3600.0,
        }
    bus_total = sum(row["bus_flow_vph"] for row in rows.values())
    average = (sum(row["bus_flow_vph"] * row["total_delay_s"] for row in rows.values())
               / bus_total if bus_total else 0.0)
    return {
        "approaches": rows,
        "bus_flow_vph": bus_total,
        "average_bus_delay_s": average,
        "passenger_delay_hr": sum(row["passenger_delay_hr"] for row in rows.values()),
        "dwell_s": dwell,
    }


def crossing_time(junction: Junction, timing: dict | None = None,
                  walking_speed_mps: float = WALKING_SPEED_MPS,
                  clearance_s: float = CLEARANCE_S) -> dict:
    """Pedestrian red wait plus walk time across each marked crossing."""
    timing = timing or webster_timing(junction)
    cycle = timing["cycle_s"]
    speed = max(float(walking_speed_mps), 0.1)
    crossings = []
    for approach in junction.approaches:
        width = float(approach.pedestrian_crossing_m)
        if width <= 0:
            continue
        walk = width / speed
        green = walk + max(float(clearance_s), 0.0)
        red = max(cycle - green, 0.0)
        average_wait = red ** 2 / (2.0 * cycle) if cycle > 0 else 0.0
        crossings.append({
            "approach": approach.id,
            "width_m": width,
            "walk_s": walk,
            "green_s": green,
            "red_s": red,
            "average_wait_s": average_wait,
            "max_wait_s": red,
            "average_total_s": average_wait + walk,
            "max_total_s": red + walk,
        })
    return {
        "cycle_s": cycle, "walking_speed_mps": speed, "crossings": crossings,
        "max_average_wait_s": max((c["average_wait_s"] for c in crossings), default=0.0),
        "max_total_s": max((c["max_total_s"] for c in crossings), default=0.0),
    }


def conflict_exposure(junction: Junction, window_h: float = 1.0) -> dict:
    """Pairwise movement conflict matrix and ranked vehicle encounters."""
    window = max(float(window_h), 0.0)
    approaches = _by_id(junction)
    ids = [approach.id for approach in junction.approaches]
    conflicts = set()
    for approach in junction.approaches:
        for other in approach.conflicting_with:
            if other in approaches and other != approach.id:
                conflicts.add(frozenset((approach.id, other)))

    matrix = {i: {j: 0.0 for j in ids} for i in ids}
    ranked = []
    for i, j in combinations(ids, 2):
        if frozenset((i, j)) not in conflicts:
            continue
        exposure = _flow(approaches[i]) * _flow(approaches[j]) * window
        matrix[i][j] = matrix[j][i] = exposure
        ranked.append({"a": i, "b": j, "exposure": exposure})
    ranked.sort(key=lambda row: (-row["exposure"], row["a"], row["b"]))

    loading_conflicts = []
    for stage in junction.stages:
        for a, b in combinations(stage.movements, 2):
            if a == b:
                reason = "duplicate movement"
            elif frozenset((a, b)) in conflicts:
                reason = "conflicting movements"
            else:
                continue
            loading_conflicts.append({"stage": stage.id, "a": a, "b": b, "reason": reason})

    return {"window_h": window, "matrix": matrix, "ranked": ranked,
            "loading_conflicts": loading_conflicts}


def validate_junction(junction: Junction) -> list[str]:
    """Schema errors for a junction definition (empty list when valid)."""
    errors: list[str] = []
    if not junction.id:
        errors.append("junction id must be non-empty")
    if not junction.approaches:
        errors.append("junction has no approaches")
    if not junction.stages:
        errors.append("junction has no stages")
    if junction.lost_time_s < 0:
        errors.append("lost_time_s must be >= 0")
    if junction.cycle_s is not None and junction.cycle_s <= 0:
        errors.append("cycle_s must be positive when set")

    seen = set()
    for approach in junction.approaches:
        if approach.id in seen:
            errors.append(f"duplicate approach id '{approach.id}'")
        seen.add(approach.id)
        if approach.flow_vph < 0:
            errors.append(f"approach '{approach.id}': flow_vph must be >= 0")
        if approach.saturation_vph <= 0:
            errors.append(f"approach '{approach.id}': saturation_vph must be > 0")
        if approach.lanes < 1:
            errors.append(f"approach '{approach.id}': lanes must be >= 1")
        if not 0.0 <= approach.bus_share <= 1.0:
            errors.append(f"approach '{approach.id}': bus_share must be within 0-1")
        if approach.pedestrian_crossing_m < 0:
            errors.append(f"approach '{approach.id}': pedestrian_crossing_m must be >= 0")
    for approach in junction.approaches:
        for other in approach.conflicting_with:
            if other == approach.id:
                errors.append(f"approach '{approach.id}': cannot conflict with itself")
            elif other not in seen:
                errors.append(f"approach '{approach.id}': conflicting_with unknown '{other}'")

    served = set()
    stage_ids = set()
    for stage in junction.stages:
        if stage.id in stage_ids:
            errors.append(f"duplicate stage id '{stage.id}'")
        stage_ids.add(stage.id)
        if stage.min_green_s < 0:
            errors.append(f"stage '{stage.id}': min_green_s must be >= 0")
        if not stage.movements:
            errors.append(f"stage '{stage.id}': serves no movements")
        for movement in stage.movements:
            if movement not in seen:
                errors.append(f"stage '{stage.id}': unknown approach '{movement}'")
            else:
                served.add(movement)
    for approach in junction.approaches:
        if approach.id not in served:
            errors.append(f"approach '{approach.id}' is served by no stage")

    if junction.cycle_s is not None and junction.cycle_s > 0:
        available = junction.cycle_s - junction.lost_time_s * len(junction.stages)
        if available < sum(max(stage.min_green_s, 0.0) for stage in junction.stages):
            errors.append("minimum green times exceed cycle minus lost time")
    return errors


def junction_from_dict(data: dict) -> Junction:
    """Build a :class:`Junction` from a scenario-style JSON object.

    ``{"id", "lost_time_s", "cycle_s", "approaches": [{"id", "flow_vph",
    "saturation_vph", "lanes", "bus_share", "pedestrian_crossing_m",
    "conflicting_with"}], "stages": [{"id", "movements", "min_green_s"}]}``
    """
    if not isinstance(data, dict):
        raise ValueError("junction input must be an object")
    approaches = [
        Approach(
            id=str(a["id"]),
            flow_vph=float(a.get("flow_vph", 0.0)),
            saturation_vph=float(a["saturation_vph"]),
            lanes=int(a.get("lanes", 1)),
            bus_share=float(a.get("bus_share", 0.0)),
            pedestrian_crossing_m=float(a.get("pedestrian_crossing_m", 0.0)),
            conflicting_with=tuple(str(x) for x in a.get("conflicting_with", ())),
        )
        for a in data.get("approaches", [])
    ]
    stages = [
        SignalStage(id=str(s["id"]),
                    movements=tuple(str(m) for m in s.get("movements", ())),
                    min_green_s=float(s.get("min_green_s", 8.0)))
        for s in data.get("stages", [])
    ]
    cycle = data.get("cycle_s")
    return Junction(id=str(data.get("id", "junction")), approaches=approaches,
                    stages=stages, lost_time_s=float(data.get("lost_time_s", 5.0)),
                    cycle_s=float(cycle) if cycle is not None else None)


def analyse_junction(junction: Junction, bus_share=None, window_h: float = 1.0) -> dict:
    """Full junction report: timing, simulation, bus, crossing and conflicts.

    Raises ``ValueError`` with the schema errors when the junction is invalid.
    """
    errors = validate_junction(junction)
    if errors:
        raise ValueError("; ".join(errors))
    timing = webster_timing(junction)
    simulation = simulate_junction(junction)
    return {
        "id": junction.id,
        "timing": timing,
        "simulation": simulation,
        "bus": bus_delay(junction, simulation, bus_share),
        "crossing": crossing_time(junction, timing),
        "conflicts": conflict_exposure(junction, window_h),
    }


def _cost_factor(delay_s: float, green_s: float) -> float:
    """Multiplier on free-flow cost: 1 + delay/green, floored at 1.

    The effective green is the only free-flow service time a junction knows
    (no link length is available here), so it is the time proxy.
    """
    if not math.isfinite(delay_s):
        return math.inf
    return max(1.0 + delay_s / max(green_s, 1.0), 1.0)


def approach_capacity(junction: Junction, timing: dict | None = None) -> dict:
    """Capacity, delay and assignment cost factor for every approach.

    Returns ``{approach_id: {"capacity_vph", "flow_vph",
    "degree_of_saturation", "delay_s", "cost_factor"}}``.  ``cost_factor``
    (>= 1) multiplies a free-flow link cost in assignment.  The reported
    ``degree_of_saturation`` is the raw flow/capacity ratio: only the delay
    formula caps it, so oversaturation stays visible.
    """
    timing = timing or webster_timing(junction)
    cycle = timing["cycle_s"]
    rows = {}
    for approach in junction.approaches:
        approach_id = approach.id
        flow = _flow(approach)
        capacity = timing["capacity_vph"][approach_id]
        green = timing["green_by_approach"][approach_id]
        degree = flow / capacity if capacity > 0 else (math.inf if flow > 0 else 0.0)
        delay = _control_delay(flow, capacity, cycle, green)
        rows[approach_id] = {
            "capacity_vph": capacity,
            "flow_vph": flow,
            "degree_of_saturation": degree,
            "delay_s": delay,
            "cost_factor": _cost_factor(delay, green),
        }
    return rows


def capacity_restraint(junction: Junction, arrivals_vph: dict[str, float] | None = None,
                       max_iter: int = 20, tol: float = 1e-3) -> dict:
    """Iterate served flows to a capacity-restraint fixed point.

    Each approach serves ``v = min(demand, capacity / cost_factor(v))``: delay
    raises the cost factor, which restrains the effective capacity, which
    lowers the flow, which lowers delay.  The damped update
    ``v <- (v + target) / 2`` is iterated until it moves by at most ``tol``
    veh/h (or ``max_iter`` is reached; ``converged`` says which).

    Delay is measured on the served flow.  ``degree_of_saturation`` uses the
    raw demand/capacity ratio and ``oversaturated`` flags demand above
    capacity, where queues keep growing beyond what this fixed point models.
    """
    timing = webster_timing(junction)
    cycle = timing["cycle_s"]
    capacity = timing["capacity_vph"]
    green = timing["green_by_approach"]
    arrivals = dict(arrivals_vph or {})
    demand = {a.id: max(float(arrivals.get(a.id, a.flow_vph)), 0.0)
              for a in junction.approaches}
    served = {aid: (min(flow, capacity[aid]) if capacity[aid] > 0 else 0.0)
              for aid, flow in demand.items()}

    iterations, converged = 0, False
    for iterations in range(1, max(int(max_iter), 0) + 1):
        target = {}
        for aid, flow in demand.items():
            if capacity[aid] <= 0:
                target[aid] = 0.0
                continue
            delay = _control_delay(served[aid], capacity[aid], cycle, green[aid])
            target[aid] = min(flow, capacity[aid] / _cost_factor(delay, green[aid]))
        delta = max((abs(target[aid] - served[aid]) for aid in served), default=0.0)
        served = {aid: 0.5 * served[aid] + 0.5 * target[aid] for aid in served}
        if delta <= tol:
            converged = True
            break

    rows, total_delay = {}, 0.0
    for approach in junction.approaches:
        aid = approach.id
        delay = _control_delay(served[aid], capacity[aid], cycle, green[aid])
        factor = _cost_factor(delay, green[aid])
        rows[aid] = {
            "demand_vph": demand[aid],
            "assigned_vph": served[aid],
            "capacity_vph": capacity[aid],
            "effective_capacity_vph": capacity[aid] / factor if capacity[aid] > 0 else 0.0,
            "degree_of_saturation": (demand[aid] / capacity[aid] if capacity[aid] > 0
                                      else (math.inf if demand[aid] > 0 else 0.0)),
            "delay_s": delay,
            "cost_factor": factor,
            "oversaturated": demand[aid] > capacity[aid],
        }
        total_delay += served[aid] * delay
    return {
        "approaches": rows,
        "iterations": iterations,
        "converged": converged,
        "total_delay_veh_h": total_delay / 3600.0,
        "oversaturated": any(row["oversaturated"] for row in rows.values()),
    }


def apply_capacity_restraint(links: Sequence, factors: dict[str, float]) -> list:
    """Return NEW links with ``t0`` multiplied by each approach's cost factor.

    ``factors`` maps approach id to ``cost_factor``; a link is matched by its
    id first, then by its head node (the approach feeding the junction), and
    unmatched links keep a factor of 1.  ``t0`` is scaled rather than capacity
    divided because ``cost_factor`` is a travel-time ratio; the physical
    capacity is left untouched so the BPR curve keeps its meaning.  Factors
    below 1 are treated as 1: a junction can only add delay.
    """
    from .assignment import Link  # lazy: assignment must not depend on junction

    restrained = []
    for link in links:
        factor = max(float(factors.get(link.id, factors.get(link.head, 1.0))), 1.0)
        restrained.append(replace(link, t0=link.t0 * factor))
    return restrained


# ---------------------------------------------------------------------------
# Unsignalised junctions: give-way (priority) streams and roundabout entries
# ---------------------------------------------------------------------------
# Tanner gap-acceptance defaults for a minor stream facing a major one: a
# 4.5 s critical gap and a 2.5 s follow-up headway (saturation 1,440 veh/h).
DEFAULT_CRITICAL_GAP_S, DEFAULT_FOLLOW_UP_S = 4.5, 2.5
# A bus is a heavy vehicle: it occupies about two car follow-up headways.
BUS_PCU = 2.0


def _share(value: float) -> float:
    """Clamp a share to 0-1."""
    return min(max(float(value), 0.0), 1.0)


def _degree(flow: float, capacity: float) -> float:
    """Raw v/c: 0 with no flow, infinite with no capacity, 0 at infinite capacity."""
    if flow <= 0:
        return 0.0
    if capacity <= 0:
        return math.inf
    return flow / capacity  # flow / inf is 0: no conflict means no saturation


def gap_acceptance_capacity(major_vph: float,
                            critical_gap_s: float = DEFAULT_CRITICAL_GAP_S,
                            follow_up_s: float = DEFAULT_FOLLOW_UP_S) -> float:
    """Minor-stream capacity (veh/h) by Tanner's gap-acceptance formula.

    ``c = q * exp(-q * t_c / 3600) / (1 - exp(-q * t_f / 3600))`` with ``q``
    the conflicting major flow (veh/h), ``t_c`` the critical gap and ``t_f``
    the follow-up headway. As ``q`` falls to zero the capacity tends to the
    saturation flow ``3600 / t_f``; with no conflict it is unbounded.
    """
    q = max(float(major_vph), 0.0)
    tc, tf = float(critical_gap_s), float(follow_up_s)
    if tc <= 0 or tf <= 0:
        raise ValueError("critical gap and follow-up headway must be positive")
    if q == 0:
        return math.inf
    return q * math.exp(-q * tc / 3600.0) / (1.0 - math.exp(-q * tf / 3600.0))


def give_way_delay(flow_vph: float, capacity_vph: float, period_h: float = 0.25) -> float:
    """HCM average control delay (s/veh) at a give-way line or roundabout entry.

    ``d = 3600/c + 900T[(x-1) + sqrt((x-1)^2 + (3600/c)x/(450T))] + 5*min(x, 1)``
    with ``x = v/c`` and ``T`` the analysis period in hours. Zero when there is
    no flow or no conflict; infinite when the stream has no capacity at all.
    """
    flow = max(float(flow_vph), 0.0)
    if flow == 0:
        return 0.0
    if not math.isfinite(capacity_vph):
        return 0.0
    if capacity_vph <= 0:
        return math.inf
    x = flow / capacity_vph
    t = max(float(period_h), 0.01)
    term = math.sqrt((x - 1.0) ** 2 + 3600.0 / capacity_vph * x / (450.0 * t))
    return 3600.0 / capacity_vph + 900.0 * t * (x - 1.0 + term) + 5.0 * min(x, 1.0)


def give_way_approach(flow_vph: float, conflicting_vph: float,
                      critical_gap_s: float = DEFAULT_CRITICAL_GAP_S,
                      follow_up_s: float = DEFAULT_FOLLOW_UP_S,
                      period_h: float = 0.25,
                      bus_share: float = 0.0,
                      bus_pcu: float = BUS_PCU) -> dict:
    """Capacity, v/c, delay, queue and LOS for one give-way stream.

    ``bus_share`` adds a ``bus`` row for the buses in the stream: their
    effective follow-up headway is ``follow_up_s * bus_pcu`` (a bus needs a
    longer clearance than a car), so they get their own capacity and delay
    alongside the general-traffic figures.
    """
    capacity = gap_acceptance_capacity(conflicting_vph, critical_gap_s, follow_up_s)
    flow = max(float(flow_vph), 0.0)
    degree = _degree(flow, capacity)
    delay = give_way_delay(flow, capacity, period_h)

    share = _share(bus_share)
    bus_flow = flow * share
    bus_follow_up = float(follow_up_s) * float(bus_pcu)
    bus_capacity = gap_acceptance_capacity(conflicting_vph, critical_gap_s, bus_follow_up)
    bus_delay = give_way_delay(bus_flow, bus_capacity, period_h)
    return {
        "flow_vph": flow, "conflicting_vph": max(float(conflicting_vph), 0.0),
        "critical_gap_s": float(critical_gap_s), "follow_up_s": float(follow_up_s),
        "capacity_vph": capacity, "degree_of_saturation": degree,
        "delay_s": delay, "queue_veh": flow * delay / 3600.0 if math.isfinite(delay) else math.inf,
        "los": _los(delay) if math.isfinite(delay) else "F",
        "bus": {
            "bus_share": share, "bus_flow_vph": bus_flow,
            "follow_up_s": bus_follow_up, "capacity_vph": bus_capacity,
            "degree_of_saturation": _degree(bus_flow, bus_capacity),
            "delay_s": bus_delay,
            "queue_veh": (bus_flow * bus_delay / 3600.0
                          if math.isfinite(bus_delay) else math.inf),
            "los": _los(bus_delay) if math.isfinite(bus_delay) else "F",
        },
    }


def bus_priority(flow_vph: float, conflicting_vph: float, bus_share: float,
                 critical_gap_s: float = DEFAULT_CRITICAL_GAP_S,
                 follow_up_s: float = DEFAULT_FOLLOW_UP_S,
                 period_h: float = 0.25,
                 bus_pcu: float = BUS_PCU) -> dict:
    """Bus lane/gate at a give-way line: bus delay with and without priority.

    Without priority a bus queues behind everyone, so it sees the delay of the
    whole minor flow against the general capacity.  A bus lane or gate gives
    buses their own stream: its capacity comes only from the conflicting major
    flow (no car queue ahead), using the bus follow-up headway.  General
    traffic keeps the car capacity and its flow drops by the buses.
    ``delay_saving_s`` is the bus delay removed by the priority.
    """
    flow = max(float(flow_vph), 0.0)
    share = _share(bus_share)
    bus_flow = flow * share
    general_flow = flow - bus_flow
    general_capacity = gap_acceptance_capacity(conflicting_vph, critical_gap_s, follow_up_s)
    bus_capacity = gap_acceptance_capacity(conflicting_vph, critical_gap_s,
                                           float(follow_up_s) * float(bus_pcu))
    # No buses means nothing to delay or save.
    without = give_way_delay(flow, general_capacity, period_h) if bus_flow > 0 else 0.0
    with_priority = give_way_delay(bus_flow, bus_capacity, period_h)
    return {
        "bus_share": share,
        "bus_flow_vph": bus_flow,
        "general_flow_vph": general_flow,
        "general_capacity_vph": general_capacity,
        "general_delay_s": give_way_delay(general_flow, general_capacity, period_h),
        "bus_capacity_vph": bus_capacity,
        "bus_delay_without_priority_s": without,
        "bus_delay_with_priority_s": with_priority,
        "delay_saving_s": without - with_priority,
    }


def roundabout(entries: dict[str, float], circulating: dict[str, float] | None = None,
               critical_gap_s: float = DEFAULT_CRITICAL_GAP_S,
               follow_up_s: float = DEFAULT_FOLLOW_UP_S) -> dict:
    """Entry analysis for each arm of a single-lane roundabout.

    Circulating flow at an entry is the sum of the other entries unless an
    explicit ``circulating`` map is given (for example from an O-D turning
    matrix, which is more accurate because it nets out exiting traffic).
    """
    flows = {str(arm): max(float(value), 0.0) for arm, value in entries.items()}
    total = sum(flows.values())
    rows = {}
    for arm, flow in flows.items():
        opposing = ((circulating or {}).get(arm)
                    if circulating and arm in circulating else total - flow)
        rows[arm] = give_way_approach(flow, float(opposing), critical_gap_s, follow_up_s)
    return {"entries": rows,
            "total_entry_vph": total,
            "max_degree_of_saturation": max((r["degree_of_saturation"] for r in rows.values()),
                                            default=0.0)}

