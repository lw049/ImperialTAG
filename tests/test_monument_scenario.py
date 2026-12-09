"""Monument Junction CW2: both scenarios validate, run fast, and build the pack.

The two scenarios are the Option 1 (TfL) and Option 2 (mitigated) sketch
networks.  Each must validate against the scenario schema, appraise in under
ten seconds, export the map/chart/table artefacts, and feed the Group 4
consultant pack and 6-slide deck.
"""

import json
import sys
import time

import pytest

from imperialtag.config import load_scenario
from imperialtag.model import run_model
from imperialtag.reporting import assemble_result, write_outputs

OPTION_1 = "monument_junction"
OPTION_2 = "monument_junction_mitigated"
SCENARIOS = [OPTION_1, OPTION_2]
EXPORTED = ["state.json", "map.png", "tornado.png", "monte_carlo.png",
            "ast.md", "ast.json", "tee.csv", "sdi.csv"]

ZONE_IDS = ["monument-core", "bank-bishopsgate", "london-bridge",
            "tower-aldgate", "cannon-stpauls"]
STATION_IDS = ["st-monument", "st-fish-st-hill", "st-gracechurch", "st-bank",
               "st-london-bridge", "st-tower-hill", "st-cannon-st"]


def _scenario(project_root, name):
    return load_scenario(project_root / "scenarios" / f"{name}.json")


def _service(scenario, service_id):
    return next(s for s in scenario["services"] if s["id"] == service_id)


def _zone(scenario, zone_id):
    return next(z for z in scenario["zones"] if z["id"] == zone_id)


def test_monument_scenarios_validate(project_root):
    one = _scenario(project_root, OPTION_1)
    two = _scenario(project_root, OPTION_2)
    for sc in (one, two):
        assert sc["schema"] == "imperialtag.scenario/1"
        assert sc["study_area"]["centre"] == [-0.0860, 51.5106]
        assert sc["study_area"]["bbox"] == [-0.0980, 51.5035, -0.0740, 51.5165]
        assert [z["id"] for z in sc["zones"]] == ZONE_IDS
        assert [s["id"] for s in sc["stations"]] == STATION_IDS
        fish = next(s for s in sc["stations"] if s["id"] == "st-fish-st-hill")
        assert fish["bypassed"] is True
        coll = sc["context"]["collisions"]
        assert (coll["total"], coll["cycle"], coll["pedestrian"], coll["serious"]) == (
            31, 20, 10, 10)
        assert coll["window"] == (
            "Mar 2023 - Dec 2025 (latest published STATS19; 2026 not yet released)")
        assert _service(sc, "bus-kw-gc-base")["speed_kmh"] == 10.6

    # Option 1: TfL scheme with the full Fish St Hill charge.
    assert _zone(one, "monument-core")["car_surcharge_gbp"] == 1.5
    assert _service(one, "bus-kw-gc-opt1")["speed_kmh"] == 10.6

    # Option 2: mitigated clone - SCOOT/iBus, timed loading and an ETMO trial.
    assert two["variant_of"] == "monument-junction"
    assert _zone(two, "monument-core")["car_surcharge_gbp"] == 0.5
    assert _service(two, "bus-kw-gc-opt2")["speed_kmh"] == 11.2
    assert two["context"]["etmo_months"] == 18
    assert two["context"]["fish_street_hill"]["loading_windows"] == [
        "06:00-10:00", "19:00-22:00"]


@pytest.fixture(scope="module")
def runs(project_root, tmp_path_factory):
    base = tmp_path_factory.mktemp("monument-runs")
    out = {}
    for name in SCENARIOS:
        sc = _scenario(project_root, name)
        start = time.perf_counter()
        run = run_model(sc, use_osm=False)
        result = assemble_result(run)
        run_dir = base / sc["slug"]
        write_outputs(run, result, run_dir)
        out[name] = {"scenario": sc, "result": result, "run_dir": run_dir,
                     "elapsed": time.perf_counter() - start}
    return out


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario_runs_and_exports_under_10s(runs, name):
    entry = runs[name]
    assert entry["elapsed"] < 10.0, f"{name} took {entry['elapsed']:.2f}s"
    for filename in EXPORTED:
        assert (entry["run_dir"] / filename).is_file(), filename
    state = json.loads((entry["run_dir"] / "state.json").read_text(encoding="utf-8"))
    assert state["schema"] == "imperialtag.state/1"
    assert len(state["network"]["zones"]) == 5
    assert len(state["network"]["stations"]) == 7
    assert entry["result"]["kpis"]["bcr"] > 0
    assert len(entry["result"]["sdi"]["groups"]) == 7
    assert entry["result"]["monte_carlo"]["draws"] == 1000


@pytest.fixture(scope="module")
def pack_builder(project_root):
    scripts = str(project_root / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import build_monument_cw2
    return build_monument_cw2


def test_pack_and_six_slide_deck_generate(pack_builder, runs, project_root, tmp_path):
    options = pack_builder.load_options(
        scenario_dir=project_root / "scenarios",
        run_dirs={"opt1": runs[OPTION_1]["run_dir"],
                  "opt2": runs[OPTION_2]["run_dir"]})
    pack = pack_builder.build_pack(options["opt1"], options["opt2"], tmp_path)
    deck = pack_builder.build_deck(options["opt1"], options["opt2"], tmp_path)
    assert pack.name == "CW2_CONSULTANT_PACK.md"
    assert deck.name == "Group4_Monument_Junction_6min.pptx"

    md = pack.read_text(encoding="utf-8")
    for needle in (
        "31 collisions", "20 cycle, 10 pedestrian, 10 serious",
        "80% sustainable mode share by 2041",
        "Bank on Safety", "Battersea Bridge", "Fendon", "Barcelona Superblocks",
        "SCOOT / iBus priority", "Timed Fish St Hill loading",
        "Modular kerbs", "18-month ETMO trial",
        "Nested Logit", "Frank-Wolfe SUE", "VISSIM", "Empirical Bayes",
        "STATS19", "LTDS", "VivaCity", "iBus AVL", "Monument gate counts",
        "LLM synthetic data",
    ):
        assert needle in md, needle
    for name in SCENARIOS:
        assert f"{runs[name]['result']['kpis']['bcr']:.2f}" in md

    from pptx import Presentation
    prs = Presentation(str(deck))
    assert len(prs.slides) == 6
    assert round(prs.slide_width / 914400, 2) == 13.33
    assert round(prs.slide_height / 914400, 2) == 7.5
    slide_text = "\n".join(
        shape.text_frame.text
        for slide in prs.slides for shape in slide.shapes if shape.has_text_frame)
    for needle in ("Monument Junction", "Stakeholder", "Bank on Safety",
                   "SCOOT", "VISSIM", "Recommendation"):
        assert needle.lower() in slide_text.lower(), needle
    pictures = [shape for slide in prs.slides for shape in slide.shapes
                if shape.shape_type == 13]
    assert len(pictures) >= 8  # brand mark on every slide + map + Monte Carlo


def test_scenarios_are_listed_in_the_web_workspace():
    from imperialtag.web import list_scenarios
    listed = {row["slug"]: row for row in list_scenarios()}
    assert "monument-junction" in listed
    assert "monument-junction-mitigated" in listed
    assert listed["monument-junction"]["name"].startswith("Monument Junction")


def test_slug_resolves_to_the_underscored_scenario_file(project_root):
    """The web API addresses scenarios by slug, not by file name."""
    from imperialtag.config import resolve_scenario_path
    assert resolve_scenario_path("monument-junction", root=project_root).name == (
        "monument_junction.json")
    assert resolve_scenario_path("monument-junction-mitigated", root=project_root).name == (
        "monument_junction_mitigated.json")
