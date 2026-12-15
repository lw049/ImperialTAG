"""Syntax-check the workspace JavaScript with node when it is available.

A one-character JS error takes down the whole workspace and pytest cannot see
it, so this is the cheapest guard outside the browser.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "imperialtag" / "static"
SCRIPTS = ("app.js", "research/research.js")


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize("script", SCRIPTS)
def test_javascript_syntax(script):
    result = subprocess.run(["node", "--check", str(STATIC / script)],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
