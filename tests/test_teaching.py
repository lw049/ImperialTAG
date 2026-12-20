"""Teaching pack checks (roadmap RES-02): examples run and the pack is complete."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TEACHING = ROOT / "teaching"
EXAMPLES = sorted((TEACHING / "examples").glob("*.py"))
SHEETS = sorted((TEACHING / "exercises").glob("*.md"))


def test_pack_has_enough_material():
    assert len(EXAMPLES) >= 4, "the pack needs at least four runnable examples"
    assert len(SHEETS) == len(EXAMPLES), "every example needs its own exercise sheet"


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda path: path.stem)
def test_example_runs_offline(example):
    proc = subprocess.run([sys.executable, str(example)], cwd=ROOT,
                          capture_output=True, timeout=120)
    assert proc.returncode == 0, proc.stderr.decode(errors="replace")
    assert proc.stdout.strip(), f"{example.name} printed nothing"


@pytest.mark.parametrize("sheet", SHEETS, ids=lambda path: path.stem)
def test_exercise_sheet_has_solutions(sheet):
    text = sheet.read_text(encoding="utf-8")
    assert re.search(r"^## Solutions\s*$", text, re.MULTILINE), \
        f"{sheet.name} has no '## Solutions' section"


def test_every_example_referenced_from_readme():
    readme = (TEACHING / "README.md").read_text(encoding="utf-8")
    for example in EXAMPLES:
        assert example.name in readme, f"{example.name} is not referenced from teaching/README.md"


def test_every_result_block_is_taught_or_declared_plumbing():
    """Learning is a merge condition: a new result block needs a lesson."""
    from imperialtag.config import load_scenario
    from imperialtag.model import run_model
    from imperialtag.reporting import assemble_result
    from imperialtag.teaching import KNOWN_TEACHING_GAPS, coverage

    result = assemble_result(run_model(load_scenario(ROOT / "scenarios" / "wlo.json"),
                                       use_osm=False))
    uncovered = set(coverage(result)["uncovered"])
    assert uncovered == KNOWN_TEACHING_GAPS, (
        f"untaught result blocks changed: {sorted(uncovered)} - add evidence to a "
        "topic, declare the key plumbing, or prune KNOWN_TEACHING_GAPS when a gap "
        "is closed")
