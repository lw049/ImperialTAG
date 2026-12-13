"""VISSIM/Viswalk interchange connector for the signalised junction module.

VISSIM has no public XML network schema (its ``.inpx`` is a zipped ``.inp``
XML container driven through COM), so this connector defines a documented
interchange subset that maps one-to-one onto VISSIM COM objects:

* ``network`` XML - ``Link`` (in/out per approach, lanes, speed),
  ``PedestrianCrossing`` (Viswalk crossing width), ``ConflictArea`` (pairwise
  movement conflicts), ``SignalController`` with ``SignalGroup`` and
  ``SignalStage`` (stage green, minimum green, cycle, lost time);
* ``demand`` CSV - one ``VehicleInput`` row per approach (volume, bus share);
* ``com_script`` - a Python COM automation template (Windows + VISSIM +
  pywin32) that reads the two files and builds the network, signal controller
  and vehicle inputs in a running VISSIM instance.

Import reconstructs a :class:`~imperialtag.junction.Junction` from the XML and
CSV.  The round-trip is exact for everything the interchange expresses:
approach ids, flows, lanes, bus shares, crossing widths, stage ids and served
groups, minimum greens, cycle, lost time and conflict pairs.  Saturation flow
is a SUMO/VISSIM-independent analytical field, so it is rebuilt at
``DEFAULT_VISSIM_SATURATION_VPH`` and reported by :func:`roundtrip_loss`.
"""

from __future__ import annotations

import csv
import io
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .junction import (Approach, Junction, SignalStage, webster_timing,
                       validate_junction)

DEFAULT_VISSIM_SATURATION_VPH = 1800.0
DEFAULT_VISSIM_SPEED_MPS = 13.89
_ARM_M = 100.0


def _attr(value) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _fmt(value: float) -> str:
    return f"{float(value):.6g}"


def _safe_name(name: str) -> str:
    """A file-name-safe stem: no separators or XML/script metacharacters."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(str(name)).name)
    return safe or "junction"


def _element(tag: str, attrs: dict) -> str:
    body = "".join(f' {key}="{_attr(value)}"' for key, value in attrs.items()
                   if value is not None)
    return f"<{tag}{body}/>"


def _document(root: str, children: list[str], attrs: dict | None = None) -> str:
    head = "".join(f' {key}="{_attr(value)}"' for key, value in (attrs or {}).items())
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<{root}{head}>\n'
            + "\n".join("    " + child for child in children)
            + f"\n</{root}>\n")


def _fragment(tag: str, children: list[str], attrs: dict | None = None) -> str:
    """A nested element without the XML declaration."""
    head = "".join(f' {key}="{_attr(value)}"' for key, value in (attrs or {}).items())
    return (f"<{tag}{head}>\n"
            + "\n".join("    " + child for child in children)
            + f"\n</{tag}>")


def _conflict_pairs(junction: Junction) -> list[tuple[str, str]]:
    ids = {approach.id for approach in junction.approaches}
    pairs = set()
    for approach in junction.approaches:
        for other in approach.conflicting_with:
            if other in ids and other != approach.id:
                pairs.add(tuple(sorted((approach.id, other))))
    return sorted(pairs)


def export_vissim(junction: Junction, name: str | None = None) -> dict[str, str]:
    """Export a junction as a VISSIM interchange XML, demand CSV and COM script.

    ``name`` is the file stem the COM template will reference; it defaults to
    the junction id and is sanitised for use in file names and Python literals.
    """
    errors = validate_junction(junction)
    if errors:
        raise ValueError("; ".join(errors))
    name = _safe_name(name or junction.id)
    timing = webster_timing(junction)
    cycle = timing["cycle_s"]
    approaches = list(junction.approaches)
    n = len(approaches)

    links: list[str] = []
    crossings: list[str] = []
    for k, approach in enumerate(approaches):
        angle = 2.0 * math.pi * k / n
        x, y = _ARM_M * math.cos(angle), _ARM_M * math.sin(angle)
        links.append(_element("Link", {
            "id": f"{approach.id}_in", "name": approach.id, "direction": "in",
            "lanes": int(approach.lanes), "length": _fmt(_ARM_M),
            "speed": _fmt(DEFAULT_VISSIM_SPEED_MPS),
            "x": _fmt(x), "y": _fmt(y)}))
        links.append(_element("Link", {
            "id": f"{approach.id}_out", "name": approach.id, "direction": "out",
            "lanes": int(approach.lanes), "length": _fmt(_ARM_M),
            "speed": _fmt(DEFAULT_VISSIM_SPEED_MPS),
            "x": _fmt(-x), "y": _fmt(-y)}))
        if approach.pedestrian_crossing_m > 0:
            crossings.append(_element("PedestrianCrossing", {
                "id": f"{approach.id}_cross", "link": f"{approach.id}_in",
                "width": _fmt(approach.pedestrian_crossing_m)}))

    conflicts = [_element("ConflictArea", {"link1": f"{a}_in", "link2": f"{b}_in"})
                 for a, b in _conflict_pairs(junction)]

    signal_groups = []
    for approach in approaches:
        green = sum(timing["green_by_stage"][stage.id] for stage in junction.stages
                    if approach.id in stage.movements)
        signal_groups.append(_element("SignalGroup", {
            "id": approach.id, "green": _fmt(green),
            "minGreen": _fmt(_stage_min(junction, approach.id))}))
    stages = [_element("SignalStage", {
        "name": stage.id, "signalGroups": ";".join(stage.movements),
        "duration": _fmt(timing["green_by_stage"][stage.id]),
        "minGreen": _fmt(stage.min_green_s)}) for stage in junction.stages]
    controller = _fragment("SignalController", signal_groups + stages, {
        "id": junction.id, "cycle": _fmt(cycle), "offset": 0,
        "lostTime": _fmt(junction.lost_time_s)})

    network = _document("VissimJunction", [
        _fragment("Links", links + crossings,
                  {"count": len(links) + len(crossings)}),
        _fragment("ConflictAreas", conflicts, {"count": len(conflicts)}),
        controller,
    ], {"schema": "imperialtag.vissim/1", "id": junction.id})

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["link_id", "approach_id", "volume_vph", "bus_share"])
    for approach in approaches:
        writer.writerow([f"{approach.id}_in", approach.id,
                         _fmt(approach.flow_vph), _fmt(approach.bus_share)])

    return {"network": network, "demand": buffer.getvalue(),
            "com_script": com_script(name)}


def _stage_min(junction: Junction, approach_id: str) -> float:
    """Smallest minimum green among the stages serving an approach."""
    values = [stage.min_green_s for stage in junction.stages
              if approach_id in stage.movements]
    return min(values) if values else 0.0


def com_script(name: str = "junction") -> str:
    """A documented VISSIM COM template consuming the interchange files.

    Not executed by ImperialTAG: it needs Windows, a VISSIM licence and
    pywin32.  It is generated as text so the mapping from the interchange to
    COM objects is inspectable and editable.  ``name`` is emitted through
    ``repr`` so an unusual junction id cannot break or inject into the script.
    """
    network_file = f"{name}.xml"
    demand_file = f"{name}.demand.csv"
    return f'''"""VISSIM COM import template for the ImperialTAG junction connector.

Requirements: Windows, VISSIM installed, pywin32 (pip install pywin32).
Run from the directory holding the interchange XML and demand CSV.
"""
import csv
import xml.etree.ElementTree as ET
import win32com.client as win32

NETWORK = {network_file!r}
DEMAND = {demand_file!r}


def main():
    Vissim = win32.Dispatch("Vissim.Vissim")
    net = ET.parse(NETWORK).getroot()
    Vissim.Net.Links.AddLink()  # repeat per <Link> element
    links = {{}}
    for link in net.findall(".//Links/Link"):
        obj = Vissim.Net.Links.AddLink()
        obj.Name = link.get("id")
        obj.NumLanes = int(link.get("lanes", 1))
        obj.Length = float(link.get("length", 100.0))
        links[link.get("id")] = obj
    with open(DEMAND, newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            link = links[row["link_id"]]
            vi = Vissim.Net.VehicleInputs.AddVehicleInput()
            vi.Link = link
            vi.Volume = float(row["volume_vph"])
            # Bus share: split the volume across a bus vehicle composition.
            bus = float(row["bus_share"])
            if bus > 0:
                composition = Vissim.Net.VehicleCompositions.AddVehicleComposition()
                composition.SetRelativeFlows(1.0 - bus, bus)
                vi.VehicleComposition = composition
    controller = net.find(".//SignalController")
    sc = Vissim.Net.SignalControllers.AddSignalController()
    sc.CycleTime = float(controller.get("cycle"))
    sc.Offset = float(controller.get("offset", 0))
    for group in controller.findall("SignalGroup"):
        sg = sc.SignalGroups.AddSignalGroup()
        sg.Name = group.get("id")
    for stage in controller.findall("SignalStage"):
        st = sc.SignalStages.AddSignalStage()
        st.Name = stage.get("name")
        st.Duration = float(stage.get("duration"))
        for group_id in stage.get("signalGroups", "").split(";"):
            if group_id:
                st.SignalGroups.Add(group_id)
    for conflict in net.findall(".//ConflictAreas/ConflictArea"):
        area = Vissim.Net.ConflictAreas.AddConflictArea()
        area.Links.Add(links[conflict.get("link1")])
        area.Links.Add(links[conflict.get("link2")])
    Vissim.Simulation.RunContinuous()


if __name__ == "__main__":
    main()
'''


FILE_SUFFIXES = {"network": ".xml", "demand": ".demand.csv",
                 "com_script": "_vissim_com.py"}


def write_vissim(junction: Junction, out_dir: str | Path,
                 name: str = "junction") -> dict[str, Path]:
    """Write the VISSIM interchange XML, demand CSV and COM template to disk."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    name = _safe_name(name)
    written = {}
    for key, text in export_vissim(junction, name=name).items():
        path = out / f"{name}{FILE_SUFFIXES[key]}"
        path.write_text(text, encoding="utf-8")
        written[key] = path
    return written


def read_vissim(directory: str | Path, name: str = "junction") -> Junction:
    """Read a junction from a directory written by :func:`write_vissim`."""
    root = Path(directory)
    files = {}
    for key, suffix in FILE_SUFFIXES.items():
        if key == "com_script":
            continue
        path = root / f"{name}{suffix}"
        if not path.is_file():
            raise ValueError(f"missing VISSIM file: {path.name}")
        files[key] = path.read_text(encoding="utf-8")
    return import_vissim(files)


def import_vissim(files: dict[str, str]) -> Junction:
    """Reconstruct a junction from the VISSIM interchange XML and demand CSV."""
    if "network" not in files or "demand" not in files:
        raise ValueError("network and demand documents are required")
    try:
        network = ET.fromstring(files["network"])
    except ET.ParseError as exc:
        raise ValueError(f"malformed VISSIM XML: {exc}") from None

    link_lanes: dict[str, int] = {}
    approach_order: list[str] = []
    crossings: dict[str, float] = {}
    for link in network.findall(".//Links/Link"):
        if link.get("direction") != "in":
            continue
        approach_id = link.get("name") or link.get("id", "")
        link_lanes[link.get("id", "")] = int(link.get("lanes", 1))
        approach_order.append(approach_id)
    for crossing in network.findall(".//Links/PedestrianCrossing"):
        link_id = crossing.get("link", "")
        approach_id = next((a for a in approach_order
                            if link_id == f"{a}_in"), None)
        if approach_id is not None:
            crossings[approach_id] = float(crossing.get("width", 0.0))
    if not approach_order:
        raise ValueError("no incoming links found")

    conflicts: dict[str, set[str]] = {approach: set() for approach in approach_order}
    for area in network.findall(".//ConflictAreas/ConflictArea"):
        left = area.get("link1", "")[:-len("_in")] if area.get("link1", "").endswith("_in") else ""
        right = area.get("link2", "")[:-len("_in")] if area.get("link2", "").endswith("_in") else ""
        if left in conflicts and right in conflicts:
            conflicts[left].add(right)
            conflicts[right].add(left)

    flows: dict[str, float] = {}
    bus: dict[str, float] = {}
    reader = csv.DictReader(io.StringIO(files["demand"]))
    for row in reader:
        approach_id = row.get("approach_id") or row.get("link_id", "")[:-len("_in")]
        flows[approach_id] = flows.get(approach_id, 0.0) + float(row.get("volume_vph", 0.0))
        bus[approach_id] = bus.get(approach_id, 0.0) + float(row.get("bus_share", 0.0))

    controller = network.find(".//SignalController")
    if controller is None:
        raise ValueError("no SignalController element found")
    stages = [SignalStage(
        id=stage.get("name", f"stage_{index + 1}"),
        movements=tuple(m for m in (stage.get("signalGroups") or "").split(";") if m),
        min_green_s=float(stage.get("minGreen", stage.get("duration", 0.0))))
        for index, stage in enumerate(controller.findall("SignalStage"))]
    if not stages:
        raise ValueError("no SignalStage elements found")

    approaches = [Approach(
        id=approach_id,
        flow_vph=flows.get(approach_id, 0.0),
        saturation_vph=DEFAULT_VISSIM_SATURATION_VPH,
        lanes=link_lanes[f"{approach_id}_in"],
        bus_share=bus.get(approach_id, 0.0),
        pedestrian_crossing_m=crossings.get(approach_id, 0.0),
        conflicting_with=tuple(sorted(conflicts[approach_id])))
        for approach_id in approach_order]

    return Junction(id=network.get("id", controller.get("id", "junction")),
                    approaches=approaches, stages=stages,
                    lost_time_s=float(controller.get("lostTime", 0.0)),
                    cycle_s=float(controller.get("cycle", 0.0)))


def roundtrip_loss(original: Junction, restored: Junction) -> list[str]:
    """Fields that the VISSIM interchange rebuilds rather than preserves."""
    losses = []
    by_id = {a.id: a for a in restored.approaches}
    for approach in original.approaches:
        other = by_id.get(approach.id)
        if other is None:
            losses.append(f"approach {approach.id}: missing")
        elif abs(other.saturation_vph - approach.saturation_vph) > 1e-6:
            losses.append(f"approach {approach.id}: saturation_vph "
                          f"{approach.saturation_vph:g} -> {other.saturation_vph:g} "
                          "(rebuilt from the VISSIM default per lane)")
    if original.cycle_s is None:
        losses.append("cycle_s: None -> Webster cycle written to the signal controller")
    return losses
