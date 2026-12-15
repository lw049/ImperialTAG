# Changelog

All notable changes to ImperialTAG are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

The v2.1 TAG 2026 alignment backlog (discount schedule, Data Book parameters, VfM
framework, carbon valuation) is tracked in `ROADMAP.md`.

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
