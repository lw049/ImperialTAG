"""End-to-end count calibration: count-file loading, GEH and scale factor."""

import json

import numpy as np
import pytest

from imperialtag.calibration import (calibrate_counts, estimate_od_from_counts,
                                    load_count_file, modelled_link_flows,
                                    pivot_matrix, validation_markdown)
from imperialtag.cli import main
from imperialtag.config import load_scenario
from imperialtag.model import run_model
from imperialtag.validation import validate_counts


def _observed_records(run: dict, multiplier: float = 1.1, limit: int = 5) -> list[dict]:
    ids, flows = modelled_link_flows(run)
    pairs = [(link, flow) for link, flow in zip(ids, flows, strict=True) if flow > 0][:limit]
    return [{"link_id": link, "count": flow * multiplier,
             "period": "am_peak", "minutes": 60} for link, flow in pairs]


# ---------------------------------------------------------------------------
# Count file loading
# ---------------------------------------------------------------------------
def test_load_count_file_derives_link_ids(tmp_path):
    path = tmp_path / "counts.json"
    path.write_text(json.dumps({"counts": [
        {"origin": "z0", "destination": "z1", "count": 100},
        {"link_id": "z1->z2", "count": 50},
    ]}), encoding="utf-8")
    records = load_count_file(path)
    assert records[0]["link_id"] == "z0->z1"
    assert records[1]["link_id"] == "z1->z2"


def test_load_count_file_accepts_a_bare_list(tmp_path):
    path = tmp_path / "counts.json"
    path.write_text(json.dumps([{"link_id": "a->b", "count": 3}]), encoding="utf-8")
    assert load_count_file(path)[0]["link_id"] == "a->b"


def test_load_count_file_rejects_bad_shape(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"nope": 1}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_count_file(path)


# ---------------------------------------------------------------------------
# End-to-end calibration
# ---------------------------------------------------------------------------
def test_calibrate_counts_matches_links_and_reports_geh(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    records = _observed_records(run)
    report = calibrate_counts(toy_scenario, records, scale=True)

    assert report["scenario"] == "toy"
    assert report["links_matched"] == len(records)
    assert report["links_unmatched"] == []
    assert report["validation"]["count"] == len(records)
    assert all(row["geh"] >= 0 for row in report["validation"]["rows"])
    # Observed is 1.1x modelled, so the least-squares factor is ~1.1 and
    # the scaled fit must beat the raw fit.
    assert report["scale"]["factor"] == pytest.approx(1.1, rel=0.05)
    assert report["scale"]["validation"]["rmse"] < report["validation"]["rmse"]


def test_calibrate_counts_reports_unmatched_links(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    records = _observed_records(run, limit=2) + [{"link_id": "nope->nope", "count": 10}]
    report = calibrate_counts(toy_scenario, records)
    assert report["links_unmatched"] == ["nope->nope"]
    assert report["links_matched"] == 2
    assert "scale" not in report


def test_calibrate_counts_rejects_invalid_records(toy_scenario):
    with pytest.raises(ValueError):
        calibrate_counts(toy_scenario, [{"link_id": "z0->z1", "count": "many"}])


def test_calibrate_counts_rejects_unknown_links(toy_scenario):
    with pytest.raises(ValueError):
        calibrate_counts(toy_scenario, [{"link_id": "nope->nope", "count": 10}])


# ---------------------------------------------------------------------------
# Matrix pivoting
# ---------------------------------------------------------------------------
def test_pivot_matrix_hits_targets_and_keeps_pattern():
    model = np.array([[10.0, 20.0, 0.0],
                      [30.0, 40.0, 10.0],
                      [5.0, 15.0, 25.0]])
    target = np.array([[20.0, 30.0, 10.0],
                       [40.0, 50.0, 20.0],
                       [10.0, 20.0, 30.0]])
    result = pivot_matrix(model, target)
    assert result["converged"]
    assert result["row_error"] < 1e-6
    assert result["col_error"] < 1e-6
    np.testing.assert_allclose(result["matrix"].sum(axis=1), target.sum(axis=1))
    np.testing.assert_allclose(result["matrix"].sum(axis=0), target.sum(axis=0))
    assert result["matrix"][0, 2] == 0.0  # structural zero survives the pivot


def test_pivot_matrix_preserves_a_rank_one_pattern():
    model = np.outer([1.0, 2.0, 3.0], [4.0, 5.0, 6.0])
    target = np.array([[5.0, 5.0, 5.0],
                       [10.0, 10.0, 10.0],
                       [15.0, 15.0, 15.0]])
    result = pivot_matrix(model, target)
    expected = np.outer(target.sum(axis=1), target.sum(axis=0)) / target.sum()
    np.testing.assert_allclose(result["matrix"], expected, atol=1e-7)


def test_pivot_matrix_allows_a_zero_target_row():
    model = np.array([[1.0, 2.0], [3.0, 4.0]])
    target = np.array([[2.0, 2.0], [0.0, 0.0]])
    result = pivot_matrix(model, target)
    np.testing.assert_allclose(result["matrix"][1], [0.0, 0.0])
    np.testing.assert_allclose(result["matrix"].sum(axis=0), [2.0, 2.0])


def test_pivot_matrix_rejects_mismatched_shapes():
    with pytest.raises(ValueError):
        pivot_matrix(np.ones((2, 3)), np.ones((3, 2)))


def test_pivot_matrix_rejects_zero_target():
    with pytest.raises(ValueError):
        pivot_matrix(np.ones((2, 2)), np.zeros((2, 2)))


def test_pivot_matrix_rejects_negative_entries():
    target = np.ones((2, 2))
    target[0, 0] = -1.0
    with pytest.raises(ValueError):
        pivot_matrix(np.ones((2, 2)), target)


def test_pivot_matrix_rejects_unreachable_margin():
    model = np.array([[1.0, 1.0], [0.0, 0.0]])
    with pytest.raises(ValueError):
        pivot_matrix(model, np.ones((2, 2)))


# ---------------------------------------------------------------------------
# OD estimation from counts
# ---------------------------------------------------------------------------
def test_estimate_od_from_counts_on_toy(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    ids, flows = modelled_link_flows(run)
    records = [{"link_id": link, "count": flow * 1.05,
                "period": "am_peak", "minutes": 60}
               for link, flow in zip(ids, flows) if flow > 0][:4]
    result = estimate_od_from_counts(run, records)

    assert result["link_ids"] == [record["link_id"] for record in records]
    assert result["matrix"].shape == (5, 5)
    assert result["matrix"].sum() > 0
    assert result["validation"]["count"] == len(records)
    assert all(row["geh"] >= 0 for row in result["validation"]["rows"])
    assert result["estimate"]["iterations"] >= 1


def test_estimate_od_from_counts_rejects_unknown_links(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    with pytest.raises(ValueError):
        estimate_od_from_counts(run, [{"link_id": "nope->nope", "count": 10}])


def test_estimate_od_from_counts_rejects_invalid_records(toy_scenario):
    run = run_model(toy_scenario, use_osm=False)
    with pytest.raises(ValueError):
        estimate_od_from_counts(run, [{"link_id": "z0->z1", "count": "many"}])


# ---------------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------------
def test_validation_markdown_table_and_summary():
    validation = validate_counts([100.0, 110.0, 50.0], [95.0, 120.0, 55.0],
                                 labels=["a->b", "b->c", "c->d"])
    text = validation_markdown({"validation": validation})
    lines = text.splitlines()
    assert lines[0] == "| Link | Modelled | Observed | GEH | Pass |"
    assert any("a->b" in line for line in lines)
    assert f"{validation['count_passing']}/{validation['count']}" in text
    assert "RMSE" in text and "%RMSE" in text and "R²" in text


def test_validation_markdown_caps_rows():
    n = 25
    validation = validate_counts(np.full(n, 100.0), np.full(n, 100.0),
                                 labels=[f"l{i}->l{i + 1}" for i in range(n)])
    text = validation_markdown({"validation": validation})
    assert "l19->l20" in text
    assert "l20->l21" not in text
    assert "... 5 more" in text


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def test_cli_calibrate_json(tmp_path, capsys, project_root):
    scenario = load_scenario(project_root / "scenarios" / "wlo.json")
    records = _observed_records(run_model(scenario, use_osm=False), limit=3)
    path = tmp_path / "wlo_counts.json"
    path.write_text(json.dumps({"counts": records}), encoding="utf-8")

    code = main(["calibrate", "--scenario", "wlo", "--counts", str(path),
                 "--scale", "--json", "--no-osm"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["links_matched"] == 3
    assert payload["validation"]["count"] == 3
    assert "scale" in payload
    assert code == (0 if payload["validation"]["passed"] else 1)


def test_cli_calibrate_bad_file_returns_2(tmp_path, capsys):
    path = tmp_path / "bad.json"
    path.write_text("not json", encoding="utf-8")
    assert main(["calibrate", "--scenario", "wlo", "--counts", str(path)]) == 2
    assert "error" in capsys.readouterr().err


def test_cli_calibrate_pivot_estimate_and_report(tmp_path, capsys, project_root):
    scenario = load_scenario(project_root / "scenarios" / "wlo.json")
    run = run_model(scenario, use_osm=False)
    counts_path = tmp_path / "counts.json"
    counts_path.write_text(json.dumps({"counts": _observed_records(run, limit=3)}),
                           encoding="utf-8")
    prior = run["demand"].purposes["commute"]["arrays"]["T1"]
    matrix_path = tmp_path / "target.json"
    matrix_path.write_text(json.dumps((prior * 1.1).tolist()), encoding="utf-8")
    report_path = tmp_path / "validation.md"

    code = main(["calibrate", "--scenario", "wlo", "--counts", str(counts_path),
                 "--matrix", str(matrix_path), "--estimate",
                 "--report", str(report_path), "--json", "--no-osm"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["pivot"]["converged"]
    assert payload["estimate"]["estimate"]["converged"] in (True, False)
    assert report_path.exists()
    assert "GEH" in report_path.read_text(encoding="utf-8")
    assert code in (0, 1)