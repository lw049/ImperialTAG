# Audit ledger

Every finding raised by the ten concurrent reviewers of ImperialTAG (15-16 December
2026) and its disposition. The reviews covered the v2.6.0 tree; fixes landed after it
on `feat/bicycle-mode`.

- **Fixed** - the finding is closed, with the commit that closed it.
- **Accepted** - a deliberate decision, with the reason and the trigger to revisit.
- **Partial** - the main risk is closed and the rest is accepted.

Summary: **85 findings - 79 fixed, 6 accepted or partial.** The accepted ones are
T5, T8, D8, P8, F8 and N6, explained at the end of each table and in
[Accepted risks](#accepted-risks).

Commit key: `1bd80c0` guards/census, `a1afb7d` Kendall tau and security tests,
`cf32e99` WEI/year/income, `b67da7a` interchange penalty, `6430fb6` ASC calibration,
`8ef7d65` fusion/manifest, `a0341fc` nested vectorisation, `6746622` docs refresh,
`d05a9b9` EAST/Healthy Streets/bid-rent, `a4a4689` edge-case guards, `90f45c4`
HTTP/cache HTTP hardening, `e9ade60` tile manifest/OSM extent, `1343357` last small
findings, `f82fd1b` test hygiene, `eb2e88d` assignment performance, `1815d60`
multi-class, `5d489b1` workspace/research/packaging, `f541ad4` map render,
`df1b0ab` loopback writes and numerical tail, `acea866` final five.

## Security (6/6)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| S1 | Unvalidated scenario slug used as a CLI output path | Fixed | `1bd80c0` - `SLUG_RE` enforced in `validate_scenario` |
| S2 | No cap on zones/stops/services (memory exhaustion) | Fixed | `1bd80c0` - 500 zones, 2,000 stations/services |
| S3 | Side-effect GETs (export, tiles) reachable cross-site | Fixed | `90f45c4` - `Sec-Fetch-Site: cross-site` rejected |
| S4 | LAN bind has no access control; research server warns nothing | Fixed | `1343357` warning; `df1b0ab` POST/DELETE loopback-only unless `--allow-remote-writes` |
| S5 | Unbounded research payloads (zones x bidders) | Fixed | `5d489b1` - 200 each, 1,000 iterations |
| S6 | Predictable temp file names | Fixed | `90f45c4` - `tempfile.mkstemp` |

## Test quality (6 fixed, 2 accepted)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| T1 | Static-traversal test never reaches the guard (client normalises the URL) | Fixed | `a1afb7d` - encoded `..%2F` |
| T2 | DELETE Host/Origin guards untested | Fixed | `a1afb7d` |
| T3 | Tile tests hit the network and write the committed cache | Fixed | `1bd80c0` - downloads disabled in tests |
| T4 | Discount schedule/vintage validation untested | Fixed | `acea866` |
| T5 | `discard_body` fallback branches untested | Accepted | Three one-line `close_connection` branches; a stub-handler harness costs more than it protects. Revisit if body handling grows. |
| T6 | Wall-clock asserts in correctness tests | Fixed | `f82fd1b` |
| T7 | Export test depends on repo `outputs/` and can pass on stale files | Fixed | `f82fd1b` |
| T8 | Assertions that cannot fail (`code in (0, 1)`, bare `assert errors`) | Accepted | Weak, not false; new tests assert specific messages. |

## Data integrity (7 fixed, 1 accepted)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| D1 | Census car ownership counted car-free households as owners (100% everywhere) | Fixed | `1bd80c0` - cache regenerated (Hartlepool 70.4%) |
| D2 | `data --force` overwrote a valid cache with the fallback | Fixed | `1bd80c0` |
| D3 | `fallback_lsoa` crashed on real MSOA boundaries | Fixed | `1343357` |
| D4 | 1,325 committed tile PNGs outside the manifest | Fixed | `e9ade60` - manifest rebuilt over all 2,110 |
| D5 | Committed OSM fallbacks are a west-London patch, not the current generator output | Fixed | `e9ade60` - extent pinned in the manifest and documented; regenerating would add tens of MB of synthetic data |
| D6 | `is_cached("tiles")` ignored checksums | Fixed | `90f45c4` |
| D7 | Manifest stored a machine-specific absolute path | Fixed | `8ef7d65` - repo-relative POSIX paths |
| D8 | `study_area` is documented and carried but read by no code | Accepted | It bounds the scheme for a human reader and is asserted by scenario tests. Revisit when the map or data fetch consumes it. |

## Performance (7 fixed, 1 partial)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| P1 | Nested-logit report runs a Python logit per OD pair | Fixed | `a0341fc` - batched, equivalence-tested |
| P2 | Fusion attribute IPFs never converge (2,000 iterations each) | Fixed | `1343357` - capped at 100 |
| P3 | Transit egress recomputed per origin-destination pair | Fixed | `1343357` - once per zone |
| P4 | OD network rebuilt three times per run | Fixed | `eb2e88d` - reused when availability matches |
| P5 | ASC calibration never converged and saturated the logit | Fixed | `6430fb6` - Newton step + feasible-target projection |
| P6 | Path-size segments recomputed per OD pair and purpose | Fixed | `eb2e88d` - cached per service |
| P7 | Run cache bounded by entry count, not bytes | Fixed | `90f45c4` - byte budget, base run pinned, pre-run key |
| P8 | Whole workspace re-renders on every slider tick | Partial | `f541ad4` - the expensive Leaflet rebuild is now lazy; the remaining panels are cheap HTML strings |

## Frontend (9 fixed, 1 accepted)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| F1 | Scenario switch could display a result matching no visible setting | Fixed | `1bd80c0` - no evaluation during load, slug-checked response |
| F2 | Tile tests downloaded and wrote into `data/tiles` | Fixed | `1bd80c0` |
| F3 | Wall-clock assert in the end-to-end test | Fixed | `f82fd1b` |
| F4 | `loadDerivation`/`searchPlaces` applied stale async responses | Fixed | `5d489b1` - sequence guards |
| F5 | Raw JSON drawer destroyed focus after each 450 ms refresh | Fixed | `5d489b1` - skipped while focused, refreshed on blur |
| F6 | Stale derived UI state after a scenario switch | Fixed | `5d489b1` research reset; `acea866` `mode_choice` default |
| F7 | Raw drawer accepted nested garbage and broke rendering | Fixed | `acea866` - entries must be objects |
| F8 | No behavioural JS test, only a syntax check | Accepted | No DOM harness; the pure helpers and queue are covered by review plus `node --check` and design invariants. Revisit with a headless runner. |
| F9 | Wheel install finds no scenarios and writes into site-packages | Fixed | `5d489b1` - scenarios, outputs and data fall back to the working directory |
| F10 | Roadmap "verified" table stale | Fixed | `6746622` |

## Model, web and data (10/10)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| R1 | NaN/Infinity overrides accepted, routing hangs | Fixed | `1bd80c0` - finite check |
| R2 | Slug used as a path (see S1) | Fixed | `1bd80c0` |
| R3 | Valid JSON that is not an object crashes | Fixed | `1bd80c0` - `ScenarioError` |
| R4 | Optional blocks not type-checked | Fixed | `1bd80c0` |
| R5 | A result from the old file could be cached under the new stamp | Fixed | `90f45c4` - key captured before the run |
| R6 | `/api/suggest` accepts non-finite coordinates | Fixed | `1bd80c0` |
| R7 | Benchmark protection depended on the file existing | Fixed | `a4a4689` |
| R8 | `is_cached("tiles")` only checked existence | Fixed | `90f45c4` |
| R9 | Research server ignored chunked POST bodies | Fixed | `90f45c4` - drained then rejected |
| R10 | Place search rescanned 401k stops per request | Fixed | `90f45c4` - lowercase rows precomputed |

## Demand and network (7/7)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| M1 | Per-service interchange penalty inert in the reported cost | Fixed | `b67da7a` - realised penalty on the Leg |
| M2 | Mixed-logit comparison used `lam=1` | Fixed | `d05a9b9` |
| M3 | Unassessed Healthy Streets metrics reported as zero-score red flags | Fixed | `d05a9b9` |
| M4 | Bid-rent accepted non-finite supply/demand | Fixed | `d05a9b9` |
| M5 | Mixed-logit softmax returned NaN when all alternatives were unavailable | Fixed | `a4a4689` |
| M6 | `furness(max_iter=0)` raised `UnboundLocalError` | Fixed | `a4a4689` |
| M7 | Collision severities keyed two different ways | Fixed | `a4a4689` |

## Economics and appraisal (10/10)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| E1 | WEI monetisation unbounded (quadrillion-scale for wlo) | Fixed | `cf32e99` - exponential deterrence, clipping, regression bound |
| E2 | `mean_change_pct` was a fraction where consumers expect percent | Fixed | `cf32e99` |
| E3 | EAST rated "Very Poor" above "Poor" and never discarded it | Fixed | `d05a9b9` - one ordered score table |
| E4 | `kendall_tau` returned the opposite sign | Fixed | `a1afb7d` |
| E5 | Fused attribute means exploded on zero-flow cells | Fixed | `8ef7d65` |
| E6 | `evaluation_design` never saw capex | Fixed | `a4a4689` - KPI fallback |
| E7 | `wei_appraisal` ignored `employment_scheme` | Fixed | `cf32e99` |
| E8 | Cycle SDI trigger fired with no cycle change | Fixed | `acea866` |
| E9 | `carbon_summary` crashed on an empty horizon | Fixed | `a4a4689` |
| E10 | Annual table did not reconcile with discounted benefits | Fixed | `cf32e99` - active-travel row |

## Numerical (7 fixed, 1 accepted)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| N1 | WEI agglomeration identically zero | Fixed | `cf32e99` |
| N2 | Monte Carlo optimism bias not centred on the appraisal case | Fixed | `1bd80c0` |
| N3 | Benefits started in year 1 while capex spans construction | Fixed | `cf32e99` |
| N4 | Income effect and IMD proxy reversed | Fixed | `cf32e99` |
| N5 | Carbon stream priced one year early | Fixed | `df1b0ab` |
| N6 | Nested and MNL composite costs disagree by λ/β when β ≠ λ | Accepted | Latent: no shipped scenario sets `logsum_beta` different from `logit_lambda`, and changing the nested composite would move every benchmark. Revisit when β is tuned. |
| N7 | EM-DSS read the 4-dp rounded BCR | Fixed | `df1b0ab` |
| N8 | SDI group sensitivities applied twice | Fixed | `df1b0ab` |

## Documentation (10/10)

| ID | Finding | Status | Evidence |
| :--- | :--- | :--- | :--- |
| C1 | `TAG_PARAMETERS.md` listed scenario overrides as current defaults | Fixed | `6746622` - labelled a snapshot |
| C2 | `TAG_COVERAGE.md` notes contradicted shipped modules | Fixed | `6746622` |
| C3 | `SECURITY.md` named an old release | Fixed | `6746622` |
| C4 | Roadmap verified-state table stale | Fixed | `6746622` |
| C5 | API reference one release behind | Fixed | `6746622` |
| C6 | Roadmap backlog listed shipped work as open | Fixed | `6746622` - progress line is authoritative |
| C7 | Changelog attributed 2.1.0 work to 2.2.0 | Fixed | `6746622` |
| C8 | "Rejects non-local Host headers" overstated the guard | Fixed | `acea866` - host names, not IP literals |
| C9 | Plugin hooks advertised beyond what is consulted | Fixed | `1343357` - only appraisal is wired |
| C10 | `/api/research/meta` served but undocumented | Fixed | `5d489b1` - README and OpenAPI |

## Accepted risks

1. **T5, T8 (test quality):** the uncovered `discard_body` branches are one-line
   connection closes, and the weak assertions are weak rather than wrong. A stub
   handler and message-level asserts are worth adding only if that code changes.
2. **D8 (`study_area`):** it is schema documentation for the scheme extent. If the
   map or the data fetch starts using it, this becomes a bug, not an accepted field.
3. **P8 (re-render):** the map is now lazy; the remaining panels build HTML strings,
   which is cheap at the supported scale. Revisit if a panel starts doing DOM-heavy work.
4. **F8 (no behavioural JS test):** there is no DOM harness in the project. The
   escaping and queue logic are reviewed, syntax-checked and covered by design
   invariants; a headless browser would be the next step.
5. **N6 (λ/β):** only reachable by tuning `logsum_beta` away from `logit_lambda`, which
   no scenario does. The fix changes the demand API and every benchmark, so it is
   deferred until that parameter is actually used.

Re-run any row with the reproduction in its reviewer report; the fixes are each
covered by a regression test where the row names one.
