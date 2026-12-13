"""Regression tests for the second repository audit."""

import xml.etree.ElementTree as ET

import numpy as np
import pytest

from imperialtag.cba import build_sdi
from imperialtag.distribution import furness
from imperialtag.junction import Approach, Junction, SignalStage
from imperialtag.junction_vissim import com_script, export_vissim, write_vissim
from imperialtag.model import run_model
from imperialtag.sdi import SDI_IMPACTS, sdi_a42


# ---------------------------------------------------------------------------
# Must fix
# ---------------------------------------------------------------------------
def test_tampered_cache_is_not_overwritten(tmp_path, monkeypatch):
    from imperialtag.data_pipeline import dataset_path, ensure_dataset, load_dataset

    monkeypatch.delenv("IMPERIALTAG_DATA", raising=False)
    ensure_dataset("stats19", root=tmp_path)
    path = dataset_path("stats19", tmp_path)
    path.write_text("USER DATA", encoding="utf-8")
    with pytest.raises(RuntimeError, match="checksum"):
        load_dataset("stats19", tmp_path)
    assert path.read_text(encoding="utf-8") == "USER DATA"
    ensure_dataset("stats19", force=True, root=tmp_path)
    assert path.read_text(encoding="utf-8") != "USER DATA"


def test_modelled_link_flows_reads_the_run_block(toy_scenario):
    from imperialtag.calibration import modelled_link_flows

    run = run_model(toy_scenario, use_osm=False)
    ids, flows = modelled_link_flows(run)
    assert ids == list(run["assignment"]["link_flows"])
    assert flows.tolist() == list(run["assignment"]["link_flows"].values())


def test_modelled_link_flows_requires_assignment(toy_scenario):
    from imperialtag.calibration import modelled_link_flows

    run = dict(run_model(toy_scenario, use_osm=False), assignment={"enabled": False})
    with pytest.raises(ValueError, match="no assignment link flows"):
        modelled_link_flows(run)


# ---------------------------------------------------------------------------
# Should fix
# ---------------------------------------------------------------------------
def test_furness_reports_convergence():
    seed = np.ones((2, 2))
    rows, cols = np.array([1.0, 1.0]), np.array([1.0, 1.0])
    assert furness(seed, rows, cols, tol=1e-12).converged is True
    assert furness(seed, rows, cols, max_iter=1, tol=0.0).converged is False


def test_bcr_probabilities_count_infinite_draws():
    from imperialtag.cba import _bcr_probabilities

    p1, p2 = _bcr_probabilities(np.array([0.5, 1.5, np.inf]))
    assert p1 == pytest.approx(2 / 3, abs=1e-4)
    assert p2 == pytest.approx(1 / 3, abs=1e-4)


def test_custom_sdi_group_is_assessed_neutrally():
    base = {impact: 1.0 for impact in SDI_IMPACTS}
    out = sdi_a42(base, fare_change_pct=6.0, groups=["Children"])
    assert out["scoping"]["carried_forward"]
    assert len(out["matrix"]) == 1


def test_no_trigger_skips_the_a42_assessment():
    out = sdi_a42({impact: 0.0 for impact in SDI_IMPACTS})
    assert out["screening"]["required"] is False
    assert out["scoping"]["carried_forward"] is False
    assert out["matrix"] == []
    assert out["distributional"]["by_impact"] == {}


def test_k_anonymity_reidentification_risk_is_the_mean_inverse_k():
    from imperialtag.data_fusion import k_anonymity

    stats = k_anonymity({"a": 1, "b": 100})
    assert stats["reid_risk_mean"] == pytest.approx((1.0 + 0.01) / 2, abs=1e-4)


def test_scenario_index_reads_each_file_once(tmp_path, monkeypatch):
    from pathlib import Path

    from imperialtag import web

    directory = tmp_path / "scenarios"
    directory.mkdir()
    (directory / "a_file.json").write_text('{"slug": "a", "name": "A"}', encoding="utf-8")
    (directory / "b_file.json").write_text('{"slug": "b", "name": "B"}', encoding="utf-8")
    monkeypatch.setenv("IMPERIALTAG_SCENARIOS", str(directory))
    web._SCENARIO_INDEX.clear()
    assert web._find_scenario("a").name == "a_file.json"

    original = Path.read_text
    calls = []

    def counting(self, *args, **kwargs):
        calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting)
    assert web._find_scenario("b").name == "b_file.json"
    assert calls == []


def test_vissim_com_script_is_valid_python_for_an_unusual_id():
    compile(com_script('x"; import os; #'), "<com>", "exec")


def _junction() -> Junction:
    return Junction(
        id="monument",
        approaches=[Approach("kw_n", 650, 1800, lanes=2, pedestrian_crossing_m=12.0),
                    Approach("fish_e", 300, 1600, lanes=1, pedestrian_crossing_m=9.0)],
        stages=[SignalStage("kw", ("kw_n",), 12.0),
                SignalStage("fish", ("fish_e",), 8.0)],
        lost_time_s=5.0, cycle_s=90.0)


def test_vissim_write_stays_inside_the_output_directory(tmp_path):
    written = write_vissim(_junction(), tmp_path, name="../escape")
    assert written
    assert all(path.parent == tmp_path for path in written.values())


def test_links_count_includes_crossings():
    network = ET.fromstring(export_vissim(_junction())["network"])
    links = network.find(".//Links")
    assert int(links.get("count")) == len(list(links))


# ---------------------------------------------------------------------------
# Nice to have
# ---------------------------------------------------------------------------
def test_mode_index_reports_a_missing_mode():
    from imperialtag.generalised_cost import MODES, mode_index

    assert mode_index("car") == MODES.index("car")
    with pytest.raises(ValueError, match="not in MODES"):
        mode_index("hovercraft")


def test_read_paths_do_not_create_directories(tmp_path, monkeypatch):
    from imperialtag.config import scenarios_dir
    from imperialtag.data_pipeline import data_dir

    monkeypatch.delenv("IMPERIALTAG_DATA", raising=False)
    monkeypatch.delenv("IMPERIALTAG_SCENARIOS", raising=False)
    assert data_dir(tmp_path) == tmp_path / "data" / "cache"
    assert scenarios_dir(tmp_path) == tmp_path / "scenarios"
    assert not (tmp_path / "data").exists()
    assert not (tmp_path / "scenarios").exists()


def test_one_shared_gini():
    from imperialtag.cba import gini as cba_gini
    from imperialtag.distributional import gini
    from imperialtag.safety import gini as safety_gini

    assert cba_gini is gini is safety_gini


def test_metric_rows_keep_fractional_scores():
    from imperialtag.healthy_streets import evaluate_healthy_streets

    scores = {str(metric): 1.5 for metric in range(1, 32)}
    result = evaluate_healthy_streets(
        {"metrics": {"existing": scores, "proposed": scores}})
    assert result["metrics"][0]["existing_score"] == 1.5
    assert result["metrics"][0]["proposed_score"] == 1.5


def test_build_sdi_still_has_the_legacy_matrix():
    result = build_sdi(1.8, 4.0, 1.0, -5.0, 3.0, [])
    assert len(result["matrix"]) == 7
    assert result["a42"]["matrix"] == result["matrix"]
