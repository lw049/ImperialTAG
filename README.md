# ImperialTAG

**UK Transport Planning & Policy Appraisal Suite** - a WebTAG-style, Five Cases transport appraisal
engine with a UK-wide evidence base and an interactive Imperial-branded web workspace.

Built at Imperial College London.

## What it does

| Capability | Implementation |
| :--- | :--- |
| Scenario-as-data | One validated JSON file per scheme: zones, stops, services, assumptions, costs |
| Multimodal demand | Rail / bus / car (and opt-in cycle) network generalised costs, mode-choice logit calibrated to UK targets |
| Scheme impacts | WebTAG Unit M2.1 incremental logit on the change in generalised cost |
| Spatial analysis | 400 m / 800 m network walksheds, Hansen accessibility, equity & severance audit |
| Matrix estimation | Vectorised Furness IPF and a doubly constrained gravity model with logsum impedance |
| Economic appraisal | Green Book 60-year discounting, Rule of a Half, optimism bias, car-km externalities |
| Five Cases reporting | AST, TEE, Public Accounts, AMCB, 7-point SDI matrix, DfT Value for Money, Monte Carlo, Tornado |
| UK evidence base | UK local authority districts, Census 2021, IMD deciles and NaPTAN stops with offline fallbacks |
| Interactive map | Locally vendored Leaflet, offline XYZ basemap, high-contrast corridor classes and layer toggles |

## Repository layout

```
.
├── AGENTS.md                   # notes for coding agents
├── DESIGN_SPEC.md              # Imperial design rules extracted from the brand authority
├── LICENSE                     # MIT
├── README.md
├── ROADMAP.md                  # release plan to mid-2028
├── CHANGELOG.md                # what shipped, per release
├── CONTRIBUTING.md             # setup, tests and pull-request rules
├── GOVERNANCE.md               # roles, decision process and releases
├── pyproject.toml
├── docs/                       # documentation index, TAG/API/curriculum references, panel defence, 12-min script
├── scripts/                    # python-pptx deck builders (build_deck.py, build_monument_cw2.py)
├── scenarios/
│   ├── wlo.json                # West London Orbital benchmark
│   ├── sl11.json               # Superloop SL11 benchmark
│   ├── monument_junction.json  # TfL Healthy Streets case, raw and mitigated variants
│   ├── monument_junction_mitigated.json
│   ├── data_sources.md         # Monument Junction data audit and source register
│   └── uk_packs/               # Twelve calibrated UK regional/policy benchmarks
├── src/imperialtag/
│   ├── cli.py                  # init / run / calibrate / data / serve / verify / uncertainty / portfolio / export / research
│   ├── api.py                  # stable public import surface
│   ├── openapi.py              # OpenAPI 3.1 document for the web API
│   ├── plugins.py              # extension-point registry and entry-point discovery
│   ├── config.py               # scenario schema, defaults, validation, policy overrides
│   ├── params.py               # appraisal parameters with source, version and price base
│   ├── data_pipeline.py        # UK evidence base download + cache + fallback
│   ├── spatial.py              # walksheds, Hansen accessibility, equity audit, spatial index
│   ├── generalised_cost.py     # multimodal routing, generalised cost, M2.1 logit
│   ├── distribution.py         # Furness IPF, doubly constrained gravity
│   ├── assignment.py           # BPR, Frank-Wolfe UE/SO, Price of Anarchy
│   ├── nested_logit.py         # two-level nested logit with exact log-sum welfare
│   ├── mixed_logit.py          # random-coefficient logit with simulated Halton draws
│   ├── lutm.py                 # Manheim land-use/transport interaction
│   ├── cba.py                  # discounting, TEE, PA, AMCB, SDI, VfM, Monte Carlo, Tornado, EMDSS
│   ├── vfm.py                  # DfT VfM framework: legacy bands and the 2024 BCR levels
│   ├── carbon.py               # CO2e accounting and the TAG A3.4.1 Carbon Summary Table
│   ├── uncertainty.py          # TAG M4 proportionality and bespoke uncertainty scenarios
│   ├── sdi.py                  # TAG A4.2 screening, impact matrix, distributional analysis, mitigation
│   ├── distributional.py       # A4.2 casualty-risk post-processing and the shared weighted Gini
│   ├── place_based.py          # TAG A4.3 place profiles, benefit distribution, regeneration scores
│   ├── evaluation.py           # TAG E1 monitoring and evaluation plan
│   ├── portfolio.py            # option comparison, efficient frontier, staged decisions
│   ├── exports.py              # portable CSV/JSON/HTML/ZIP export bundle
│   ├── sifting.py              # Stage 1 EAST sifting + TAG M4 switching values
│   ├── wei.py                  # Wider Economic Impacts (TAG A2.1)
│   ├── strategy.py             # methodology and data strategy advisor (TAG M1.2)
│   ├── healthy_streets.py      # TfL Healthy Streets junction scoring
│   ├── junction.py             # Webster signal timing, delays, bus priority, conflict exposure
│   ├── junction_sumo.py        # SUMO XML export/import and round-trip loss report
│   ├── junction_vissim.py      # VISSIM XML export/import and round-trip loss report
│   ├── junction_io.py          # shared XML and round-trip helpers for the connectors
│   ├── safety.py               # STATS19 normalisation, empirical-Bayes before/after, near misses
│   ├── cycling.py              # WebTAG A5.1 cycle level of service and latent cycling demand
│   ├── tour_abm.py             # tour/activity-based microsimulation
│   ├── bid_rent.py             # endogenous bid-rent land market
│   ├── flyvbjerg_audit.py       # forecast-inaccuracy profile + Five Case governance
│   ├── data_fusion.py          # small-thick + large-thin data fusion
│   ├── consensus.py            # multi-stakeholder consensus (ROC weights)
│   ├── inspector.py            # glass-box O-D derivation inspector
│   ├── teaching.py             # progressive WebTAG teaching layer and lesson API
│   ├── observations.py         # observation record validation (counts, GPS, AVL, SP, ...)
│   ├── validation.py           # GEH, count validation, bus-delay benchmarks
│   ├── calibration.py          # count-file calibration against assigned link flows
│   ├── reporting.py            # AST, Five Cases, reports, charts, maps, exports
│   ├── model.py                # orchestration
│   ├── web.py                  # stdlib HTTP server + JSON API
│   ├── http_common.py          # HTTP helpers shared by the two web servers
│   ├── research_cli.py         # research subcommands: abm / bid-rent / governance / validation / junction / safety / serve
│   ├── research_web.py         # standalone research web UI
│   └── static/                 # offline HTML/CSS/JS workspace, research UI, Imperial fonts and wordmark
└── tests/                      # pytest suite across maths, data, CLI, web, studio API and design
```

## Install

Python 3.11+ with `numpy`, `matplotlib`, `networkx` and `pillow` (declared in
`pyproject.toml`), plus `pytest` for the test suite. `python-pptx` is only needed for the
presentation builders in `scripts/` (`pip install -e ".[deck]"`); `requests` is only
needed for live data downloads and the online tests (`pip install -e ".[online]"`).

```powershell
python -m pip install -e ".[dev]"   # engine + pytest + requests
```

## Quick start

```powershell
# Scaffold a new scheme
python -m imperialtag init --name "Manchester Metro Extension"

# Run the benchmark appraisals offline
python -m imperialtag run --scenario scenarios/wlo.json
python -m imperialtag run --scenario scenarios/sl11.json

# Launch the web workspace (localhost only, no external services)
python -m imperialtag serve --open

# Build or refresh the UK evidence cache
python -m imperialtag data --online

# Check the cache and run every scenario
python -m imperialtag verify --scenarios

# TAG M4 uncertainty: proportionality and bespoke scenarios
python -m imperialtag uncertainty --scenario scenarios/wlo.json --run

# Portable bundle, or an editable PowerPoint deck
python -m imperialtag export --scenario wlo
python -m imperialtag export --scenario wlo --format pptx
```

## UK policy packs and Stage 1 sifting

`scenarios/uk_packs/` holds twelve calibrated UK regional and policy benchmarks: Manchester
Bee Network £2 Hopper fare reform, Birmingham CAZ revenue hypothecation, Leeds Mass Transit
LRT, Bristol BRT Express stop-skipping (severance audit), Edinburgh South Suburban reopening,
Cardiff Metro frequency with transit-oriented development, Nottingham workplace parking levy,
Oxford bus franchising, Glasgow Subway modernisation, Cambridge congestion charge, Newcastle
Metro renewal and Southampton port access. They validate against the same scenario schema as
every other scenario and each runs through `run_model` + `assemble_result` in under five
seconds.

`imperialtag.sifting` adds the Stage 1 toolkit:

```python
from pathlib import Path

from imperialtag.config import load_scenario
from imperialtag.sifting import compute_switching_values, east_sift

packs = [load_scenario(path) for path in sorted(Path("scenarios/uk_packs").glob("*.json"))]

sift = east_sift(packs)                 # Strategic / Economic / Managerial / Financial / Commercial RAG
sv = compute_switching_values(packs[0])  # BCR break-evens at 1.0 (Low VfM) and 2.0 (High VfM)
```

Switching values are computed for capital cost overrun, demand shortfall, value-of-time growth
and dependent-development land-use growth, using `scipy.optimize.brentq` when scipy is
installed and bisection otherwise (DfT TAG Unit M4).

## Research modules

The CIVE70120 research modules run on their own CLI and web UI without touching the
appraisal CLI:

```powershell
python -m imperialtag.research_cli abm --json          # six-dimension policy matrix + tour emissions
python -m imperialtag.research_cli bid-rent --input @market.json
python -m imperialtag.research_cli governance --mode road --exposure trip_generation=0.9
python -m imperialtag.research_cli serve --open        # research UI on 127.0.0.1:8601
```

The same subcommands are reachable through the main CLI as
`python -m imperialtag research <subcommand>`. JSON arguments accept inline JSON or
`@file`, every command runs on built-in demo data when no input is given, and `--json`
gives machine-readable output. The web workspace exposes them under the Advanced tab's
Research Lab (`GET /api/research/<tool>` for sifting, switching, abm, bid-rent and
flyvbjerg; `POST /api/research/{abm,bid-rent,governance}`).

Each run writes 20 artefacts to `outputs/<slug>/` (gitignored): `state.json`,
`appraisal.json`, `result.json`, `ast.json/md`, `tee.csv`, `public_accounts.csv`, `amcb.csv`,
`sdi.csv`, `sensitivity.csv`, `annual.csv`, `monte_carlo_summary.csv`, `tornado.png/svg`,
`monte_carlo.png/svg`, `map.png/svg`, `report.md` and `report.html`.

## Web workspace

`python -m imperialtag serve` starts a stdlib HTTP server on `127.0.0.1:8600`. The frontend is
hand-written HTML/CSS/JS (Leaflet is vendored locally, no CDN, fully offline), styled per
[`DESIGN_SPEC.md`](DESIGN_SPEC.md). It provides a scenario switcher, live sliders for headway,
fare, value of time, capex and land-use growth, an interactive corridor map with offline basemap,
layer toggles and a legend, AST/TEE/Public Accounts/AMCB/SDI tables, Tornado and Monte Carlo
charts, the rendered report and one-click ZIP export. The server has no login: it binds
localhost by default, rejects non-local host names (DNS rebinding) and cross-origin writes, and only
`wlo` and `sl11` are protected from deletion.

The **Scenario Creator** (`#studio`) mirrors the WLO/SL11 brief structure: strategic context with
UK place search and policy archetypes, existing versus proposed service tables synchronised with
click-on-map stop placement, and appraisal inputs (land-use growth, car surcharge, capex/opex,
optimism bias, raw JSON sync, save-and-run, option comparison).

| Method | Path | Purpose |
| :--- | :--- | :--- |
| GET | `/api/scenarios` | Scenario list with cached KPI summaries |
| GET | `/api/scenario/<slug>` | Scenario JSON plus the full appraisal result |
| POST | `/api/scenarios` | Validate, save, run and export a scenario; returns `state.json` |
| POST | `/api/scenarios/<slug>/clone` | Clone an option to a new slug |
| DELETE | `/api/scenarios/<slug>` | Delete a user scenario (benchmarks `wlo` and `sl11` are protected) |
| GET | `/api/suggest?lon=&lat=&q=` | UK place/station name search, nearest NaPTAN stop and LAD/MSOA/LSOA zone |
| GET | `/api/derive?scenario=&origin=&destination=` | Glass-box O-D derivation trace for one zone pair |
| GET | `/api/research/meta` | Research Lab metadata (tools and dimensions) |
| GET | `/api/research/<tool>` | Research Lab tool for a scenario: `sifting`, `switching`, `abm`, `bid-rent`, `flyvbjerg` |
| POST | `/api/research/{abm,bid-rent,governance}` | Run a research module on a JSON payload |
| GET | `/research` | Standalone research UI (also served on port 8601 by `research_cli serve`) |
| GET | `/tiles/{z}/{x}/{y}.png` | Cached offline basemap tile (proxy-cached when online, vector UK tile offline) |
| POST | `/api/evaluate` | `{"scenario": "wlo", "overrides": {...}}` -> result |
| GET | `/api/export/<slug>` | ZIP appraisal pack |
| GET | `/api/health` | Liveness and version |

## Scenario schema

A scenario is validated by `imperialtag.config.validate_scenario`:

```jsonc
{
  "schema": "imperialtag.scenario/1",
  "name": "West London Orbital",
  "slug": "wlo",
  "description": "...",
  "study_area": {"centre": [-0.27, 51.53], "bbox": [-0.46, 51.44, -0.13, 51.62]},
  "zones": [{"id": "hounslow", "name": "Hounslow", "lon": -0.362, "lat": 51.4728,
             "population": 103000, "employment": 28000, "car_ownership": 0.44,
             "imd_decile": 5, "borough": "Hounslow"}],
  "stations": [{"id": "st-hounslow", "name": "Hounslow", "lon": -0.3617,
                "lat": 51.4719, "zone": "hounslow"}],
  "services": [{"id": "wlo", "name": "West London Orbital", "mode": "rail",
                "stops": ["st-hounslow", "st-lionel-road"], "headway_min": 10,
                "speed_kmh": 45, "fare": 2.8, "in_base": false, "in_scheme": true,
                "policy_target": true}],
  "assumptions": {
    "values": {"vot_business_hr": 35, "vot_commute_hr": 7, "vot_leisure_hr": 7,
               "logit_lambda": 0.08, "gravity_lambda": 0.1, "logsum_beta": 0.08},
    "appraisal": {"capex_m": 1100, "opex_m_per_year": 28, "optimism_bias_pct": 40,
                  "land_use_growth": {"population_pct": 9, "employment_pct": 12}}
  }
}
```

- `in_base` / `in_scheme` select the do-minimum and do-something networks.
- `policy_target: true` marks services scaled by the web/CLI levers.
- `junction` takes one junction object or a list of variants. Each variant may set
  `in_base` / `in_scheme` (default `false` / `true`, the legacy scheme-only meaning), so
  a do-minimum and an improved signal plan can be appraised together:
  `[{"id": "monument-base", "in_base": true, "in_scheme": false, ...},
    {"id": "monument-scheme", "in_base": false, "in_scheme": true, ...}]`.
  Variants produce `junction` (the scheme analysis), `junctions` (all) and, when both
  cases exist, `junction_comparison` (base minus scheme; positive is an improvement).
  Base factors also restrain the base network in the displaced-traffic reassignment.
- `station_access` adds walking-equivalent minutes at named stations, separately for
  the two cases: `[{"station": "st-x", "base_min": 4, "scheme_min": 1}]`. It represents
  inaccessible stations (stairs, no lift) and enters cost as access/egress walk time
  and interchange burden.
- `car_network` adds car minutes to named zone pairs, per case:
  `[{"origin": "z1", "destination": "z2", "penalty_min": 6, "in_base": false,
  "in_scheme": true}]`. The car network is zone-to-zone, so this penalises the OD
  pair, not a geometric link - model a bridge closure by penalising the pairs that
  cross it.
- `python -m imperialtag init` writes a complete minimal example.

### Observed data

The optional `observed` block feeds real counts, bus delays and STATS19 casualties into
the appraisal. Each dataset is a list of records or `{"records": [...]}` /
`{"path": "file.csv"}`; relative paths resolve against the scenario file's directory.
Precedence is **scenario-supplied > cached dataset > deterministic fallback**:

```jsonc
"observed": {
  "traffic_counts": [{"link_id": "z0->z1", "observed_flow": 842, "capacity": 1000}],
  "bus_delays": {"path": "tfl_bus_delays.csv"},
  "stats19": {"path": "stats19_collisions.json"},
  "exposure_by_group": {"Cyclist": 1200000}
}
```

- **Traffic counts** validate against the assigned UE link flows. Link ids match
  case- and whitespace-insensitively as `origin->destination` (`=>` and `→` are
  accepted, `origin` + `destination` fields are combined); unmatched ids are skipped
  and reported in `observed_data.validation.counts.unmatched`.
- **Bus delays** benchmark against the TfL Monument forecasts. When a `junction` block
  is present its average bus delay supplies the peak value, since junction flows are
  a peak-hour model.
- **STATS19 casualties** feed `safety.casualty_risk`. Exposure defaults to daily
  person-trips by mode in the scheme case (each group maps to walk/cycle/bus/rail/car;
  unmapped groups get the mean), and `exposure_by_group` overrides any group. It is a
  trip-based proxy for comparing risk, not vehicle-km.
- The resulting blocks (`observed_data.validation`, `observed_data.casualty_risk`,
  `observed_data.exposure`) appear in the model result, the assembled result, the AST
  and the teaching evidence. The older top-level `validation` and `safety` blocks are
  unchanged.

## Method notes

- **Generalised cost:** `c_ijk = m_ijk + v*(t_ivt + w_walk*t_walk + w_wait*t_wait + w_int*N_int)`
  with values of time Business £35/h, Commute £7/h and Leisure £7/h.
- **Mode shift:** `P1_ijk ∝ P0_ijk * exp(-lambda * delta_c_ijk)` (WebTAG Unit M2.1), normalised so
  shares sum to one.
- **Crowding:** the `crowding` result block derives daily in-vehicle passenger-hours per
  service, average and peak load factors and standing time from the modelled demand.
  The peak is the daily average times `crowding_peak_factor` (default 1.6);
  `crowding_alpha` (default 0.3) sets the in-vehicle-time inflation above capacity and
  `service_hours_per_day` (default 16) the capacity window. `crowding_iterations`
  (default 0, opt-in) feeds the multipliers back into costs until they settle, with
  `crowding_tolerance` (default 0.01) as the stopping rule.
- **Distribution:** `T_ijk = A'_i O_i B'_j D_j exp(-lambda c_ijk)` with the composite
  `C_ij = -(1/beta) ln(sum_k exp(-lambda c_ijk))`, solved by doubly constrained IPF.
- **Discounting:** the HM Treasury 2026 schedule by default - 3.00% for years 1-30, 2.50%
  for years 31-75 and 2.25% after (revised 28 October 2026). A scenario can set
  `discount.vintage: "legacy"` or explicit `rate_1`/`rate_2`/`switch_year` to reproduce
  the pre-2026 3.5%/3.0% profile.
- **Rule of a Half:** `delta_CS_ij = 0.5*(T0_ij + T1_ij)*(GC0_ij - GC1_ij)`.
- **Value for Money:** the DfT 2024 framework by default - Very Poor <= 0, Poor 0-1, Low 1-1.5,
  Medium 1.5-2, High 2-4, Very High > 4 - presented as a single monetised BCR with the
  Initial/Adjusted/Indicative levels. `assumptions.appraisal.vfm_framework: "legacy"` restores
  the older 5-band thresholds (Poor < 1.0 ... Very High >= 2.5).
- **Externalities:** car vehicle-km valued for greenhouse gases, air quality, noise,
  congestion and accidents, attributed to the mode-shift effect at base OD totals;
  induced car-km is reported separately. Greenhouse gases use the TAG Data Book A3.4.1
  carbon value path (2023 prices, car tailpipe emissions), with a Carbon Summary Table in
  the appraisal result; setting `appraisal.carbon_enabled: false` falls back to the flat
  per-km GHG rate.

## Data pipeline

Every dataset passes through `ensure_dataset`, which returns a verified cache entry, tries the live
source only with `--online`, and otherwise writes a deterministic UK-calibrated fallback. The
manifest at `data/cache/manifest.json` records status, source, records, bytes, SHA-256 and any error.

| Dataset | Live source | Notes |
| :--- | :--- | :--- |
| UK local authority districts (`lad_uk.geojson`) | ONS Open Geography (ArcGIS) | UK-wide, bbox `[-8.65, 49.86, 1.77, 60.86]` |
| Census 2021 (`census_uk.csv`) | Nomis / ONS | England & Wales local authorities (Scotland's 2022 census is not in the 2021 table) |
| IMD deciles (`imd_uk.csv`) | ONS ArcGIS lookups (England, Scotland, Wales, NI) | UK-wide deciles, computed within each nation |
| NaPTAN stops (`naptan_uk.csv`) | DfT NaPTAN access-nodes API | UK-wide, nearest-stop index in `spatial.py` |
| Borough / MSOA / LSOA boundaries | ONS Open Geography (ArcGIS) | London detail retained for fine-grained search |
| Walk / drive / rail graphs (`.graphml`) | OpenStreetMap via Overpass | deterministic fallback when mirrors are unavailable |
| Basemap tiles | CartoDB Positron / OpenStreetMap | UK overview z6-8 and eight metros z11-13; vector UK fallback |
| Traffic counts (`traffic_counts.csv`) | DfT road traffic statistics (AADF) | `data --online` only; deterministic demo fallback |
| Bus delays (`bus_delays.csv`) | TfL bus performance via London Datastore | `data --online` only; deterministic demo fallback |
| STATS19 (`stats19.json`) | DfT road safety open data | `data --online` only; deterministic demo fallback |

The observed-data live sources are fetched only by `python -m imperialtag data --online`
(they are large and optional); a run always works offline from the cache or fallback.
`python -m imperialtag verify` re-checks every file against its manifest checksum.

## Testing and verification

```powershell
python -m pytest -q
```

The suite covers the Furness marginal error, logit and M2.1 shares, the Rule
of a Half identity, Green Book discount factors, ASC calibration, walksheds and equity flags,
cache determinism and tamper detection, GraphML round-trips, end-to-end runs of the benchmarks,
the CLI scaffold, the full web API including ZIP export, UK place search, tile pixel variance, map
projection spans, a design audit rejecting framework colours, forbidden fonts and external URLs,
the research CLI/web modules and the Healthy Streets junction scoring.

## Design

The UI follows [`DESIGN_SPEC.md`](DESIGN_SPEC.md): Imperial Blue `#0000CD`, Navy `#000080`,
Cream `#FBF7DC`, Light Grey `#F5F5F5`, Charcoal `#232333`, Slate Grey `#708090`, the official
10-hue data-visualisation sequence, Imperial Sans Display/Text with an Arial fallback, an 8 px
spacing scale and the 12-column 1280 px grid. The map keeps the Imperial chrome and adds four
semantic, high-contrast corridor classes.

## Roadmap

`ROADMAP.md` is the release plan through mid-2028 (v2.0.1 to v3.0); `CHANGELOG.md`
records what shipped in each release.

## Limitations

This is a strategic appraisal tool for comparative policy analysis and teaching. It uses a network
abstraction over zone centroids, simplified fare rules and indicative externality values; it is not
a substitute for a scheme business case, a detailed assignment model or DfT sign-off. Where public
OSM mirrors are unavailable, the cached deterministic graph fallbacks are used and labelled as
such. The offline basemap is a cached raster and deep zoom can soften it. Default values of time,
external costs and discount rates are now the verified TAG Data Book and HM Treasury values with
provenance in `params.py`, but many TAG methods are simplified, so treat absolute BCRs as
indicative (`docs/TAG_COVERAGE.md` records what is implemented, partial or out).

## Licence

MIT - see `LICENSE`.
