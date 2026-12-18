# TAG Coverage Matrix

- **Date:** 15 December 2026
- **Version:** v2.6 (roadmap item TAG-07).
- **TAG reference:** DfT Transport Analysis Guidance index, last updated 28 May 2026
  (<https://www.gov.uk/guidance/transport-analysis-guidance-webtag>). Unit numbers and
  family names follow that index; only units with a code or test justification are listed.
- **Paths:** all module and test paths are relative to the repository root.

## Status rule

| Status | Meaning |
| :--- | :--- |
| **Implemented** | The unit's core method has a module, at least one automated test and a documented method. |
| **Partial** | Some steps are implemented, or the method is simplified. The gap is named in the notes. |
| **Out** | Not modelled, or a guidance-only unit with no code counterpart. |

Status records method presence in a strategic, zone-based appraisal tool. It is not a
DfT compliance statement: "implemented" does not mean TAG-identical, and parameter
currency is tracked separately in `ROADMAP.md`.

## Summary

| Status | Count | Units |
| :--- | ---: | :--- |
| Implemented | 2 | A1.1, M2.1 |
| Partial | 18 | A1.2, A1.3, A2.1, A3, A4.1, A4.2, A4.3, A5.1, A5.3, A5.4, M1.2, M2.2, M3.1, M3.2, M4, M5.3, M5.4, E1 |
| Out | 8 | A2.2, A2.3, A2.4, A5.2, A5.5, M1.1, M5.1, M5.2 |

## A1 - Cost-benefit analysis

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1.1 | Cost-benefit analysis | Implemented | `src/imperialtag/cba.py`, `src/imperialtag/reporting.py`, `src/imperialtag/params.py`, `src/imperialtag/vfm.py` | `tests/test_cba.py`, `tests/test_vfm.py`, `tests/test_end_to_end.py` | Green Book discounting (2026 schedule by default, `legacy` vintage selectable), Rule of a Half, TEE, Public Accounts, AMCB, VfM (2024 levels and single-BCR presentation, legacy bands selectable), Monte Carlo and Tornado; AST and Five Cases in `reporting.py`. Gaps: no residual value. |
| A1.2 | Scheme costs | Partial | `src/imperialtag/cba.py` | `tests/test_cba.py`, `tests/test_end_to_end.py` | Capital and operating cost streams, construction profile, a flat optimism-bias uplift and a quantified cost-risk register (expected value, P80/P90), plus an A1.2 cost check comparing the applied uplift with Table 7 by scheme type and stage and listing the Flyvbjerg reference-class controls. No full A1.1 cost-benefit worksheet. |
| A1.3 | User and provider impacts | Partial | `src/imperialtag/cba.py`, `src/imperialtag/generalised_cost.py` | `tests/test_cba.py`, `tests/test_generalised_cost.py` | User benefits, fare revenue and TEE by purpose. Provider impacts are limited to fare revenue and operating cost; no crowding, reliability or non-user value. |

## A2 - Economic impacts

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A2.1 | Wider economic impacts | Partial | `src/imperialtag/wei.py` | `tests/test_usl_modules.py` | Three Level-3 channels: agglomeration (effective density -> GVA), imperfect competition (10% mark-up) and labour supply (tax wedge), with core versus WEI-adjusted BCR. Elasticities are assumptions, not Data Book values; no WITA-equivalent validation. |
| A2.2 | Induced investment | Out | - | - | Not modelled. Switching values are reported under M4 (`src/imperialtag/sifting.py`). |
| A2.3 | Employment effects | Out | - | - | Not modelled. The A2.1 labour-supply channel reports a worker delta but is not an A2.3 employment-effects appraisal. |
| A2.4 | Productivity impacts | Out | - | - | Not modelled separately. Agglomeration productivity is monetised inside the A2.1 block (`wei.py`). |

## A3 - Environmental impacts

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A3 | Environmental impact appraisal | Partial | `src/imperialtag/carbon.py`, `src/imperialtag/cba.py`, `src/imperialtag/config.py`, `src/imperialtag/params.py` | `tests/test_carbon.py`, `tests/test_cba.py` | Greenhouse-gas changes from car vehicle-km are valued with the Data Book A3.4.1 carbon path (2023 prices, factor cost, car tailpipe only) and reported in a Carbon Summary Table; air quality and noise are valued from car vehicle-km; accidents are reported under A4.1. No bus/rail/capital carbon, no traded-sector split, and landscape, townscape, historic environment, biodiversity and water environment are not assessed (the AST carries a qualitative neutral row only). |

Other A3 sub-impacts - landscape, townscape, historic environment, biodiversity, water
environment - are **not assessed**. TAG currently publishes one A3 unit, so there are no
further A3 unit numbers to mark.

## A4 - Social and distributional impacts

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A4.1 | Social impact appraisal | Partial | `src/imperialtag/reporting.py`, `src/imperialtag/sdi.py`, `src/imperialtag/healthy_streets.py`, `src/imperialtag/safety.py` | `tests/test_healthy_streets.py`, `tests/test_safety.py`, `tests/test_sdi.py` | AST social rows, SDI impacts, the TfL Healthy Streets junction audit and STATS19/empirical-Bayes safety estimators, wired into the appraisal and report through a scenario `safety` block (also available through the research CLI/UI). Many social impacts are qualitative; no full A4.1 worksheet set. |
| A4.2 | Distributional impact appraisal | Partial | `src/imperialtag/sdi.py`, `src/imperialtag/spatial.py` | `tests/test_sdi.py`, `tests/test_spatial.py` | Screening, scoping, 7-point assessment, distributional analysis, mitigation and summary, plus the zone severance audit. Group sensitivities are planning assumptions and group inputs are not derived from Census/IMD (APP-03). |
| A4.3 | Place-based analysis | Partial | `src/imperialtag/place_based.py` | `tests/test_place_based.py` | Place profiles, benefit distribution with Gini, regeneration scores, AST-ready place impacts and accessibility by group, rendered in the report. No land-value capture or full A4.3 economic analysis. |

## A5 - Uni-modal appraisal

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A5.1 | Active modes | Partial | `src/imperialtag/cycling.py`, `src/imperialtag/cba.py`, `src/imperialtag/generalised_cost.py`, `src/imperialtag/healthy_streets.py` | `tests/test_cycling.py`, `tests/test_bicycle_mode.py`, `tests/test_latent_cycling.py` | Cycle level of service, cycle generalised cost, latent cycling demand, and health/casualty benefits feeding BCR, NPV, AST and SDI. With `curriculum.walking_appraisal`, walking access/egress km is appraised too (physical-activity benefit, pedestrian casualty cost, AMCB/TEE/AST rows); otherwise walking is only an access leg plus Healthy Streets scoring. |
| A5.2 | Aviation appraisal | Out | - | - | Not modelled. |
| A5.3 | Rail appraisal | Partial | `src/imperialtag/generalised_cost.py`, `src/imperialtag/distribution.py` | `tests/test_generalised_cost.py`, `tests/test_end_to_end.py` | Rail is a modelled mode (in-vehicle time, wait, walk, fares, headway, interchange). No rail-specific appraisal of crowding, reliability or rolling stock. |
| A5.4 | Marginal external costs | Partial | `src/imperialtag/cba.py`, `src/imperialtag/config.py`, `src/imperialtag/params.py` | `tests/test_cba.py` | Per-vehicle-km values for greenhouse gases, air quality, noise, congestion and accidents, valued in the AMCB. Values follow TAG Data Book A5.4.2a for cars (2023 prices uprated to 2026), with carbon from A3.4.1 (TAG-02, TAG-04). |
| A5.5 | Highway appraisal | Out | - | - | Not modelled. Car is a demand mode and BPR assignment exists under M3.1, but there is no A5.5 highway scheme appraisal. |

## M1 - Modelling principles

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| M1.1 | Principles of modelling and forecasting | Out | - | - | Guidance unit with no code counterpart; not assessed. |
| M1.2 | Data sources and surveys | Partial | `src/imperialtag/strategy.py` | `tests/test_strategy.py` | Paradigm recommendation (trip-based / tour-based / ABM) from five dimensions and a data collection plan (RP, SP, MND, smartcard, Wi-Fi) plus a synthetic-data policy. No survey design, collection or expansion factors. |

## M2 - Demand modelling

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| M2.1 | Variable demand modelling | Implemented | `src/imperialtag/distribution.py`, `src/imperialtag/generalised_cost.py`, `src/imperialtag/nested_logit.py`, `src/imperialtag/mixed_logit.py`, `src/imperialtag/assignment.py` | `tests/test_distribution.py`, `tests/test_generalised_cost.py`, `tests/test_nested_demand.py`, `tests/test_mixed_logit.py`, `tests/test_strategy.py` | Doubly constrained gravity with a composite logsum, Furness IPF, incremental-logit mode shift, ASC calibration, Path Size Logit, opt-in nested-active choice, opt-in mixed logit and departure-time choice. No frequency choice or formal fitness-for-purpose tests. |
| M2.2 | Base year matrix development | Partial | `src/imperialtag/calibration.py`, `src/imperialtag/observations.py`, `src/imperialtag/distribution.py` | `tests/test_calibration.py`, `tests/test_observations.py` | Survey record schemas (LTDS, link counts, SP, turning counts, GPS, AVL and more), count-file calibration against assigned flows with GEH/RMSE, and a GLS/IPF `estimate_od_matrix`. `estimate_od_matrix` has no direct test; a prior-matrix pivot and count-based OD estimation are wired into the calibration CLI (MDL-07). No expansion factors. |

## M3 - Assignment modelling

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| M3.1 | Highway assignment modelling | Partial | `src/imperialtag/assignment.py`, `src/imperialtag/junction.py`, `src/imperialtag/junction_sumo.py`, `src/imperialtag/junction_vissim.py`, `src/imperialtag/calibration.py`, `src/imperialtag/validation.py` | `tests/test_assignment_paths.py`, `tests/test_curriculum.py`, `tests/test_displaced_traffic.py`, `tests/test_junction.py`, `tests/test_junction_capacity.py`, `tests/test_junction_sumo.py`, `tests/test_junction_vissim.py`, `tests/test_validation.py` | BPR, Frank-Wolfe UE/SO, SUE, Price of Anarchy, displaced traffic, time-of-day choice, opt-in column generation and junction capacity restraint; Webster signals with SUMO/VISSIM interchange; give-way and roundabout entry capacity (Tanner gap acceptance, HCM delay), bus priority at unsignalised junctions (bus PCU and a bus lane/gate delay comparison); Frank-Wolfe gap history in the report; GEH validation. Multi-class loading is opt-in; no transit assignment (M3.2). |
| M3.2 | Public transport assignment modelling | Partial | `src/imperialtag/generalised_cost.py` | `tests/test_generalised_cost.py` | Transit legs are routed with service frequency, wait, walk and fares, but there is no public transport assignment (no crowding, rail capacity or boardings). |

## M4 - Forecasting and uncertainty

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| M4 | Forecasting and uncertainty | Partial | `src/imperialtag/cba.py`, `src/imperialtag/sifting.py` | `tests/test_cba.py`, `tests/test_sifting.py`, `tests/test_strategy.py` | Monte Carlo (1,000 draws), Tornado, P(BCR>1)/P(BCR>2) with a CDF, a TAG three-group uncertainty log (model parameter error, national demand growth, local dependent-development risk), CAS anchors and switching values. `uncertainty.py` adds the proportionality assessment, bespoke scenario templates and a scenario-set summary; no full Uncertainty Toolkit (TAG-05). |

## M5 - Advanced modelling

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| M5.1 | Modelling parking and park-and-ride | Out | - | - | Not modelled. |
| M5.2 | Modelling smarter choices | Out | - | - | Not modelled as a smarter-choices appraisal. `strategy.py` has ICT/RTI amenity discounts and peak-pricing helpers only. |
| M5.3 | Supplementary economic modelling | Partial | `src/imperialtag/lutm.py`, `src/imperialtag/bid_rent.py` | `tests/test_audit_fixes.py`, `tests/test_abm_bidrent.py` | Manheim LUTM loop (opt-in, with congestion feedback, residual convergence and elasticity estimation) and an endogenous bid-rent land market. LUTM runs in the appraisal's curriculum block (`tests/test_lutm_feedback.py`); bid-rent stays a research module (MDL-02). |
| M5.4 | Agent-based methods and activity-based demand modelling | Partial | `src/imperialtag/tour_abm.py` | `tests/test_abm_bidrent.py` | Six-dimension policy matrix, tour chaining with cold-start emissions, space-time prisms, agent coupling, and household synthesis (synthetic population, intra-household car allocation, tour-to-OD matrix, validation against zone controls). With `curriculum.abm_demand` the appraisal runs it and reports its agreement with the gravity demand; it still does not replace that demand path (MDL-05). |

## E1 - Evaluation

| TAG unit | Topic | Status | ImperialTAG module(s) | Test(s) | Notes / gap |
| :--- | :--- | :--- | :--- | :--- | :--- |
| E1 | Evaluation | Partial | `src/imperialtag/evaluation.py` | `tests/test_evaluation.py` | Logic model, 12 monitoring indicators derived from the appraisal, evaluation questions, a design recommendation and a five-year reporting plan, rendered into the report. No post-opening data collection yet. |

## Known gaps, prioritised

Aligned with `ROADMAP.md` workstreams. Priority codes are the roadmap's: **P0** wrong
numbers / cannot release, **P1** decision-changing or credibility, **P2** product polish,
**P3** research bet.

### P0 - v2.1 release blockers

1. **TAG-01 Discounting 2026 (A1.1)** - HMT's 28 October 2026 schedule (3.00% years 1-30,
   2.50% years 31-75, 2.25% after) behind a `discount.vintage` switch, with golden tests
   that a legacy run reproduces v2.0 BCRs.
2. **TAG-02 Data Book v2.03 as data (A1.3, A5.4, M2.1)** - done: every scenario
   default is registered in `params.py` with source, version and effective date
   (verified Data Book values where they exist, labelled assumptions elsewhere),
   `to_price_base` converts 2023 prices with the GDP deflator series, and the
   1.5%/yr real VoT uprating is available (`appraisal.vot_uprating`).
3. **TAG-03 VfM framework (A1.1)** - the 2024 Initial/Adjusted/Indicative framework and the
   December 2026 single-BCR presentation, behind a flag, keeping the legacy bands for
   coursework comparability. `src/imperialtag/vfm.py` holds the 2024 bands; the appraisal
   uses them by default and the legacy rating stays selectable.
4. **TAG-07 Coverage matrix (this document)** - keep it current each release.

### P1 - decision-changing or credibility

5. **TAG-04 Carbon valuation (A3)** - replace the flat GBP/vehicle-km greenhouse-gas figure
   with CO2e tonnes and traded/non-traded low/central/high values; add a Carbon Summary
   Table and keep air quality and noise separate.
6. **TAG-05 Uncertainty scenarios 2025/26 (M4)** - scenario-set builder, proportionality
   table and local-uncertainty guidance in the uncertainty log.
7. **TAG-06 Cost and optimism bias (A1.2)** - quantified risk register and A1.1/A1.2 cost
   checks, reusing the Flyvbjerg reference-class module.
8. **APP-03 A4.2 validation (A4.2)** - check the seven-step workflow against current TAG
   A4.2 and add group-level inputs from Census/IMD.
9. **APP-04 A4.3 place-based analysis (A4.3)** - local economy, regeneration, land value
   and distributional effects across places.
10. **APP-05 E1 monitoring and evaluation plan (E1)** - ex-ante indicators, data
    collection plan and evaluation design.
11. **MDL-01 Assignment upgrade (M3.1)** - column generation or path-set expansion,
    multi-class loading, convergence diagnostics and junction-fed capacity restraint.
12. **MDL-02 LUTM feedback (M5.3)** - feed assignment speeds and costs back into land
    use, with convergence criteria and elasticity estimation.
13. **MDL-04 Junction coupling (M3.1)** - signal optimisation, roundabout/priority types,
    bus priority and junction delay in the appraisal path.
14. **MDL-07 Calibration workflow (M2.2)** - wire `estimate_od_matrix` and GEH validation
    into the CLI, with pivot-from-observed-matrix, scale factors and a validation report.
15. **DAT-01 / DAT-02 Real datasets and provenance (cross-cutting)** - replace the
    deterministic fallbacks and record source, date, licence and attribution per dataset.

### P2/P3 - product depth and research

16. **MDL-03 Demand extensions (M2.1, A5.1)** - time-of-day/peak spreading, tour-based
    demand, mixed logit, nested-active as a documented option and walking appraisal.
17. **MDL-05 ABM integration (M5.4)** - synthetic population, tours and intra-household
    allocation as an opt-in demand engine with validation.
18. **Not planned** - M5.1 parking, M5.2 smarter choices, A5.2 aviation and A5.5 highway
    appraisal stay out unless a decision needs them. `ROADMAP.md` explicitly does not
    promise every TAG unit.

Parameter currency (TAG-01 to TAG-06) is the first theme because it moves every BCR;
new model depth comes after it. The matrix should be reviewed with each TAG release
(two to three per year) and each quarterly ImperialTAG release.
