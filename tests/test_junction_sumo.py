"""SUMO junction connector: XML structure, round-trip and disk I/O."""

import xml.etree.ElementTree as ET

import pytest

from imperialtag.junction import (Approach, Junction, SignalStage, webster_timing,
                                  validate_junction)
from imperialtag.junction_sumo import (DEFAULT_SUMO_SATURATION_VPH, export_sumo,
                                      import_sumo, read_sumo, roundtrip_loss,
                                      write_sumo)


def _junction() -> Junction:
    return Junction(
        id="monument",
        approaches=[
            Approach("kw_n", flow_vph=650, saturation_vph=1800, lanes=2,
                     bus_share=0.08, pedestrian_crossing_m=12.0,
                     conflicting_with=("kw_s", "fish_e")),
            Approach("kw_s", flow_vph=600, saturation_vph=1800, lanes=2,
                     bus_share=0.10, pedestrian_crossing_m=12.0,
                     conflicting_with=("kw_n",)),
            Approach("fish_e", flow_vph=300, saturation_vph=1800, lanes=1,
                     bus_share=0.05, pedestrian_crossing_m=9.0,
                     conflicting_with=("kw_n",)),
        ],
        stages=[SignalStage("kw", ("kw_n", "kw_s"), 12.0),
                SignalStage("fish", ("fish_e",), 8.0)],
        lost_time_s=5.0, cycle_s=90.0)


# ---------------------------------------------------------------------------
# Export structure
# ---------------------------------------------------------------------------
def test_export_documents_are_well_formed_and_referentially_consistent():
    files = export_sumo(_junction())
    assert set(files) == {"nodes", "edges", "connections", "tllogic", "routes"}
    roots = {key: ET.fromstring(files[key]) for key in files}

    node_ids = {node.get("id") for node in roots["nodes"].findall("node")}
    edge_ids = {edge.get("id") for edge in roots["edges"].findall("edge")}
    assert "center" in node_ids
    for edge in roots["edges"].findall("edge"):
        assert edge.get("from") in node_ids, edge.get("id")
        assert edge.get("to") in node_ids, edge.get("id")
    for connection in roots["connections"].findall("connection"):
        assert connection.get("from") in edge_ids, connection.get("from")
        assert connection.get("to") in edge_ids, connection.get("to")

    tl = roots["tllogic"].find("tlLogic")
    phases = tl.findall("phase")
    state_length = max(len(phase.get("state", "")) for phase in phases)
    tl_connections = [c for c in roots["connections"].findall("connection")
                      if c.get("tl") is not None]
    assert state_length == len(tl_connections)
    assert all(len(phase.get("state", "")) == state_length for phase in phases)
    timing = webster_timing(_junction())
    assert sum(float(p.get("duration")) for p in phases) == pytest.approx(
        timing["cycle_s"], abs=1e-6)
    names = [p.get("name") for p in phases]
    assert names == ["kw", "kw_yellow", "fish", "fish_yellow"]


def test_conflicting_movements_share_a_conflict_edge():
    root = ET.fromstring(export_sumo(_junction())["connections"])
    targets: dict[str, set[str]] = {}
    for connection in root.findall("connection"):
        target = connection.get("to", "")
        if target.startswith("conf_"):
            targets.setdefault(target, set()).add(connection.get("from", "")[:-3])
    pairs = {tuple(sorted(source)) for source in targets.values()}
    assert pairs == {("fish_e", "kw_n"), ("kw_n", "kw_s")}


def test_route_flows_split_general_and_bus():
    root = ET.fromstring(export_sumo(_junction())["routes"])
    flows = {(f.get("from"), f.get("type")): float(f.get("vehsPerHour"))
             for f in root.findall("flow")}
    assert flows[("kw_n_in", "general")] == pytest.approx(650 * 0.92)
    assert flows[("kw_n_in", "bus")] == pytest.approx(650 * 0.08)
    assert flows[("fish_e_in", "general")] == pytest.approx(300 * 0.95)


# ---------------------------------------------------------------------------
# Round-trip
# ---------------------------------------------------------------------------
def test_roundtrip_preserves_representable_fields():
    original = _junction()
    restored = import_sumo(export_sumo(original))
    assert restored.id == original.id
    by_id = {a.id: a for a in restored.approaches}
    assert set(by_id) == {a.id for a in original.approaches}
    for approach in original.approaches:
        other = by_id[approach.id]
        assert other.lanes == approach.lanes
        assert other.flow_vph == pytest.approx(approach.flow_vph, rel=1e-9)
        assert other.bus_share == pytest.approx(approach.bus_share, abs=1e-9)
        assert other.pedestrian_crossing_m == pytest.approx(
            approach.pedestrian_crossing_m, abs=1e-9)
        assert other.saturation_vph == pytest.approx(approach.saturation_vph)
        assert set(other.conflicting_with) == set(approach.conflicting_with)
    assert [stage.id for stage in restored.stages] == [
        stage.id for stage in original.stages]
    assert [stage.movements for stage in restored.stages] == [
        stage.movements for stage in original.stages]
    assert [stage.min_green_s for stage in restored.stages] == pytest.approx(
        [stage.min_green_s for stage in original.stages])
    assert restored.lost_time_s == pytest.approx(original.lost_time_s)
    assert restored.cycle_s == pytest.approx(original.cycle_s)
    assert roundtrip_loss(original, restored) == []
    assert webster_timing(restored)["green_by_stage"] == pytest.approx(
        webster_timing(original)["green_by_stage"])


def test_roundtrip_loss_reports_rebuilt_saturation():
    original = _junction()
    original.approaches[0].saturation_vph = 1600.0  # not the SUMO default
    restored = import_sumo(export_sumo(original))
    assert restored.approaches[0].saturation_vph == pytest.approx(
        DEFAULT_SUMO_SATURATION_VPH)
    losses = roundtrip_loss(original, restored)
    assert any("saturation_vph" in line for line in losses)


def test_roundtrip_loss_notes_generated_cycle():
    original = _junction()
    original.cycle_s = None
    restored = import_sumo(export_sumo(original))
    assert restored.cycle_s == pytest.approx(webster_timing(original)["cycle_s"])
    assert any("cycle_s" in line for line in roundtrip_loss(original, restored))


# ---------------------------------------------------------------------------
# Disk I/O and validation
# ---------------------------------------------------------------------------
def test_write_and_read_sumo_on_disk(tmp_path):
    written = write_sumo(_junction(), tmp_path, name="monument")
    for key in ("nodes", "edges", "connections", "tllogic", "routes",
                "netccfg", "sumocfg"):
        assert written[key].is_file(), key
    restored = read_sumo(tmp_path, "monument")
    assert restored.id == "monument"
    assert len(restored.approaches) == 3


def test_export_rejects_invalid_junction():
    bad = Junction(id="bad", approaches=[Approach("a", 100, 1800)],
                   stages=[SignalStage("s", ("missing",))])
    assert validate_junction(bad)
    with pytest.raises(ValueError):
        export_sumo(bad)


def test_import_rejects_missing_documents():
    with pytest.raises(ValueError):
        import_sumo({"nodes": "<nodes/>"})
