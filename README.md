# ImperialTAG

**UK Transport Planning & Policy Appraisal Suite** - a WebTAG-style, Five Cases transport appraisal
engine with a UK-wide evidence base and an interactive Imperial-branded web workspace.

Built for CIVE70120 at Imperial College London.

---

## What it does

| Capability | Implementation |
| :--- | :--- |
| Scenario-as-data | One validated JSON file per scheme: zones, stops, services, assumptions, costs |
| Multimodal demand | Rail / bus / car network generalised costs, mode-choice logit calibrated to UK targets |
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
├── DESIGN_SPEC.md              # Imperial design rules extracted from the brand authority
├── README.md
├── pyproject.toml
├── scenarios/
│   ├── wlo.json                # West London Orbital benchmark
│   ├── sl11.json               # Superloop SL11 benchmark
│   └── uk_packs/               # Six calibrated UK regional/policy benchmarks
│       ├── manchester_bee_fare_cap.json
│       ├── birmingham_caz_hypothecation.json
│       ├── leeds_mass_transit.json
│       ├── bristol_brt_express.json
│       ├── edinburgh_rail_reopening.json
│       └── cardiff_metro_tod.json
├── src/imperialtag/
│   ├── cli.py                  # init / run / data / serve / verify
│   ├── config.py               # scenario schema, defaults, validation, policy overrides
│   ├── data_pipeline.py        # UK evidence base download + cache + fallback
│   ├── spatial.py              # walksheds, Hansen accessibility, equity audit, spatial index
│   ├── generalised_cost.py     # multimodal routing, generalised cost, M2.1 logit
│   ├── distribution.py         # Furness IPF, doubly constrained gravity
│   ├── cba.py                  # discounting, TEE, PA, AMCB, SDI, VfM, Monte Carlo, Tornado
│   ├── sifting.py              # Stage 1 EAST sifting + TAG A2.2 switching values
│   ├── reporting.py            # AST, Five Cases, reports, charts, maps, exports
│   ├── model.py                # orchestration
│   ├── web.py                  # stdlib HTTP server + JSON API
│   └── static/                 # offline HTML/CSS/JS workspace, Imperial fonts and wordmark
├── src/londontag/              # backwards-compatibility shim re-exporting imperialtag
└── tests/                      # pytest suite across maths, data, CLI, web, studio API and design
```

## Install

Python 3.10+ with `numpy`, `pandas`, `matplotlib`, `networkx` and `shapely` (declared in
`pyproject.toml`), plus `pytest` for the test suite.

```powershell
python -m pip install -e .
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
```

The legacy entry points `python -m londontag` and `import londontag` keep working through the
compatibility shim in `src/londontag/`.

## UK policy packs and Stage 1 sifting

`scenarios/uk_packs/` holds six calibrated UK regional and policy benchmarks: Manchester Bee
Network £2 Hopper fare reform, Birmingham CAZ revenue hypothecation, Leeds Mass Transit LRT,
Bristol BRT Express stop-skipping (severance audit), Edinburgh South Suburban reopening, and
Cardiff Metro frequency with transit-oriented development. They validate against the same
scenario schema as every other scenario and each runs through `run_model` + `assemble_result`
in under five seconds.

`imperialtag.sifting` adds the Stage 1 toolkit:

```python
from imperialtag.config import load_scenario
from imperialtag.sifting import compute_switching_values, east_sift

packs = [load_scenario("scenarios/uk_packs/" + name) for name in (
    "manchester_bee_fare_cap.json", "birmingham_caz_hypothecation.json",
    "leeds_mass_transit.json", "bristol_brt_express.json",
    "edinburgh_rail_reopening.json", "cardiff_metro_tod.json")]

sift = east_sift(packs)                 # Strategic / Economic / Managerial / Financial / Commercial RAG
sv = compute_switching_values(packs[5])  # BCR break-evens at 1.0 (Low VfM) and 2.0 (High VfM)
```

Switching values are computed for capital cost overrun, demand shortfall, value-of-time growth
and dependent-development land-use growth, using `scipy.optimize.brentq` when scipy is
installed and bisection otherwise (DfT TAG Unit A2.2).

Each run writes 20 artefacts to `outputs/<slug>/`: `state.json`, `appraisal.json`, `result.json`,
`ast.json/md`, `tee.csv`, `public_accounts.csv`, `amcb.csv`, `sdi.csv`, `sensitivity.csv`,
`annual.csv`, `monte_carlo_summary.csv`, `tornado.png/svg`, `monte_carlo.png/svg`,
`map.png/svg`, `report.md` and `report.html`.

## Web workspace

`python -m imperialtag serve` starts a stdlib HTTP server on `127.0.0.1:8600`. The frontend is
hand-written HTML/CSS/JS (Leaflet is vendored locally, no CDN, fully offline), styled per
[`DESIGN_SPEC.md`](DESIGN_SPEC.md). It provides a scenario switcher, live sliders for headway,
fare, value of time, capex and land-use growth, an interactive corridor map with offline basemap,
layer toggles and a legend, AST/TEE/Public Accounts/AMCB/SDI tables, Tornado and Monte Carlo
charts, the rendered report and one-click ZIP export.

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
- The legacy schema string `londontag.scenario/1` is accepted and canonicalised to
  `imperialtag.scenario/1`.
- `python -m imperialtag init` writes a complete minimal example.

## Method notes

- **Generalised cost:** `c_ijk = m_ijk + v*(t_ivt + w_walk*t_walk + w_wait*t_wait + w_int*N_int)`
  with values of time Business £35/h, Commute £7/h and Leisure £7/h.
- **Mode shift:** `P1_ijk ∝ P0_ijk * exp(-lambda * delta_c_ijk)` (WebTAG Unit M2.1), normalised so
  shares sum to one.
- **Distribution:** `T_ijk = A'_i O_i B'_j D_j exp(-lambda c_ijk)` with the composite
  `C_ij = -(1/beta) ln(sum_k exp(-lambda c_ijk))`, solved by doubly constrained IPF.
- **Discounting:** 3.5% for years 0-30 and 3.0% for years 31-60, per the HM Treasury Green Book.
- **Rule of a Half:** `delta_CS_ij = 0.5*(T0_ij + T1_ij)*(GC0_ij - GC1_ij)`.
- **Value for Money:** DfT thresholds - Poor < 1.0, Low 1.0-1.5, Medium 1.5-2.0, High 2.0-2.5,
  Very High >= 2.5.
- **Externalities:** car vehicle-km valued for greenhouse gases, air quality, noise, congestion and
  accidents, attributed to the mode-shift effect at base OD totals; induced car-km is reported
  separately.

## Data pipeline

Every dataset passes through `ensure_dataset`, which returns a verified cache entry, tries the live
source only with `--online`, and otherwise writes a deterministic UK-calibrated fallback. The
manifest at `data/cache/manifest.json` records status, source, records, bytes, SHA-256 and any error.

| Dataset | Live source | Notes |
| :--- | :--- | :--- |
| UK local authority districts (`lad_uk.geojson`) | ONS Open Geography (ArcGIS) | UK-wide, bbox `[-8.2, 49.9, 1.8, 60.9]` |
| Census 2021 (`census_uk.csv`) | Nomis / ONS | UK-wide population, employment, car ownership |
| IMD deciles (`imd_uk.csv`) | English Indices of Deprivation (ONS lookup) | UK-wide deciles |
| NaPTAN stops (`naptan_uk.csv`) | DfT NaPTAN access-nodes API | UK-wide, nearest-stop index in `spatial.py` |
| Borough / MSOA / LSOA boundaries | ONS Open Geography (ArcGIS) | London detail retained for fine-grained search |
| Walk / drive / rail graphs (`.graphml`) | OpenStreetMap via Overpass | deterministic fallback when mirrors are unavailable |
| Basemap tiles | CartoDB Positron / OpenStreetMap | UK overview z6-8 and eight metros z11-13; vector UK fallback |

`python -m imperialtag verify` re-checks every file against its manifest checksum.

## Testing and verification

```powershell
python -m pytest -q
```

The suite covers the Furness marginal error, logit and M2.1 shares, the Rule of a Half identity,
Green Book discount factors, ASC calibration, walksheds and equity flags, cache determinism and
tamper detection, GraphML round-trips, end-to-end runs of both benchmarks, the CLI scaffold, the
full web API including ZIP export, UK place search, tile pixel variance, map projection spans and a
design audit rejecting framework colours, forbidden fonts and external URLs.

## Design

The UI follows [`DESIGN_SPEC.md`](DESIGN_SPEC.md): Imperial Blue `#0000CD`, Navy `#000080`,
Cream `#FBF7DC`, Light Grey `#F5F5F5`, Charcoal `#232333`, Slate Grey `#708090`, the official
10-hue data-visualisation sequence, Imperial Sans Display/Text with an Arial fallback, an 8 px
spacing scale and the 12-column 1280 px grid. The map keeps the Imperial chrome and adds four
semantic, high-contrast corridor classes.

## Limitations

This is a strategic appraisal tool for comparative policy analysis and teaching. It uses a network
abstraction over zone centroids, simplified fare rules and indicative externality values; it is not
a substitute for a scheme business case, a detailed assignment model or DfT sign-off. Where public
OSM mirrors are unavailable, the cached deterministic graph fallbacks are used and labelled as
such. The offline basemap is a cached raster and deep zoom can soften it.
