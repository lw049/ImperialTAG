"""VISSIM/Viswalk interchange connector: XML/CSV structure, round-trip, disk I/O."""

import csv
import io
import xml.etree.ElementTree as ET

import pytest

from imperialtag.junction import (Approach, Junction, SignalStage, validate_junction,
                                  webster_timing)
from imperialtag.junction_vissim import (DEFAULT_VISSIM_SATURATION_VPH, com_script,
                                        export_vissim, import_vissim, read_vissim,
                                        roundtrip_loss, write_vissim)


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
def test_export_documents_are_well_formed_and_consistent():
    files = export_vissim(_junction())
    assert set(files) == {"network", "demand", "com_script"}
    network = ET.fromstring(files["network"])
    assert network.tag == "VissimJunction"
    assert network.get("id") == "monument"

    link_ids = {link.get("id") for link in network.findall(".//Links/Link")}
    assert "kw_n_in" in link_ids and "kw_n_out" in link_ids
    for crossing in network.findall(".//Links/PedestrianCrossing"):
        assert crossing.get("link") in link_ids
    for area in network.findall(".//ConflictAreas/ConflictArea"):
        assert area.get("link1") in link_ids
        assert area.get("link2") in link_ids

    controller = network.find(".//SignalController")
    group_ids = {group.get("id") for group in controller.findall("SignalGroup")}
    assert group_ids == {"kw_n", "kw_s", "fish_e"}
    stages = controller.findall("SignalStage")
    for stage in stages:
        assert set(stage.get("signalGroups").split(";")) <= group_ids
    timing = webster_timing(_junction())
    durations = sum(float(stage.get("duration")) for stage in stages)
    assert durations + len(stages) * 5.0 == pytest.approx(timing["cycle_s"], abs=1e-5)
    assert float(controller.get("cycle")) == pytest.approx(timing["cycle_s"])
    assert float(controller.get("lostTime")) == pytest.approx(5.0)


def test_conflict_areas_are_pairwise():
    network = ET.fromstring(export_vissim(_junction())["network"])
    pairs = {tuple(sorted((area.get("link1")[:-3], area.get("link2")[:-3])))
             for area in network.findall(".//ConflictAreas/ConflictArea")}
    assert pairs == {("fish_e", "kw_n"), ("kw_n", "kw_s")}


def test_demand_csv_has_one_row_per_approach():
    rows = list(csv.DictReader(io.StringIO(export_vissim(_junction())["demand"])))
    assert len(rows) == 3
    by_id = {row["approach_id"]: row for row in rows}
    assert float(by_id["kw_n"]["volume_vph"]) == pytest.approx(650.0)
    assert float(by_id["kw_n"]["bus_share"]) == pytest.approx(0.08)
    assert by_id["kw_n"]["link_id"] == "kw_n_in"


def test_com_script_documents_the_com_mapping():
    script = com_script("demo")
    for token in ("win32.Dispatch", "Vissim.Vissim", "AddLink",
                  "AddVehicleInput", "AddSignalController", "AddConflictArea",
                  "demo.xml", "demo.demand.csv"):
        assert token in script
    # The template is Python text the user will run under VISSIM: it must parse.
    compile(script, "vissim_com.py", "exec")


# ---------------------------------------------------------------------------
# Round-trip
# ---------------------------------------------------------------------------
def test_roundtrip_preserves_representable_fields():
    original = _junction()
    restored = import_vissim(export_vissim(original))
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
    assert [stage.id for stage in restored.stages] == [s.id for s in original.stages]
    assert [stage.movements for stage in restored.stages] == [
        s.movements for s in original.stages]
    assert [stage.min_green_s for stage in restored.stages] == pytest.approx(
        [s.min_green_s for s in original.stages])
    assert restored.lost_time_s == pytest.approx(original.lost_time_s)
    assert restored.cycle_s == pytest.approx(original.cycle_s)
    assert roundtrip_loss(original, restored) == []


def test_roundtrip_loss_reports_rebuilt_saturation():
    original = _junction()
    original.approaches[0].saturation_vph = 1600.0
    restored = import_vissim(export_vissim(original))
    assert restored.approaches[0].saturation_vph == pytest.approx(
        DEFAULT_VISSIM_SATURATION_VPH)
    assert any("saturation_vph" in line for line in roundtrip_loss(original, restored))


def test_roundtrip_loss_notes_generated_cycle():
    original = _junction()
    original.cycle_s = None
    restored = import_vissim(export_vissim(original))
    assert restored.cycle_s == pytest.approx(webster_timing(original)["cycle_s"])
    assert any("cycle_s" in line for line in roundtrip_loss(original, restored))


# ---------------------------------------------------------------------------
# Disk I/O and validation
# ---------------------------------------------------------------------------
def test_write_and_read_vissim_on_disk(tmp_path):
    written = write_vissim(_junction(), tmp_path, name="monument")
    for key in ("network", "demand", "com_script"):
        assert written[key].is_file(), key
    restored = read_vissim(tmp_path, "monument")
    assert restored.id == "monument"
    assert len(restored.approaches) == 3


def test_export_rejects_invalid_junction():
    bad = Junction(id="bad", approaches=[Approach("a", 100, 1800)],
                   stages=[SignalStage("s", ("missing",))])
    assert validate_junction(bad)
    with pytest.raises(ValueError):
        export_vissim(bad)


def test_import_rejects_missing_documents():
    with pytest.raises(ValueError):
        import_vissim({"network": "<VissimJunction/>"})
