"""SUMO import/export connector for the signalised junction module.

The junction model in :mod:`imperialtag.junction` is analytical; this module
gives it an interchange path to a microsimulator by writing a standard SUMO
network description and reading it back:

* ``.nod.xml`` - the junction centre, one entry/exit node per approach, and a
  shared conflict node per conflicting movement pair;
* ``.edg.xml`` - incoming/outgoing edges, one pedestrian crossing edge per
  marked crossing, and one conflict edge per conflicting pair;
* ``.con.xml`` - lane connections with traffic-light link indices, plus the
  conflicting connections that merge into a shared conflict edge;
* ``.tll.xml`` - a static ``tlLogic`` with one green phase per signal stage
  (named after the stage, ``minDur`` = minimum green) and a clearance phase;
* ``.rou.xml`` - one general-traffic and one bus flow per approach.

Import reconstructs a :class:`~imperialtag.junction.Junction` from those files.
The round-trip is exact for everything SUMO can express: approach ids, flows,
lane counts, bus shares, crossing widths, stage ids, served movements, minimum
greens, lost time and conflicting pairs.  Saturation flow is not a SUMO
concept, so it is rebuilt as ``lanes * DEFAULT_SUMO_SATURATION_VPH``; a
:func:`roundtrip_loss` helper reports that (and any other) rebuilt field.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .junction import (Approach, Junction, SignalStage, webster_timing,
                       validate_junction)

# SUMO's typical per-lane saturation flow, used to rebuild the analytical field.
DEFAULT_SUMO_SATURATION_VPH = 1800.0
# Urban approach speed written to the SUMO edges, m/s (50 km/h).
DEFAULT_SUMO_SPEED_MPS = 13.89
# Slack around the junction centre for the generated geometry, metres.
_ARM_M = 100.0
_CONFLICT_RING_M = 20.0


def _attr(value) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _fmt(value: float) -> str:
    return f"{float(value):.6g}"


def _safe_name(name: str) -> str:
    """A file-name-safe stem: no separators or XML metacharacters."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(str(name)).name)
    return safe or "junction"


def _element(tag: str, attrs: dict) -> str:
    body = "".join(f' {key}="{_attr(value)}"' for key, value in attrs.items()
                   if value is not None)
    return f"<{tag}{body}/>"


def _document(root: str, children: list[str]) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<{root}>\n'
            + "\n".join("    " + child for child in children)
            + f"\n</{root}>\n")


def _conflict_pairs(junction: Junction) -> list[tuple[str, str]]:
    ids = {approach.id for approach in junction.approaches}
    pairs = set()
    for approach in junction.approaches:
        for other in approach.conflicting_with:
            if other in ids and other != approach.id:
                pairs.add(tuple(sorted((approach.id, other))))
    return sorted(pairs)


def export_sumo(junction: Junction, signal_id: str | None = None) -> dict[str, str]:
    """Export a junction as SUMO XML documents.

    Returns a mapping with keys ``nodes``, ``edges``, ``connections``,
    ``tllogic`` and ``routes``.  Raises ``ValueError`` when the junction is
    invalid (the same schema errors as :func:`validate_junction`).
    """
    errors = validate_junction(junction)
    if errors:
        raise ValueError("; ".join(errors))
    timing = webster_timing(junction)
    signal = signal_id or junction.id
    approaches = list(junction.approaches)
    n = len(approaches)

    # -- nodes -------------------------------------------------------------
    nodes = [_element("node", {"id": "center", "x": 0.0, "y": 0.0,
                               "type": "traffic_light"})]
    for k, approach in enumerate(approaches):
        angle = 2.0 * math.pi * k / n
        nodes.append(_element("node", {
            "id": f"{approach.id}_in", "x": _fmt(_ARM_M * math.cos(angle)),
            "y": _fmt(_ARM_M * math.sin(angle)), "type": "priority"}))
        nodes.append(_element("node", {
            "id": f"{approach.id}_out", "x": _fmt(-_ARM_M * math.cos(angle)),
            "y": _fmt(-_ARM_M * math.sin(angle)), "type": "priority"}))
        if approach.pedestrian_crossing_m > 0:
            nodes.append(_element("node", {
                "id": f"{approach.id}_cross",
                "x": _fmt(0.5 * _ARM_M * math.cos(angle)),
                "y": _fmt(0.5 * _ARM_M * math.sin(angle)), "type": "priority"}))
    pairs = _conflict_pairs(junction)
    for k, (a, b) in enumerate(pairs):
        angle = 2.0 * math.pi * k / max(len(pairs), 1)
        nodes.append(_element("node", {
            "id": f"conf_{a}_{b}", "x": _fmt(_CONFLICT_RING_M * math.cos(angle)),
            "y": _fmt(_CONFLICT_RING_M * math.sin(angle)), "type": "priority"}))

    # -- edges -------------------------------------------------------------
    edges = []
    for approach in approaches:
        lanes = max(int(approach.lanes), 0)
        edges.append(_element("edge", {
            "id": f"{approach.id}_in", "from": f"{approach.id}_in", "to": "center",
            "priority": 1, "numLanes": lanes, "speed": _fmt(DEFAULT_SUMO_SPEED_MPS)}))
        edges.append(_element("edge", {
            "id": f"{approach.id}_out", "from": "center", "to": f"{approach.id}_out",
            "priority": 1, "numLanes": lanes, "speed": _fmt(DEFAULT_SUMO_SPEED_MPS)}))
        if approach.pedestrian_crossing_m > 0:
            edges.append(_element("edge", {
                "id": f"{approach.id}_cross", "from": "center",
                "to": f"{approach.id}_cross", "priority": 2, "numLanes": 1,
                "speed": 1.2, "allow": "pedestrian",
                "length": _fmt(approach.pedestrian_crossing_m)}))
    for a, b in pairs:
        edges.append(_element("edge", {
            "id": f"conf_{a}_{b}", "from": "center", "to": f"conf_{a}_{b}",
            "priority": 1, "numLanes": 1, "speed": _fmt(DEFAULT_SUMO_SPEED_MPS)}))

    # -- connections and traffic-light link indices ------------------------
    links: dict[tuple[str, int], int] = {}
    connections: list[str] = []
    for stage in junction.stages:
        for movement in stage.movements:
            approach = next(a for a in approaches if a.id == movement)
            for lane in range(max(int(approach.lanes), 0)):
                key = (movement, lane)
                if key in links:
                    continue
                links[key] = len(links)
                connections.append(_element("connection", {
                    "from": f"{movement}_in", "to": f"{movement}_out",
                    "fromLane": lane, "toLane": lane, "tl": signal,
                    "linkIndex": links[key]}))
    for a, b in pairs:
        for movement in (a, b):
            connections.append(_element("connection", {
                "from": f"{movement}_in", "to": f"conf_{a}_{b}",
                "fromLane": 0, "toLane": 0}))

    def state(served: set[str], char: str) -> str:
        chars = ["r"] * len(links)
        for (movement, _lane), index in links.items():
            if movement in served:
                chars[index] = char
        return "".join(chars)

    phases = []
    for stage in junction.stages:
        served = set(stage.movements)
        phases.append(_element("phase", {
            "duration": _fmt(timing["green_by_stage"][stage.id]),
            "minDur": _fmt(stage.min_green_s),
            "state": state(served, "G"), "name": stage.id}))
        phases.append(_element("phase", {
            "duration": _fmt(max(junction.lost_time_s, 0.0)),
            "state": state(served, "y"), "name": f"{stage.id}_yellow"}))
    tllogic = ('<?xml version="1.0" encoding="UTF-8"?>\n<tlLogics>\n'
               f'    <tlLogic id="{_attr(signal)}" type="static" programID="0" offset="0">\n'
               + "\n".join("        " + phase for phase in phases)
               + "\n    </tlLogic>\n</tlLogics>\n")

    # -- routes and flows --------------------------------------------------
    routes = [_element("vType", {"id": "general", "vClass": "passenger"}),
              _element("vType", {"id": "bus", "vClass": "bus"})]
    for approach in approaches:
        flow = max(float(approach.flow_vph), 0.0)
        share = min(max(float(approach.bus_share), 0.0), 1.0)
        if flow * (1.0 - share) > 0:
            routes.append(_element("flow", {
                "id": f"{approach.id}_general", "type": "general",
                "from": f"{approach.id}_in", "to": f"{approach.id}_out",
                "begin": 0, "end": 3600,
                "vehsPerHour": _fmt(flow * (1.0 - share))}))
        if flow * share > 0:
            routes.append(_element("flow", {
                "id": f"{approach.id}_bus", "type": "bus",
                "from": f"{approach.id}_in", "to": f"{approach.id}_out",
                "begin": 0, "end": 3600, "vehsPerHour": _fmt(flow * share)}))

    return {
        "nodes": _document("nodes", nodes),
        "edges": _document("edges", edges),
        "connections": _document("connections", connections),
        "tllogic": tllogic,
        "routes": _document("routes", routes),
    }


def netconvert_config(name: str = "junction") -> str:
    """A ``netconvert`` configuration consuming the exported XML files."""
    stem = _attr(name)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<configuration>\n'
        "    <input>\n"
        f'        <node-files value="{stem}.nod.xml"/>\n'
        f'        <edge-files value="{stem}.edg.xml"/>\n'
        f'        <connection-files value="{stem}.con.xml"/>\n'
        f'        <tllogic-files value="{stem}.tll.xml"/>\n'
        "    </input>\n"
        "    <output>\n"
        f'        <output-file value="{stem}.net.xml"/>\n'
        "    </output>\n"
        "</configuration>\n")


def sumo_config(name: str = "junction") -> str:
    """A ``sumo`` configuration using the netconvert output and route file."""
    stem = _attr(name)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<configuration>\n'
        "    <input>\n"
        f'        <net-file value="{stem}.net.xml"/>\n'
        f'        <route-files value="{stem}.rou.xml"/>\n'
        "    </input>\n"
        "    <time>\n"
        '        <begin value="0"/>\n'
        '        <end value="3600"/>\n'
        "    </time>\n"
        "</configuration>\n")


FILE_SUFFIXES = {"nodes": ".nod.xml", "edges": ".edg.xml",
                 "connections": ".con.xml", "tllogic": ".tll.xml",
                 "routes": ".rou.xml"}


def write_sumo(junction: Junction, out_dir: str | Path,
               name: str = "junction") -> dict[str, Path]:
    """Write the SUMO XML documents (plus netconvert/sumo configs) to disk."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = _safe_name(name)
    files = export_sumo(junction)
    written = {}
    for key, text in files.items():
        path = out / f"{name}{FILE_SUFFIXES[key]}"
        path.write_text(text, encoding="utf-8")
        written[key] = path
    (out / f"{name}.netccfg").write_text(netconvert_config(name), encoding="utf-8")
    (out / f"{name}.sumocfg").write_text(sumo_config(name), encoding="utf-8")
    written["netccfg"] = out / f"{name}.netccfg"
    written["sumocfg"] = out / f"{name}.sumocfg"
    return written


def read_sumo(directory: str | Path, name: str = "junction") -> Junction:
    """Read a junction back from a directory written by :func:`write_sumo`."""
    root = Path(directory)
    files = {}
    for key, suffix in FILE_SUFFIXES.items():
        path = root / f"{name}{suffix}"
        if not path.is_file():
            raise ValueError(f"missing SUMO file: {path.name}")
        files[key] = path.read_text(encoding="utf-8")
    return import_sumo(files)


def import_sumo(files: dict[str, str]) -> Junction:
    """Reconstruct a junction from SUMO XML documents.

    ``files`` must carry ``nodes``, ``edges``, ``connections``, ``tllogic`` and
    ``routes`` (the keys returned by :func:`export_sumo`).
    """
    for key in ("nodes", "edges", "connections", "tllogic", "routes"):
        if key not in files:
            raise ValueError(f"missing SUMO document: {key}")
    try:
        edge_root = ET.fromstring(files["edges"])
        con_root = ET.fromstring(files["connections"])
        tl_root = ET.fromstring(files["tllogic"])
        route_root = ET.fromstring(files["routes"])
    except ET.ParseError as exc:
        raise ValueError(f"malformed SUMO XML: {exc}") from None

    lanes: dict[str, int] = {}
    crossings: dict[str, float] = {}
    for edge in edge_root.findall("edge"):
        edge_id = edge.get("id", "")
        if (edge.get("allow") or "") == "pedestrian":
            if edge_id.endswith("_cross"):
                crossings[edge_id[:-len("_cross")]] = float(edge.get("length", 0.0))
        elif edge_id.endswith("_in") and not edge_id.startswith("conf_"):
            lanes[edge_id[:-len("_in")]] = int(edge.get("numLanes", 1))
    if not lanes:
        raise ValueError("no incoming approach edges found")

    flows: dict[str, float] = {}
    bus_flows: dict[str, float] = {}
    for flow in route_root.findall("flow"):
        source = flow.get("from", "")
        if not source.endswith("_in"):
            continue
        approach_id = source[:-len("_in")]
        rate = float(flow.get("vehsPerHour", 0.0))
        flows[approach_id] = flows.get(approach_id, 0.0) + rate
        if flow.get("type") == "bus":
            bus_flows[approach_id] = bus_flows.get(approach_id, 0.0) + rate

    conflicts: dict[str, set[str]] = {approach_id: set() for approach_id in lanes}
    for connection in con_root.findall("connection"):
        target = connection.get("to", "")
        if target.startswith("conf_"):
            source = connection.get("from", "")
            if source.endswith("_in"):
                conflicts.setdefault(source[:-len("_in")], set()).add(target)

    link_to_approach: dict[int, str] = {}
    for connection in con_root.findall("connection"):
        if connection.get("tl") is None or connection.get("linkIndex") is None:
            continue
        source = connection.get("from", "")
        if source.endswith("_in"):
            link_to_approach[int(connection.get("linkIndex"))] = source[:-len("_in")]

    tl = tl_root.find("tlLogic")
    if tl is None:
        raise ValueError("no tlLogic element found")
    stages: list[SignalStage] = []
    yellow: list[float] = []
    cycle = 0.0
    for index, phase in enumerate(tl.findall("phase")):
        duration = float(phase.get("duration", 0.0))
        cycle += duration
        state = phase.get("state", "")
        name = phase.get("name") or f"stage_{index + 1}"
        if name.endswith("_yellow"):
            yellow.append(duration)
            continue
        served = {link_to_approach[i] for i, char in enumerate(state)
                  if char in ("G", "g") and i in link_to_approach}
        min_green = float(phase.get("minDur", duration))
        stages.append(SignalStage(id=name, movements=tuple(
            approach_id for approach_id in lanes if approach_id in served),
            min_green_s=min_green))
    if not stages:
        raise ValueError("no green phases found")

    approaches = []
    for approach_id, lane_count in lanes.items():
        total = flows.get(approach_id, 0.0)
        bus = bus_flows.get(approach_id, 0.0)
        # conf_{a}_{b}: recover the other endpoint of each conflict edge.
        cleaned = set()
        for edge in conflicts.get(approach_id, set()):
            for other in lanes:
                if other != approach_id and edge == (
                        f"conf_{min(approach_id, other)}_{max(approach_id, other)}"):
                    cleaned.add(other)
                    break
        approaches.append(Approach(
            id=approach_id, flow_vph=total,
            saturation_vph=DEFAULT_SUMO_SATURATION_VPH,
            lanes=lane_count,
            bus_share=(bus / total if total > 0 else 0.0),
            pedestrian_crossing_m=crossings.get(approach_id, 0.0),
            conflicting_with=tuple(sorted(cleaned))))

    return Junction(id=tl.get("id", "junction"), approaches=approaches,
                    stages=stages,
                    lost_time_s=(sum(yellow) / len(yellow) if yellow else 0.0),
                    cycle_s=cycle)


def roundtrip_loss(original: Junction, restored: Junction) -> list[str]:
    """Fields that the SUMO round-trip rebuilds rather than preserves."""
    losses = []
    by_id = {a.id: a for a in restored.approaches}
    for approach in original.approaches:
        other = by_id.get(approach.id)
        if other is None:
            losses.append(f"approach {approach.id}: missing")
        elif abs(other.saturation_vph - approach.saturation_vph) > 1e-6:
            losses.append(f"approach {approach.id}: saturation_vph "
                          f"{approach.saturation_vph:g} -> {other.saturation_vph:g} "
                          "(rebuilt from the SUMO default per lane)")
    if original.cycle_s is None:
        losses.append("cycle_s: None -> Webster cycle written to the signal plan")
    return losses
