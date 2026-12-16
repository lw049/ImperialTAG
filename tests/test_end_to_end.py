import json
import time

import pytest

from imperialtag.cli import main
from imperialtag.config import apply_overrides, load_scenario
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result, write_outputs

SCENARIOS = ["wlo", "sl11"]
REQUIRED_FILES = [
    "state.json", "appraisal.json", "result.json", "ast.json", "ast.md", "tee.csv",
    "public_accounts.csv", "amcb.csv", "sdi.csv", "sensitivity.csv", "annual.csv",
    "monte_carlo_summary.csv", "report.md", "report.html",
]


@pytest.mark.parametrize("slug", SCENARIOS)
def test_scenario_end_to_end_under_10s(slug, project_root, tmp_path):
    scenario = load_scenario(project_root / "scenarios" / f"{slug}.json")
    start = time.perf_counter()
    run = run_model(scenario, use_osm=False)
    result = assemble_result(run)
    out = tmp_path / slug
    write_outputs(run, result, out)
    elapsed = time.perf_counter() - start
    assert elapsed < 10.0, f"{slug} took {elapsed:.2f}s"

    for name in REQUIRED_FILES:
        assert (out / name).is_file(), name

    state = json.loads((out / "state.json").read_text(encoding="utf-8"))
    assert state["schema"] == "imperialtag.state/1"
    assert state["demand"]["totals"]["trips_scheme_daily"] == result["kpis"]["trips_scheme_daily"]
    assert result["kpis"]["bcr"] > 0
    assert len(result["ast"]["rows"]) > 0
    assert len(result["sdi"]["groups"]) == 7
    assert len(result["sdi"]["matrix"]) == 7
    assert result["monte_carlo"]["draws"] == 1000
    assert result["tornado"]
    assert result["map"]["zones"] and result["map"]["stations"]
    assert "Benefit-Cost Ratio" in result["report_markdown"]

    assert (out / "tornado.png").is_file()
    assert (out / "monte_carlo.png").is_file()
    assert (out / "map.png").is_file()
    assert (out / "map.svg").is_file()
    html = (out / "report.html").read_text(encoding="utf-8")
    assert scenario["name"] in html
    assert "<table" in html
    svg = (out / "map.svg").read_text(encoding="utf-8", errors="replace")
    assert "http://www.w3.org" in svg


def test_capex_override_reduces_bcr(project_root):
    scenario = load_scenario(project_root / "scenarios" / "sl11.json")
    base = assemble_result(run_model(scenario, use_osm=False))["kpis"]["bcr"]
    costlier = assemble_result(run_model(apply_overrides(scenario, {"capex_m": 500}),
                                        use_osm=False))["kpis"]["bcr"]
    assert costlier < base


def test_fare_override_changes_result(project_root):
    scenario = load_scenario(project_root / "scenarios" / "sl11.json")
    base = assemble_result(run_model(scenario, use_osm=False))["kpis"]["bcr"]
    cheaper = assemble_result(run_model(apply_overrides(scenario, {"fare_factor": 0.5}),
                                       use_osm=False))["kpis"]["bcr"]
    assert cheaper != pytest.approx(base, rel=1e-6)


def test_cli_init_and_run(tmp_path, capsys):
    path = tmp_path / "my-scheme.json"
    assert main(["init", "--name", "My Scheme", "--out", str(path)]) == 0
    assert path.is_file()
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["slug"] == "my-scheme"
    run_dir = tmp_path / "run"
    assert main(["run", "--scenario", str(path), "--out", str(run_dir)]) == 0
    assert (run_dir / "state.json").is_file()
    assert (run_dir / "report.md").is_file()
    printed = capsys.readouterr().out
    assert "BCR" in printed


def test_cli_init_refuses_overwrite(tmp_path):
    path = tmp_path / "dup.json"
    assert main(["init", "--name", "Dup", "--out", str(path)]) == 0
    assert main(["init", "--name", "Dup", "--out", str(path)]) == 2
    assert main(["init", "--name", "Dup", "--out", str(path), "--force"]) == 0


def test_portfolio_compares_two_scenarios(capsys):
    assert main(["portfolio", "wlo", "sl11", "--json", "--no-osm"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["options"]) == 2
    assert payload["summary"]["count"] == 2
    assert payload["comparison"]["best"] in {o["id"] for o in payload["options"]}
    assert payload["frontier"]
