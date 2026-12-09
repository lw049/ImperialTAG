# Audit progress — Monument Junction Options 1 and 2

**Status:** complete. All batches audited for both options; deliverables written and checked.
**Audit date:** 9 December 2026
**Originals:** committed (`HEAD`) versions of `scenarios/monument_junction.json` and `scenarios/monument_junction_mitigated.json`
**Corrected:** `scenarios/completed_data.json` and `scenarios/completed_data_mitigated.json`; the same corrections are applied in place to both working-tree scenario files
**Register:** `scenarios/data_sources.md`

## Batch status

| Batch | Scope | Fields covered | Corrections | Main flags |
|---|---|---|---|---|
| 1 — Geography | `study_area`, 5 zones, 7 stations | 51 numeric fields | none | Zone `population`/`employment` are synthetic activity totals (not Census residents/workers); IMD and car ownership are plausible but zone-level evidence is missing. |
| 2 — Services | 8 services (headway, speed, fare, capacity) | 32 numeric fields | 8 fares; all bus/rail supply (headways, speeds, capacities); Northern capacity 1000 → 670 | Option 1: every bus is 10.6 km/h and 2-min headway. Option 2: do-minimum buses stay 10.6 km/h, scheme buses retain 11.2/11.5/13.0 km/h uplifts. Circle/District 30 tph, 23.73 km/h, S7 1,200; Northern 26 tph, 33.28 km/h, 670. |
| 3 — Collisions | `context.collisions`, bus corridor, Fish Street Hill | 7 numeric fields | 4 counts + window/source; 2 corridor speeds | Original 18/12/6/7 does not match any STATS19 radius tested; replaced with 31/20/10/10 at 100 m. 2026 data unavailable. |
| 4 — Modelling | `assumptions.values`, `assumptions.discount`, `assumptions.days_per_year` | 29 numeric fields | VoT commute 7.0 → 15.51; leisure 7.0 → 7.08; mode targets 0.30/0.40/0.30 → 0.83/0.13/0.04 | `mode_targets` were an order of magnitude wrong for car; other parameters are calibration/scenario assumptions. |
| 5 — Economics | `assumptions.appraisal` | 17 numeric fields | 5 externalities (GHG, LAQ, noise, congestion, accidents) | TAG MEC values are 2023 prices against a 2026 price base; capex/opex cannot be verified; optimism bias 35% is between TAG stages. |
| 6 — Healthy Streets | 10 existing + 10 proposed indicators, 3 published totals | 23 numeric fields | none (arithmetic only) | The declared TfL PDF is absent, so raw indicator scores are unverified; the 44/66 arithmetic is reproducible. |
| **Option 1 total** | | **159 numeric leaves** | **42 numeric + 2 strings** | |

### Option 2 (mitigated) — `monument_junction_mitigated.json`

| Batch | Scope | Fields covered | Corrections | Main flags |
|---|---|---|---|---|
| 7 — Shared supply and context | 8 services, collisions, bus corridor, VoT, mode targets, externalities | 159 numeric paths shared with Option 1 | Same evidence corrections, except Option 2 scheme-bus uplifts are retained | The do-minimum base is 10.6 km/h; Option 2 retains 11.2/11.5/13.0 km/h for the scheme services and 11.2 for the King William / Gracechurch corridor. |
| **Option 2 total** | | **165 numeric leaves** | **38 numeric + 2 strings** | |

## Deliverables

1. `scenarios/completed_data.json` — Option 1 with the 42 numeric corrections and updated collision context; structure and all retained values preserved.
2. `scenarios/completed_data_mitigated.json` — Option 2 with the same 42 numeric corrections and collision context, retaining the six Option 2-only numeric fields and six Option 2-specific programme values.
3. `scenarios/data_sources.md` — field-by-field register with path, original, recommended, units/period, classification, source, table/page, evidence/calculation and limitations; full source list and reconciliation notes for both options.
4. `scenarios/progress.md` — this file.

## Verification performed

- Audit baseline is the committed (`HEAD`) version of each scenario. Both working-tree source files now carry the agreed corrections (`monument_junction.json` and `monument_junction_mitigated.json`), so they are no longer byte-identical to the audit baseline; the corrected copies are preserved as `completed_data.json` and `completed_data_mitigated.json`. (Both files already contained an uncommitted `healthy_streets` block before the audit.)
- `json.load` on both corrected files: valid.
- Recursive leaf comparison, Option 1: only the 42 numeric paths + 2 strings changed; 2 documentation keys added under `context.collisions`.
- Recursive leaf comparison, Option 2: only 38 numeric paths + 2 strings changed; 2 documentation keys added; scheme-bus uplifts 11.2/11.5/13.0 and corridor scheme 11.2 are retained.
- `imperialtag.config.load_scenario` on both corrected files: loads and validates. Slug resolution: `"monument-junction"` → `monument_junction.json`; `"monument-junction-mitigated"` → `monument_junction_mitigated.json`.
- Full model runs: Option 1 core BCR **8.02**; Option 2 core BCR **8.01** with the SCOOT/iBus and timed-loading scheme-speed uplifts retained.
- All 159 Option 1 numeric paths and all 165 Option 2 numeric paths matched to `data_sources.md` (wildcard rows expanded by the checker).
- Mode targets sum to 1.00 in both files.
- Healthy Streets: Option 1 185/420 = 44.0476% and 279/420 = 66.4286% (published 44/66; delta 22.381 pp); Option 2 existing 185/420 = 44.05% and proposed 297/420 = **70.71%** (deltas sum 18), while `published_overall` still records the base-PDF 44/66/22 and is flagged as inconsistent with the Option 2 estimate.
- Population basis documented in `data_sources.md` for both options: daytime activity vs workplace-employment definitions, the five-zone audit table (P/E 0.4–0.6, O_i = 2.0 P_i), reconciliation to City of London 614,500–678,300 daytime workers and ONS residents (8,583 in 2021; 15,631 in 2025), and the four requested caveats.
- Full test suite: **198 passed**. `tests/test_monument_scenario.py` was updated to the corrected scenario values (collisions, window, uniform bus headway, retained SCOOT/iBus scheme speed). `resolve_scenario_path` prefers the underscored filename before slug-field matching (`src/imperialtag/config.py`), so the corrected files' shared slug values cannot hijack either original.

## Open issues / residual uncertainty

- **Zone activity totals** (120,000 population; 240,000 employment) are a synthetic disaggregation for the bespoke five-zone cordon, not ONS outputs. The population justification (daytime vs residents) is now documented, but 120,000 is deliberately below the City's 678,300 daytime workforce and must be sensitivity-tested.
- **Uniform 10.6 km/h bus speed** removes the Option 1 peak bus-delay penalty that the scheme narrative still describes, so modelled bus disbenefits are understated; Fish Street Hill and Eastcheap speed gains are likewise no longer represented.
- **Collision window** ends Dec 2025 because 2026 STATS19 is not published. The 100 m radius is an audit choice; 80 m gives 29/9/20/9 and 150 m gives 41/11/28/11.
- **Price base** is mixed: 2026 fares and 2023 TAG VoT/MEC values. No 2026 GDP deflator was applied (to avoid inventing a factor).
- **Healthy Streets raw scores** cannot be verified without `Monument-Junction-Healthy-streets-check.pdf`.
- **Residual scenario assumptions:** the day/night bus frequency mix, the 27 tph off-peak sub-surface figure, capex/opex (Option 1 £28m/£1.8m; Option 2 £34m/£2.2m), optimism bias (35%/30%), the Option 2 £0.50 car surcharge and 18-month ETMO, demand growth and land-use growth. Bus speeds, rail line-average speeds and rail capacities are sourced (London TravelWatch, TfL FOI-0228-1819, 4LM, S7/1995 Stock data).
- **Bus stops/station abstraction:** Fish Street Hill and Gracechurch Street are bus/place points, not rail stations.
- **Option 2 programme values are unverified:** capex £34m, opex £2.2m/year, 30% optimism bias, the £0.50 car surcharge and the 18-month ETMO are programme assumptions, not published costs or statutory durations.
- **Option 2 supply:** the corrected do-minimum base is 10.6 km/h, while Option 2 retains the uplifted scheme speeds 11.2/11.5/13.0 km/h (corridor 11.2 km/h). The scheme-speed benefit is therefore represented.
- **Option 2 Healthy Streets:** the proposed indicators sum to 297/420 = 70.71%, but `published_overall.proposed` remains 66 because that block describes the base TfL PDF; the 22 pp change is likewise a base-PDF value, not Option 2's 26.66 pp.

## What was skipped

- No sensitivity runs on the corrected mode targets or VoT (the audit records the evidence, not a re-appraisal).
- No sensitivity run on the Option 2 capex/opex, £0.50 surcharge, ETMO length or Healthy Streets deltas.
- No reconstruction of the Healthy Streets PDF from secondary sources.
- No re-appraisal or report regeneration; the corrected BCRs (Option 1 ≈ 8.02; Option 2 ≈ 8.01) are from the existing model only.

## Risk note

The corrections that most change the appraisal are now the transport-supply inputs: uniform 2-minute bus headways and 30 tph on the sub-surface lines sharply cut wait times, while the 23.73 km/h Circle line-average speed and 26 tph Northern service raise rail generalised cost competitiveness. Option 1 rises to ≈8.02. Option 2 retains the 11.2/11.5/13.0 km/h scheme-bus uplift and rises to ≈8.01. The uniform 10.6 km/h base bus speed removes the Option 1 peak-delay penalty, but Option 2's mitigations remain represented by the scheme-speed uplift. Treat the synthetic 120,000/240,000 zone totals and the absolute demand scale as the main remaining source of uncertainty.
