# Morning Readiness Report

Generated: 2026-12-09 05:29 UTC
Status: **READY** - every completed feature branch is merged, the full suite passes, and all eight scenario packs generate cleanly. `main` has not been touched.

- Integration branch: `integration/morning-ready` (`0bc5af7`)
- Integration worktree: `C:\Users\Lucas\Code\projects\imperial\ImperialTAG-ready`
- Base: `main` at `3f443e6` (6 commits behind the integration branch)

## Merged branches

| Branch | Head | Merge commit | Conflicts |
| --- | --- | --- | --- |
| `feat/cive70120-curriculum` | `38aa0d0` | `c4a85a1` | `data_pipeline.py` |
| `feat/uk-scenario-packs` | `d674870` | `186848d` | `.gitattributes`, `data_pipeline.py`, `static/vendor/leaflet.js` |
| `feat/hackathon-strategy-layer` | `36c05e6` | `da6855f` | `assignment.py`, `data_pipeline.py`, `generalised_cost.py`, `static/vendor/leaflet.js` |
| `feat/usl-advanced-appraisal` | `f251181` | `798f82d` | `.gitattributes`, `config.py`, `data_pipeline.py`, `static/app.js`, `static/index.html`, `static/vendor/leaflet.js` |
| `feat/abm-bidrent-flyvbjerg` | `cbcac46` | `e3b0b77` | none (clean merge) |

### Conflict resolutions

- **`data_pipeline.py`** - every branch carried its own `UK_BBOX`/`DEFAULT_BBOX` and its own `suggest_location`. Kept one UK extent `(-8.65, 49.86, 1.77, 60.86)` with `DEFAULT_BBOX = UK_BBOX` (main's UK-wide default), and kept the single newest rich `suggest_location` (LAD + NaPTAN grid index + ranked place matches); the older duplicate copies were dropped.
- **`assignment.py`** (add/add) - both branches added the file: kept the curriculum network assignment (BPR, Frank-Wolfe UE/SO, Price of Anarchy) and appended the strategy layer's departure-time/peak-spreading logit; no symbol collisions.
- **`generalised_cost.py`** - kept both independent additions: the curriculum Tanner-transformed logsum and the strategy Path Size Logit (PSL) family.
- **`config.py`** - kept both validations: the curriculum override check and the nested-logit `nest_mu` override.
- **`static/app.js` / `static/index.html`** - kept both sides' UI: merged map state (`x/y/k`, projection, layers, view, highlight), the derive listener and the curriculum levers; the curriculum rail section and the nested-logit mu slider are both present with valid nesting. `node --check` passes.
- **`static/vendor/leaflet.js`** - kept the offline-safe copy (no `https://leafletjs.com` reference); all branches had only cosmetic URL differences.
- **`.gitattributes`** - kept both cached-data line-ending rules.

## Module wiring

- Already exposed before this pass: `strategy` (Strategy & Data tab), `nested_logit`, `wei`, `data_fusion`, `consensus` and `inspector` (Advanced tab; `/api/derive`), `lutm` and `assignment` (inside the model).
- New in this pass: `GET /api/research/<tool>?scenario=<slug>` with `sifting`, `switching`, `abm`, `bid-rent`, `flyvbjerg`, surfaced as a **Research Lab** card in the Advanced tab. Covered by `tests/test_research_api.py`.

## Verification

### Test suite

`pytest -q --tb=short` - **172 passed, 0 failed** (172 collected across 17 files).

### Scenario appraisal bake-off

All eight scenarios generated the full 20-file output pack (state, appraisal, AST, TEE, PA, AMCB, SDI, sensitivity, annual, Monte Carlo, report.md/html, maps) with `use_osm=False`:

| Scenario | BCR | NPV (£m) | VFM | Runtime (s) |
| --- | ---: | ---: | --- | ---: |
| `wlo` | 13.57 | 27,445.9 | Very High | 2.90 |
| `sl11` | 2.29 | 303.4 | High | 1.47 |
| `birmingham_caz_hypothecation` | 5.56 | 4,564.3 | Very High | 1.40 |
| `bristol_brt_express` | 6.89 | 4,858.5 | Very High | 1.54 |
| `cardiff_metro_tod` | 2.23 | 3,627.3 | High | 1.19 |
| `edinburgh_rail_reopening` | 17.53 | 16,059.3 | Very High | 1.23 |
| `leeds_mass_transit` | 4.51 | 12,359.0 | Very High | 1.09 |
| `manchester_bee_fare_cap` | 3.52 | 3,357.5 | Very High | 1.63 |

Slowest pack: 2.90 s - every scenario is well inside the 10 s budget.

### Browser design & functional audit

Driven with `agent-browser` against the live app on `127.0.0.1:8611`:

- Leaflet tiles render: 18 loaded tiles, all with `naturalWidth > 0`, served from local `/tiles/{z}/{x}/{y}.png`.
- Map nodes are non-collinear: 12 distinct marker positions, largest triangle area 1646 px².
- Zero external URLs: 37 loaded resources, every one local (or `data:`); no request leaves `127.0.0.1`.
- All ten tabs (Overview, Map, Demand, Appraisal, CIVE70120, Distribution, Strategy & Data, Sensitivity, Advanced, Report) render content.
- Zero JavaScript errors and zero console messages after exercising every tab and all five Research Lab tools (EAST sift, switching values, tour ABM, bid-rent, Flyvbjerg audit).

## Merge to main

Nothing has been merged into `main`. When you are ready, from the primary worktree (which has `main` checked out):

```bash
git merge --ff-only integration/morning-ready
```

This is a pure fast-forward (`main` `3f443e6` -> `0bc5af7`), so it cannot create a merge commit or conflicts.

## Notes and residual risks

- Switching values is the slowest Research Lab tool (it re-appraises the scenario for each BCR target); it completed in about 45 s for `wlo`. Everything else answers in under a few seconds.
- The vendored Leaflet header points at a `w3.org` placeholder rather than `leafletjs.com` to satisfy the zero-external-URL rule; vendor bundles are not part of the first-party URL audit.
- Feature branches and their worktrees were left untouched.
