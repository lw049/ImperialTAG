# AGENTS.md

ImperialTAG - Python 3.11+ transport appraisal engine (WebTAG / Five Cases) with an
offline web workspace. `src/` layout, one package (`imperialtag`). `README.md` is the
user-facing reference; `DESIGN_SPEC.md` is the authority for any UI change;
`ROADMAP.md` is the release plan.

## Commands

- `python -m pytest -q` - full suite (~3 min). CI runs it on push and pull requests
  (Python 3.11-3.14 on Ubuntu, 3.12 on Windows, `.github/workflows/tests.yml`) together
  with `ruff check .` and coverage; `ruff.toml` is the lint config.
- `python -m pytest tests/test_cba.py -q` - one file.
- Tests need no install: `pyproject.toml` sets `pythonpath = ["src"]` and
  `tests/conftest.py` also adds `src` to `sys.path`. Install
  (`python -m pip install -e ".[dev]"`) only for the `imperialtag` entry point and
  extras: `[dev]` pytest + requests, `[online]` requests, `[deck]` python-pptx.
- `python -m imperialtag run --scenario scenarios/wlo.json` - writes ~20 artefacts to
  `outputs/<slug>/` (gitignored).
- `python -m imperialtag serve --open` - web workspace on `127.0.0.1:8600`.
  `python -m imperialtag.research_cli serve` - separate research UI on `127.0.0.1:8601`.
- `python -m imperialtag verify --scenarios` - checks cache checksums, then runs each
  `scenarios/*.json` end-to-end. It is non-recursive: `scenarios/uk_packs/` is not included.
- Deck builders need `[deck]`: `python scripts/build_deck.py --scenario wlo`,
  `python scripts/build_monument_cw2.py`.

## Gotchas

- `data/cache/` is committed and verified byte-for-byte against the SHA-256 hashes in
  `manifest.json` (`.gitattributes` marks it `-text`). Never rewrite or reformat cached
  datasets - `python -m imperialtag verify` checks their content (CRLF vs LF is
  tolerated, content changes are not). Refresh with
  `python -m imperialtag data --force [--online]`.
- Offline-first: every dataset has a deterministic fallback and the tests run without
  network. Live sources are only tried with `--online` (needs `requests`). Do not add
  network calls to tests or default paths.
- The frontend is offline-only: no CDN, vendored Leaflet, local fonts.
  `tests/test_design.py` rejects external URLs in first-party static files, framework
  colours (`#1f77b4`, `#3b82f6`, ...), forbidden fonts (Times New Roman, Calibri, Roboto)
  and undocumented map palette tokens. Use the Imperial tokens in `DESIGN_SPEC.md`.
- Paths are anchored at the repo root via `config.PROJECT_ROOT` (derived from the package
  location, not cwd). `IMPERIALTAG_SCENARIOS` and `IMPERIALTAG_DATA` relocate
  `scenarios/` and the data cache.
- `web.py` binds localhost by default and rejects non-local host names (DNS
  rebinding) and cross-origin POST/DELETE. `wlo` and `sl11` are protected benchmarks: the API refuses
  to delete them.
- `run_model(scenario, use_osm=True)` uses cached OSM graphs when present and
  deterministic fallbacks otherwise; pass `use_osm=False` for fully deterministic runs.
- A matplotlib failure during `write_outputs` is swallowed into
  `outputs/<slug>/chart_error.txt` instead of the chart files - check it if
  `tornado.png` etc. are missing.
- `docs/CIVE70120_CONTRACT.md` is the module API contract for curriculum work; keep
  public signatures and existing result keys stable (new behaviour must be
  opt-in/additive).
