"""End-to-end count calibration: count-file loading, GEH and scale factor."""

import json

import pytest

from imperialtag.calibration import (calibrate_counts, load_count_file,
                                    modelled_link_flows)
from imperialtag.cli import main
from imperialtag.config import load_scenario
from imperialtag.model import run_model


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
    assert code in (0, 1)  # 1 when a GEH check fails, 0 when all pass


def test_cli_calibrate_bad_file_returns_2(tmp_path, capsys):
    path = tmp_path / "bad.json"
    path.write_text("not json", encoding="utf-8")
    assert main(["calibrate", "--scenario", "wlo", "--counts", str(path)]) == 2
    assert "error" in capsys.readouterr().err
