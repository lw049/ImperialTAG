"""Browser-level checks for the workspace JavaScript.

Runs the real workspace in headless Chrome through the agent-browser CLI and
asserts on the live DOM.  Skipped when agent-browser is not installed (it is
not part of the Python dependencies), so CI stays green without a browser.
"""

import json
import shutil
import subprocess
import threading
import time
from http.server import ThreadingHTTPServer

import pytest

from imperialtag.web import Handler

pytestmark = pytest.mark.skipif(shutil.which("agent-browser") is None,
                                reason="agent-browser is not installed")

AGENT_BROWSER = shutil.which("agent-browser")


@pytest.fixture(scope="module")
def dom():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.verbose = False
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    session = "pytest-js-dom"

    def run(*args: str) -> str:
        proc = subprocess.run([AGENT_BROWSER, *args, "--session", session],
                              capture_output=True, text=True, timeout=180)
        assert proc.returncode == 0, f"{args}: {proc.stderr or proc.stdout}"
        return proc.stdout

    run("open", url)
    run("wait", "--text", "Key indicators")
    try:
        yield run
    finally:
        run("close")
        httpd.shutdown()
        httpd.server_close()


def _eval(run, script: str):
    """Evaluate a JS expression in the page and decode its JSON value."""
    raw = run("eval", f"JSON.stringify({script})").strip()
    value = json.loads(raw)
    return json.loads(value) if isinstance(value, str) else value


def test_workspace_renders(dom):
    assert _eval(dom, "document.querySelectorAll('.tab').length") >= 8
    assert _eval(dom, "document.querySelectorAll('.kpi-grid .kpi').length") >= 1
    assert _eval(dom, "document.title") .startswith("ImperialTAG")


def test_tabs_follow_arrow_keys(dom):
    dom("eval", "document.querySelector('#tab-overview').focus()")
    dom("press", "ArrowRight")
    assert _eval(dom, "document.activeElement.id") == "tab-map"
    assert _eval(dom, "!document.querySelector('#panel-map').hidden")
    dom("press", "Home")
    assert _eval(dom, "document.activeElement.id") == "tab-overview"


def test_map_tab_renders_without_page_errors(dom):
    dom("press", "ArrowRight")  # map tab, renders lazily
    assert _eval(dom, "!!document.querySelector('#panel-map .leaflet-container')")
    errors = dom("errors")
    assert "No" in errors or not errors.strip()


def test_raw_json_drawer_keeps_focus(dom):
    dom("click", "#new-scenario-btn")
    dom("wait", "--text", "Appraisal inputs")
    dom("eval", "document.querySelector('details.studio-json').open = true")
    dom("eval", "(() => { const t = document.querySelector('#studio-json'); "
               "t.focus(); t.dispatchEvent(new Event('input', { bubbles: true })); "
               "return true; })()")
    time.sleep(0.8)  # longer than the 450 ms deferred form refresh
    assert _eval(dom, "document.activeElement?.id") == "studio-json"


def test_portfolio_and_saved_runs_in_the_studio(dom):
    # The Scenario Studio intro carries the comparison card; reach it by
    # opening the author form and discarding back to the intro.
    dom("click", "#new-scenario-btn")
    dom("click", "[data-studio-action='discard']")
    dom("wait", "--text", "Option comparison")
    assert _eval(dom, "!!document.querySelector('#portfolio-budget')")
    checked = _eval(dom, "(() => { const boxes = document.querySelectorAll('[data-compare-slug]'); if (boxes.length < 2) return 0; boxes[0].click(); document.querySelectorAll('[data-compare-slug]')[1].click(); return document.querySelectorAll('[data-compare-slug]:checked').length; })()")
    assert checked == 2
    dom("click", "[data-studio-action='portfolio-analyse']")
    dom("wait", "--text", "MCDA ranking")
    assert _eval(dom, "document.querySelectorAll('[aria-label=\"Portfolio comparison\"] tbody tr').length") == 2
    dom("click", "[data-studio-action='run-save']")
    dom("wait", "--text", "Saved run snapshot")
    assert _eval(dom, "document.querySelectorAll('.run-list li').length") >= 1
    dom("click", "[data-studio-action='run-delete']")
    dom("wait", "--text", "Run snapshot deleted")


def test_research_tab_runs_a_module(dom):
    dom("click", "#research-lab-btn")
    dom("wait", "--text", "Forecast failure modes")  # /api/research/meta has rendered
    assert _eval(dom, "document.querySelector('#tab-research').getAttribute('aria-selected')") == "true"
    assert _eval(dom, "!!document.querySelector('#panel-research a[href=\"/research\"]')")
    dom("click", "[data-research='sifting']")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and not _eval(dom, "!!document.querySelector('.research-panel .research-json')"):
        time.sleep(0.5)
    assert _eval(dom, "!!document.querySelector('.research-panel .research-json')")
    assert _eval(dom, "document.querySelector('.research-panel .research-json').textContent.length") > 10


def test_evaluate_uses_the_background_job_api(dom):
    # Record the next appraisal request while still performing it for real.
    dom("eval", "(() => { window.__evalBody = null; window.__realFetch = window.fetch; window.fetch = (url, options = {}) => { if (String(url) === '/api/evaluate' && options.body) window.__evalBody = JSON.parse(options.body); return window.__realFetch(url, options); }; return true; })()")
    dom("eval", "(() => { const s = document.querySelector('#sl-headway'); s.value = '1.25'; s.dispatchEvent(new Event('input', { bubbles: true })); return true; })()")
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and not _eval(dom, "Boolean(window.__evalBody)"):
        time.sleep(0.5)
    assert _eval(dom, "window.__evalBody && window.__evalBody.async") is True
    assert _eval(dom, "window.__evalBody.scenario") == _eval(dom, "document.querySelector('#scenario-select').value")
    # Let the polled job finish before restoring fetch, so the page settles.
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and _eval(dom, "document.querySelector('#eval-status').textContent") != "Appraisal up to date.":
        time.sleep(0.5)
    assert _eval(dom, "document.querySelector('#eval-status').textContent") == "Appraisal up to date."
    dom("eval", "window.fetch = window.__realFetch; true")
