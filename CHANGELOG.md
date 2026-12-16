# Changelog

All notable changes to ImperialTAG are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

v3.0 platform and ecosystem work. See `ROADMAP.md`.

## [2.6.0] - 2026-12-16

API and extensibility release: a stable public surface, plugins, an OpenAPI
document and the documentation index.

### Added

- `imperialtag.api`, the supported import surface with `API_VERSION` and
  `describe()`, and a stability/deprecation policy in `docs/API.md`.
- `plugins.py`: extension-point registry with entry-point discovery; the
  appraisal hook is consulted by `run_model` and cannot break an appraisal.
- OpenAPI 3.1 document for the `/api/v1` routes, served at
  `/api/v1/openapi.json`.
- PowerPoint export (`pptx_export`, `export_formats`) and
  `imperialtag export --format pptx`; the ZIP bundle carries the deck when
  python-pptx is installed.
- `docs/README.md` documentation index.

## [2.5.0] - 2026-12-16

Workspace and governance release: the v2.4 blocks are visible in the workspace,
the API is versioned, and the packaging and community files are in place.

### Added

- Versioned `/api/v1/...` aliases for every workspace route; the unversioned
  paths still work.
- Workspace cards for the VfM levels, Carbon Summary Table, place-based
  analysis and the E1 evaluation plan.
- Governance kit: code of conduct, security policy, citation metadata,
  issue/PR templates and an ADR log.
- Print stylesheet for the appraisal pack.

### Changed

- Python 3.11+ (3.10 is end of life). CI covers 3.11-3.14 on Ubuntu and 3.12 on
  Windows, with ruff and coverage.
- `ruff.toml` lint configuration.

## [2.4.0] - 2026-12-16

Distributional and place-based release: A4.3, E1, group-level SDI and
portfolio comparison.

### Added

- A4.3 place-based analysis (`place_based.py`) with accessibility by group,
  rendered in the report.
- E1 monitoring and evaluation plan (`evaluation.py`), rendered in the report.
- Group-level SDI profiles and weighted distributional analysis (`sdi.py`).
- Portfolio comparison (`portfolio.py`) and `imperialtag portfolio`.
- Portable export bundle (`exports.py`) and `imperialtag export`
  (CSV/JSON/HTML/ZIP).

## [2.3.0] - 2026-12-16

Model-depth release: path generation, LUTM feedback, mixed logit and
junction-coupled assignment.

### Added

- Mixed logit (`mixed_logit.py`) with an opt-in comparison in the nested-logit
  report (`values.mixed_logit_sigma`).
- Junction capacity restraint (`approach_capacity`, `capacity_restraint`,
  `apply_capacity_restraint`) and an optional scenario `junction` block that
  restrains assignment links.
- LUTM congestion feedback, per-year residuals and `estimate_elasticities`.
- `scripts/benchmark.py`, enforcing the 60 s scenario budget (measured 16
  scenarios in 10.1 s).

## [2.2.0] - 2026-12-16

Evidence and calibration release. See `ROADMAP.md`.

### Added

- Calibration workflow: `pivot_matrix`, `estimate_od_from_counts` and
  `validation_markdown`, plus `calibrate --matrix/--estimate/--report`.
- Six UK policy packs (12 total), each validated by `tests/test_uk_packs.py`.
- `uncertainty.py` and `imperialtag uncertainty` for TAG M4 proportionality and
  bespoke scenarios.
- `GET /api/data` and the workspace data-status panel.
- `docs/DATA_LICENCES.md` and `docs/TAG_PARAMETERS.md`.

### Changed

- Census UK uses Nomis TYPE154 (England & Wales) and the IMD pipeline uses the
  current four-nation ONS lookups; both cache entries are now real data.
- `ensure_all` isolates per-dataset failures; CI verifies the offline cache.

### Known limitations

- The OSM walk/drive/rail graphs remain labelled deterministic fallbacks while
  every public Overpass mirror is unusable. A UK-wide OSM graph is impractical;
  real OSM data is fetched per study area with `--bbox` when a mirror is up.

## [2.1.0] - 2026-12-15

TAG 2026 alignment: discounting, parameter provenance, the VfM framework, carbon
appraisal and the uncertainty toolkit.

### Added

- `params.py`: appraisal parameters registered with source, version, effective date
  and price base. `config.py` defaults are built from it.
- `vfm.py`: the DfT 2024 VfM framework (Initial / Adjusted / Indicative BCR and a
  single-BCR presentation). The appraisal result carries `vfm_detail`.
- `carbon.py`: car CO2e accounting and a Carbon Summary Table (tonnes by
  carbon-budget period, PV at low/central/high values, WACC, non-carbon NPV).
- `uncertainty.py` and `imperialtag uncertainty`: TAG M4 proportionality
  assessment, bespoke scenario templates and a scenario-set BCR summary.
- `docs/TAG_COVERAGE.md`: 28 TAG units marked implemented / partial / out, each
  tied to modules and tests.
- `docs/TAG_PARAMETERS.md`: verified TAG Data Book parameter table with sources.

### Changed

- Discounting defaults to the HM Treasury 28 October 2026 schedule (3.00% to year
  30, 2.50% to 75, 2.25% after). `discount.vintage`, an explicit `schedule`, or
  legacy `rate_1`/`rate_2`/`switch_year` remain selectable; the ten scenarios now
  use the 2026 vintage.
- Values of time and car marginal external costs default to TAG Data Book v2.03
  values, converted from 2023 to 2026 prices with the GDP deflator.
- Carbon values are rebased from the Data Book's 2023 prices to 2026 prices.
- The Markdown/HTML report has a Value for Money section with the 2024 levels and
  the single-BCR presentation.

### Fixed

- Switching values are attributed to TAG Unit M4 rather than A2.2.
- The switching-value test no longer requires every lever to cross a VfM threshold
  under the lower 2026 discount rates.

## [2.0.1] - 2026-12-15

Stabilisation release: audit fixes, shared web/junction helpers, CI, and the
release-hygiene files.

### Added

- GitHub Actions workflow running the test suite on Python 3.10 and 3.12.
- `ROADMAP.md`, `LICENSE` (MIT), `CONTRIBUTING.md` and this changelog.

### Changed

- The main and research web servers share their HTTP helpers in
  `http_common.py`; the Host guard is one implementation that accepts IP
  literals while still rejecting attacker-controlled host names (DNS rebinding).
- SUMO and VISSIM connectors share their XML and round-trip helpers in
  `junction_io.py`.
- Webster signal timing now respects stage minimum greens even when the
  practical cycle ceiling would give a stage less.
- Removed the unused `assumptions.values.max_fare_cap` and
  `assumptions.appraisal.appraisal_start_year` defaults.

### Fixed

- Monte Carlo uncertainty now includes active-travel health and safety
  benefits (demand-scaled), so the P5/P50/P95 BCR range and P(BCR>1) reflect the
  full appraisal.
- Scenario validation rejects non-finite discount rates, values of time and car
  occupancy (and discount rates at or below -100%), and requires at least two
  zones.
- A service whose bypassed stops leave fewer than two usable stops is dropped
  instead of continuing to serve a bypassed stop.
- Malformed scenario JSON raises a clear `ScenarioError` instead of a raw
  traceback.
- Dijkstra routing rejects negative edge weights.
- Concurrent manifest writers re-read before saving (narrowing the window in
  which an entry can be dropped), and cache verification accepts CRLF-normalised
  text datasets.
- The web workspace queues a single re-run instead of overlapping appraisals,
  and the SDI section only renders when distributional data is present.

## [2.0.0] - 2026-12-11

Initial public baseline: WebTAG-style Five Cases appraisal engine, multimodal
demand and assignment, UK evidence cache with offline fallbacks, Five Cases
reporting, research modules (ABM, bid-rent, governance, strategy), the research
CLI and the offline web workspace. See `README.md` for the capability list.
