# ImperialTAG Roadmap

**Horizon:** December 2026 - June 2028, reviewed quarterly.
**Status:** living document. Last updated 17 December 2026 against `v2.6.0` plus
the unreleased work recorded in section 10.
**Assumption:** a small core team plus student contributors. If capacity is one developer,
do the slices in the order shown and stop after each release.

---

## 1. Where ImperialTAG stands (verified 16 December 2026)

| Evidence | Verified state |
| :--- | :--- |
| Version | `2.6.0` (`src/imperialtag/__init__.py`, tagged `v2.6.0`) |
| Code | 50 Python modules (~19k lines) plus an offline HTML/CSS/JS workspace |
| Tests | 841 collected - all passing (`python -m pytest -q`) |
| Scenarios | 16 JSON schemes: `wlo`, `sl11`, Monument Junction raw/mitigated and 12 UK policy packs |
| CI | `.github/workflows/tests.yml`: pytest + ruff + coverage, Python 3.11-3.14 (Ubuntu) and 3.12 (Windows) |
| Data cache | 15 entries; 3 are deterministic fallbacks (`osm_walk`, `osm_drive`, `osm_rail`, pinned to a west-London extent); the tile manifest covers all 2,110 committed PNGs (724 OSM, 61 fallback, 1,325 unrecorded) |
| Interfaces | CLI, web workspace `:8600`, research UI `:8601`, stdlib HTTP server, localhost-only |
| Working tree | Unreleased work after `v2.6.0` on `feat/bicycle-mode` (section 10) |
| Docs | README, DESIGN_SPEC, AGENTS, ROADMAP, CHANGELOG, CONTRIBUTING, LICENSE, CODE_OF_CONDUCT, SECURITY, CITATION; 10 files in `docs/` plus the ADR log |

**Strong:** unusually broad method coverage for one codebase - CBA/Five Cases, SDI A4.2,
active modes A5.1, WEI A2.1, sifting and M4 switching values, M4 uncertainty,
M2.1 mode shift, UE/SO/SUE
assignment, LUTM, junctions, ABM/bid-rent research modules, calibration with GEH, and a
fully offline web app.

**Weak:** appraisal parameters are hard-coded and dated; the evidence base is partly
fallback data; and TAG has moved since the parameters were set. Release, licence and
contribution processes now exist (v2.0.1), but parameter currency is still the
roadmap's first theme.

---

## 2. Positioning

> **Vision:** from a JSON scheme to an auditable Five Cases decision pack in seconds -
> open, offline-first and TAG-shaped.

**It is:** the open appraisal layer for UK transport schemes; a teaching lab for
CIVE70120; a research testbed for appraisal methods.

**It is not:** a traffic simulator, an assignment engine to rival SATURN/Visum, a
statutory business-case submission, or a multi-user SaaS.

The 2026 ecosystem check supports that boundary: SUMO, MATSim, ActivitySim, OTP, R5 and
AequilibraE are open modelling engines, while DfT's appraisal layer (TUBA, WITA, AMAT,
AST/AMCB) is closed, licensed and spreadsheet-heavy. No open UK-specific end-to-end
appraisal platform with Five Cases, scenario-as-data and a web workspace was found.
ImperialTAG should ingest from those engines, not rebuild them.

**Not doing (explicitly):** microscopic simulation, a full highway assignment product,
every TAG unit, LLM-generated demand data inside appraisal results, cloud multi-tenancy,
or claims of DfT sign-off.

---

## 3. Principles

1. **Numbers before features.** Currency and provenance of parameters outrank new modules.
2. **One parameter layer.** No appraisal constant lives outside a single versioned source.
3. **Integrate, don't rebuild.** Import flows from SUMO/VISSIM/Visum/SATURN; hand results
   to TUBA-style workflows.
4. **Every claim has a test and a source.** A method is "supported" only if a test and a
   TAG reference say so.
5. **Offline by default.** Network access stays opt-in and never in tests.
6. **Small, quarterly releases.** Tag, changelog and release notes - every quarter.

---

## 4. Milestones

| Release | Window | Theme | Exit criteria |
| :--- | :--- | :--- | :--- |
| **v2.0.1** | Dec 2026 - Jan 2027 | Stabilise | Clean tree, LICENSE/CHANGELOG/CONTRIBUTING, docs truthful, suite green |
| **v2.1** | Feb - Apr 2027 | TAG 2026 alignment | 2026 discount schedule, Data Book parameters with provenance, VfM framework, carbon valuation, coverage matrix |
| **v2.2** | May - Jul 2027 | Evidence & calibration | Real (non-fallback) UK datasets, calibration workflow, 12+ scenario packs, bespoke uncertainty scenarios |
| **v2.3** | Aug - Oct 2027 | Model depth | Path generation, LUTM feedback, mixed logit/tours, junction-coupled assignment |
| **v2.4** | Nov 2027 - Jan 2028 | Distributional & place-based | A4.3 block, E1 evaluation plan, group-level SDI, portfolio comparison |
| **v2.5** | Dec 2026 - Jan 2027 | Workspace & governance | v2.4 blocks surfaced in the workspace, WCAG 2.2 AA pass, `/api/v1` aliases, governance kit, Python 3.11-3.14 |
| **v2.6** | Jan 2027 | API & extensibility | Stable `imperialtag.api` facade, plugin interface, OpenAPI document for `/api/v1`, docs index |
| **v3.0** | Feb - Jun 2028 | Platform & ecosystem | Stable public API, plugin interface, PyPI + conda-forge, docs site, governance |

**Progress (16 December 2026):** v2.0.1, v2.1.0 and v2.2.0 released. v2.2 delivered the
calibration CLI (pivot / estimate / report), 12 validated UK packs, M4 bespoke scenarios,
the data licences register, the data-status panel, and real census and IMD cache entries.
The OSM walk/drive/rail graphs were accepted as labelled deterministic fallbacks for
v2.2.0: every public Overpass mirror was unusable, and a UK-wide OSM graph is impractical
even when they are up. Real OSM data is fetched per study area (`--bbox`) when a mirror is
available. v2.3.0 added path generation, LUTM congestion feedback, mixed logit and
junction-coupled assignment, plus a benchmark harness (16 scenarios in ~11 s against
the 60 s budget). v2.4.0 added A4.3 place-based analysis, the E1 evaluation plan,
group-level SDI inputs, portfolio comparison and the export bundle. v2.5.0 surfaced
those blocks in the workspace, versioned the API, and added the governance kit,
lint/CI and Python 3.11-3.14 support. v2.6.0 added the stable `imperialtag.api`
facade, the plugin registry, the OpenAPI document and the documentation index.
v3.0 (platform and ecosystem) is next. The unreleased work since v2.6.0, and
everything still blocked, partial or unstarted, is in the status ledger in
section 10.

---

## 5. Workstream backlogs

Priorities: **P0** wrong numbers / cannot release / data integrity / security ·
**P1** decision-changing or credibility · **P2** product polish or scale · **P3** research bet.
Many items below shipped in v2.1-v2.6; the progress line in section 4, the
status ledger in section 10 and `CHANGELOG.md` are authoritative.
Sizes: **S** <= 3 days · **M** 1-2 weeks · **L** 3-6 weeks · **XL** quarter+.

### TAG currency (`TAG`)

- **TAG-01 Discounting 2026** (P0, M). **Done (v2.1.0).** HM Treasury's 28 October 2026
  guidance (3.00% years 1-30, 2.50% 31-75, 2.25% 76-125) is the default schedule
  (`discount.vintage: "2026"`); `legacy` and explicit `rate_1`/`rate_2`/`switch_year`
  remain selectable, and golden tests pin the benchmark BCRs.
- **TAG-02 Data Book v2.03 as data** (P0, L). Import values of time, carbon values,
  marginal external costs, deflator and parameters with their cell references, version
  and effective date; convert 2023 prices to the scenario price base; apply the 1.5%/yr
  real VoT uprating. Evaluate the GPL-3.0 `tag-databook` package but do not add a
  dependency until licence compatibility is decided. *Done when* no appraisal default is
  a bare literal.
- **TAG-03 VfM framework** (P0, M). **Done (v2.1.0).** The DfT 2024 framework
  (Initial/Adjusted/Indicative BCR, single-BCR presentation) is the default in
  `vfm.py`; the legacy 1.0/1.5/2.0/2.5 bands remain selectable for coursework
  comparability.
- **TAG-04 Carbon valuation** (P1, M). Replace the flat GBP/vehicle-km GHG figure with
  CO2e tonnes and TAG traded/non-traded low/central/high values; add a Carbon Summary
  Table and keep air quality/noise separate.
- **TAG-05 Uncertainty scenarios 2025/26** (P1, M). CAS are no longer mandatory -
  promoters should build their own scenarios. Add a scenario-set builder, proportionality
  table and local-uncertainty guidance to `uncertainty_log`.
- **TAG-06 Cost and optimism bias** (P1, S). Keep the 2013 uplifts, add a quantified risk
  register and A1.1/A1.2 cost checks; reuse the Flyvbjerg reference-class module.
- **TAG-07 Coverage matrix** (P0, S). `docs/TAG_COVERAGE.md`: every TAG unit marked
  implemented / partial / out of scope, each claim linked to a module and a test.

### Modelling depth (`MDL`)

- **MDL-01 Assignment upgrade** (P1, L). Column generation or path-set expansion instead
  of the fixed path set (`assignment.py:147`), multi-class loading, convergence
  diagnostics, and capacity restraint fed from the junction model.
- **MDL-02 LUTM feedback** (P1, M). Close the shortcut at `model.py:70` and
  `_lutm_transport_fn`: feed assignment speeds/costs back into land use, add convergence
  criteria and elasticity estimation.
- **MDL-03 Demand extensions** (P1, L). Time-of-day/peak spreading, tour-based demand
  from `tour_abm`, mixed logit, nested-active as a documented option, walking appraisal.
- **MDL-04 Junction coupling** (P1, M). Signal optimisation (Webster exists),
  roundabout/priority types, bus priority, and junction delay in the appraisal path;
  validate SUMO/VISSIM imports.
- **MDL-05 ABM integration** (P2, L). Synthetic population, tours, intra-household
  allocation as an opt-in demand engine with validation.
- **MDL-06 Safety appraisal** (P2, M). Wire STATS19, empirical-Bayes before/after and
  near-miss analysis into the appraisal and report.
- **MDL-07 Calibration workflow** (P1, M). Wire `estimate_od_matrix` and GEH validation
  into the CLI; add pivot-from-observed-matrix, scale factors and a validation report.
- **MDL-08 Performance** (P2, M). Vectorise the nested-logit OD loops in `model.py`,
  cache transport models, and add a benchmark harness (target: all 10 scenarios <= 60 s).

### Data & evidence (`DAT`)

- **DAT-01 Real UK datasets** (P0, M). Census (Nomis TYPE154) and IMD (four ONS lookups)
  are real in the cache. The OSM graphs stay labelled fallbacks while every public
  Overpass mirror is unusable; a UK-wide graph is impractical, so real OSM data is
  fetched per study area (`--bbox`) when a mirror is up. Revisit trigger: a working
  mirror plus a study-area workflow.
- **DAT-02 Provenance and licences** (P0, M). Per-dataset source, date, licence and
  attribution (OGL for NaPTAN/ONS, ODbL for OSM); a data-status panel in the UI; a
  compliance page.
- **DAT-03 Scenario library** (P1, L). Grow 6 -> 12+ packs (eVED from April 2028, LTN,
  bus franchising, active travel, tram, airport access), each with sources and an
  expected BCR range.
- **DAT-04 Calibration evidence** (P2, M). Observed counts, boarding data and STATS19
  extracts for the benchmarks, licensed and documented.
- **DAT-05 Repo size** (P2, S). 2,111 map tiles are tracked in git; move tiles to release
  assets or download-on-demand and keep a small cache.
- **DAT-06 Refresh workflow** (P1, S). Make `data --force --online` robust to partial
  failure and add checksum verification to CI.

### Appraisal & reporting (`APP`)

- **APP-01 Five Cases completeness** (P1, M). AST, TEE, PA, AMCB, SDI, VfM plus
  place-based and evaluation sections, each traceable to a TAG unit.
- **APP-02 Export formats** (P2, L). Markdown/HTML exist; add PDF, DOCX and PPTX
  templates with accessible tables and chart alt text.
- **APP-03 A4.2 validation** (P1, M). Check the seven-step workflow in `sdi.py` against
  current TAG A4.2 and add group-level inputs from Census/IMD.
- **APP-04 A4.3 place-based analysis** (P1, L). New block: local economy, regeneration,
  land value, distributional effects across places.
- **APP-05 E1 monitoring and evaluation plan** (P1, M). Generate ex-ante indicators, data
  collection plan and evaluation design.
- **APP-06 Accessibility by group** (P2, M). Extend the sufficientarian/15-minute metrics
  to social groups and place-based indicators.
- **APP-07 Portfolio comparison** (P2, M). Compare options, real options and staged
  decisions; reuse MCDA and stakeholder alignment.

### Product & web (`WEB`)

- **WEB-01 Project model** (P2, L). Saved runs, option comparison, and a scenario library
  index in the workspace.
- **WEB-02 Security for non-local use** (P1, M). Explicit single-user mode today; if ever
  bound beyond localhost, add auth, CSRF and rate limiting.
- **WEB-03 Accessibility audit** (P1, M). WCAG 2.2 AA review, keyboard navigation, mobile
  layout, focus states.
- **WEB-04 API versioning** (P2, M). `/api/v1` prefix, OpenAPI spec, deprecation policy.
- **WEB-05 Background runs** (P2, M). Job queue and progress for long scenarios without
  changing the stdlib-only deployment story.
- **WEB-06 Unified workspace** (P3, M). Fold the Research Lab into the main workspace
  rather than maintaining two UIs.

### Engineering & release (`ENG`)

- **ENG-01 Release automation** (P0, S). Tag -> build -> PyPI -> GitHub release.
- **ENG-02 Python support** (P0, S). Python 3.10 reached end of life in October 2026;
  drop it, test 3.11-3.14, confirm NumPy 2.x.
- **ENG-03 Lint and types** (P1, M). Add `ruff` config and incremental type checking;
  keep tests as the gate.
- **ENG-04 Coverage and property tests** (P1, M). Measure coverage, set a threshold, add
  Hypothesis tests for the maths (IPF convergence, logsum identities, discount factors).
- **ENG-05 Docs site** (P1, L). MkDocs: quickstart, tutorials, API reference, TAG
  coverage, deployment.
- **ENG-06 Public API surface** (P2, M). `imperialtag.api` with stable exports and a
  deprecation policy; scenario schema v2 with migrations.
- **ENG-07 Security** (P1, S). Path-traversal tests, HTTP headers, dependency audit.
- **ENG-08 Reproducibility** (P1, S). Pinned dev requirements, deterministic seeds,
  golden BCR fixtures.
- **ENG-09 Cross-platform CI** (P2, S). Windows and macOS runners alongside Ubuntu.

### Research & teaching (`RES`)

- **RES-01 CIVE70120 contract audit** (P1, M). Close remaining items in
  `docs/CIVE70120_CONTRACT.md`, one test per contract function.
- **RES-02 Teaching pack** (P2, M). Notebooks, worked examples, exercises and marking
  guidance around the UK packs.
- **RES-03 Publications** (P2, L). Methodology paper, JOSS-style software paper, and two
  case studies (WLO/SL11, Monument Junction).
- **RES-04 Student pipeline** (P2, S). Good-first-issues, coursework integration,
  contribution guide.
- **RES-05 Partnerships** (P3, L). Imperial Transport Strategy Centre, DfT, TfL and
  consultancies for data and validation.

### Community & governance (`COM`)

- **COM-01 Governance** (P1, S). Maintainer roles, decision process, ADR log in
  `docs/adr/`.
- **COM-02 Contribution kit** (P0, S). Issue/PR templates and `CODE_OF_CONDUCT.md`
  (`LICENSE` and `CONTRIBUTING.md` already exist).
- **COM-03 Public roadmap** (P1, S). This document in the repo plus GitHub milestones.
- **COM-04 Citation** (P1, S). `CITATION.cff` and workshop/hackathon cadence.

---

## 6. Sequencing rules

1. **Anything that changes every BCR goes first** - discounting, Data Book, VfM, carbon.
   Otherwise every later benchmark is built on numbers that will move.
2. **Provenance before new datasets.** A fallback with a clear label is acceptable; an
   unlabelled wrong number is not.
3. **Model depth only where it changes a decision** - assignment feedback, LUTM feedback
   and mixed logit qualify; a new simulator does not.
4. **Platform work waits for a stable API.** Do not build the plugin system before v2.3
   freezes the interfaces.
5. **Every release keeps `wlo` and `sl11` runnable offline.**

---

## 7. Success metrics

| Dimension | Target |
| :--- | :--- |
| Currency | 100% of in-scope TAG parameters have source, version and effective date; coverage matrix current each release |
| Quality | >= 500 tests; coverage >= 85%; zero open P0 bugs older than 30 days |
| Reproducibility | All benchmarks deterministic; golden BCRs stable to 1e-6 across runs |
| Performance | Full suite <= 90 s; all 10 scenarios <= 60 s total; web API p95 <= 2 s |
| Usability | First run <= 10 min; WCAG 2.2 AA; Lighthouse accessibility >= 95 |
| Adoption | PyPI + conda-forge packages, 3+ institutions using it in teaching |
| Cadence | One tagged release per quarter |

---

## 8. Risks

| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| TAG churn (2-3 releases/year, Data Book versions, VfM/carbon changes) | High | Parameter layer + versioned datasets + coverage matrix + quarterly review |
| Scope creep into simulation/assignment products | High | Integration boundary and the explicit "not doing" list |
| Credibility overreach ("statutory tool") | High | Limitations in README and reports; validated benchmarks; panel-defence guide |
| Data licensing (OSM ODbL, OGL attribution, Data Book terms) | Medium | Provenance registry and licence review before redistribution |
| Bus factor / maintenance | High | Docs, governance, CI, community kit |
| Repo bloat (2,111 tiles, ~54 MB tiles + ~35 MB cache) | Medium | Release assets / download-on-demand |
| Numerical regressions in the maths | High | Golden fixtures, property tests, `verify --scenarios` |
| Web exposure beyond localhost | Medium | Keep localhost binding; auth before any remote deployment |

---

## 9. Governance and operating rhythm

- **Weekly** 30-minute triage: P0 bugs, in-flight PRs, roadmap drift.
- **Monthly** roadmap review: one page of metrics, re-prioritise.
- **Quarterly** release: tag, changelog, retrospective.
- **Definition of done** for every item: code + tests + docs + changelog entry + a
  benchmark run showing no unintended BCR change (or a justified one).
- **ADR log** for irreversible choices (parameter source, VfM presentation, API surface).

---

## 10. Status ledger

Every roadmap item, grouped by where it actually stands (17 December 2026).
This section is the authoritative picture; the backlog in section 5 keeps the
full item descriptions.

### Done since v2.6.0 (unreleased)

Each row is the part that landed; an item with a remaining gap is repeated
under Partial below.

| Item | What landed | Evidence |
| :--- | :--- | :--- |
| TAG-02 | Parameter layer complete: every scenario default registered with source, version and effective date; `to_price_base` (GDP deflator series) and `vot_uprating` (1.5%/yr real, `appraisal.vot_uprating`) | `params.py`, `tests/test_params.py` |
| APP-02 | PDF and Word exports, stdlib-only, as `export --format pdf` or `docx` and in `imperialtag.api` | `exports.pdf_export` / `docx_export`, `tests/test_exports.py` |
| TAG-06 | Quantified cost-risk register (scenario `risk_register`, P80/P90 in the appraisal) plus A1.1/A1.2 cost checks: TAG A1.2 Table 7 uplifts registered, `optimism_bias_check` with the Flyvbjerg reference-class profile, AST row and report section | `cba.risk_register`, `cba.optimism_bias_check`, `tests/test_cba.py` |
| MDL-06 | Safety analysis in the appraisal: a `safety` block runs EB before/after, near misses, casualties and STATS19, reported in the AST and report | `model.run_model`, `tests/test_safety.py` |
| MDL-04 | Give-way and roundabout entry capacity (Tanner gap acceptance, HCM delay/LOS) and bus priority (bus PCU, bus lane/gate delay saving) | `junction.gap_acceptance_capacity`, `roundabout`, `bus_priority`, `tests/test_junction.py` |
| MDL-01 | Assignment upgrade complete: opt-in column generation, multi-class MSA, junction-fed capacity restraint and Frank-Wolfe gap history shown in the report | `assignment.py`, `tests/test_assignment_paths.py` |
| WEB-01 | Project model in the workspace: portfolio comparison (`/api/portfolio`) and saved run snapshots (`/api/runs`) surfaced in the Scenario Studio | `web.py`, `static/app.js`, `tests/test_web.py`, `tests/test_js_dom.py` |
| MDL-03 | Demand extensions: peak spreading, mixed logit and nested-active were already in, and the walking appraisal now joins them (`curriculum.walking_appraisal`); tour-based demand as the engine is tracked under MDL-05 | `cba.py`, `tests/test_bicycle_mode.py` |
| WEB-05 | Background runs: `POST /api/evaluate {"async": true}` returns a job (202) polled at `GET /api/jobs/<id>`, and the workspace now evaluates through it with a stale-job guard | `web.start_evaluate_job`, `static/app.js`, `tests/test_web.py`, `tests/test_js_dom.py` |
| WEB-06 | Unified workspace: a Research tab runs every `/api/research` tool inside the main workspace; `/research` stays served | `static/app.js`, `static/index.html`, `tests/test_js_dom.py` |
| RES-02 | Teaching pack in `teaching/`: five runnable examples over the UK packs, exercise sheets with solutions and a marking rubric | `teaching/`, `tests/test_teaching.py` |
| COM-01 | `GOVERNANCE.md`: roles, decision process, releases, roadmap review | repository root |
| RES-01 | Contract audit test pinning all 37 documented symbols and the result keys | `tests/test_contract.py` |
| ENG-01 | Release automation: tag -> test -> build -> PyPI -> GitHub release | `.github/workflows/release.yml` |
| ENG-04 | Coverage gate in CI (measured 87%, gated at the 85% target) | `.github/workflows/tests.yml` |
| ENG-07 | HTTP hardening headers on every response, with a test | `http_common.JsonHandlerMixin._send` |
| ENG-08 | Golden BCR fixtures for `wlo`/`sl11`, a determinism test, pinned dev requirements | `tests/test_golden.py`, `requirements-dev.txt` |
| ENG-09 | macOS added to the CI matrix | `.github/workflows/tests.yml` |

### Blocked (needs something outside this repository)

| Item | Blocker | What unblocks it |
| :--- | :--- | :--- |
| DAT-01 OSM graphs | Every public Overpass mirror is unusable; a UK-wide OSM graph is impractical | A working mirror, then `python -m imperialtag data --force --online`; per-study-area fetch already works with `--bbox` |
| ENG-05 docs site | No network to install or verify MkDocs; an unverified config would be a guess | Network access (or a preinstalled mkdocs) to add `mkdocs.yml` and check `mkdocs build --strict` |
| PyPI and conda-forge | Publishing needs PyPI credentials; conda-forge needs a feedstock repo outside this one | PyPI trusted-publisher setup or token; a staged-recipes pull request |
| ENG-07 dependency audit | `pip-audit` is not installed and its vulnerability database is online | Run it in networked CI; the traversal tests and headers are already local |
| DAT-05 repo size | Removing the 2,111 tracked map tiles from git is destructive and changes the offline-map story | A user decision on release assets vs download-on-demand |
| COM-03 GitHub milestones | Milestones live on GitHub, not in the repo | Repository settings; `ROADMAP.md` is the repo half |
| RES-05 partnerships | Depends on other institutions (TSC, DfT, TfL, consultancies) | Outreach and agreements |

### Partial (the gap is named in `docs/TAG_COVERAGE.md`)

- **MDL-05 ABM integration** - household synthesis, intra-household allocation,
  a tour-to-OD engine and validation live in `tour_abm.py`, the Research Lab and
  (with `curriculum.abm_demand`) the appraisal, where the ABM commute OD is
  compared against the gravity demand. The gravity model stays the demand
  engine by decision (18 December 2026); replacing it is no longer planned.
- **TAG-05 uncertainty** - proportionality assessment, bespoke scenarios and a
  scenario-set summary exist; it is not the full DfT Uncertainty Toolkit.
- **MDL-04** - bus priority is analysed in `junction.py` but not yet wired into
  the appraisal path.
- **E1 evaluation** - an ex-ante plan is generated; no post-opening data
  collection.

### Skipped or out of scope (deliberate)

The "not doing" list in section 2 stands: microscopic simulation, a full
highway-assignment product, every TAG unit, LLM-generated demand, cloud
multi-tenancy and DfT sign-off claims. TAG units M5.1 (parking), M5.2 (smarter
choices), A5.2 (aviation) and A5.5 (highway appraisal) stay out unless a
decision needs them. RES-03 (publications) is unstarted rather than blocked.

### Deep items, recommended order

The deep backlog is closed except **RES-03 Publications** (L) - the methodology
paper, a JOSS-style software paper and two case studies - which is writing, not
code. MDL-05 stays partial by the decision above; TAG-05 and E1 are the only
other open partials.

---

**Research basis (web, 15 December 2026):** DfT TAG index (updated 28 May 2026), TAG
Data Book v2.03 (May 2026), DfT VfM forthcoming change (single BCR), TAG M4/Toolkit
(May 2026), HM Treasury Green Book 2026 and discounting response (28 October 2026), DfT
AMES and Transport Appraisal Review (May 2026), plus current project pages for SUMO,
MATSim, ActivitySim, AequilibraE, OTP and R5.
