# Panel defence guide - CIVE70120 Coursework 2

**ImperialTAG** · West London Orbital (WLO) and Superloop SL11 · panel: Thursday
10 December 2026 · Imperial College London

**Refreshed 18 December 2026** against the current engine (post-`v2.6.0` tree). The
panel date is kept for provenance; every figure below is from a deterministic
`use_osm=False` run on the current code, and discounting follows HM Treasury's
28 October 2026 schedule.

One rule for every answer: **concede the simplification, quote the number, name the
stage-2 test.** Do not defend a sketch model as if it were a statutory one.

---

## 1. Numbers at a glance

| Metric | WLO | SL11 |
| :--- | ---: | ---: |
| Central BCR | 13.43 | 2.33 |
| NPV (£m PV) | 26,767.8 | 327.8 |
| PV benefits / costs (£m) | 28,920.8 / 2,153.0 | 574.6 / 246.8 |
| DfT value for money | Very High | High |
| FRA P5 / P50 / P95 BCR | 8.48 / 13.28 / 20.61 | 1.66 / 2.33 / 3.24 |
| P(BCR > 1), 1,000 draws | 100% | 100% |
| Weakest tornado arm | 10.83 (value of time) | 2.10 (demand level) |
| Largest tornado swing | 5.21 (value of time) | 0.47 (demand level) |
| Hansen accessibility change | +31.1% | +3.2% |
| Daily trips, scheme vs base | +179,334 (+9.0%) | +32,616 (+3.0%) |
| Mode-shift car-km change | -10,446/day (-0.11%) | -244/day (-0.01%) |
| Land-use induced car-km | +1,259,859/day | +115,327/day |
| Optimism bias applied | 40% (£440.0m) | 30% (£9.0m) |
| Capex incl. OB (£m) | 1,540.0 | 39.0 |
| Opex / fare revenue PV (£m) | 762.6 / 805.4 | 209.5 / 342.6 |
| Central Government net (£m) | -1,347.6 | +95.8 |

Price base 2026 · 60-year appraisal · HM Treasury 2026 discount schedule (3.00% to
year 30, 2.50% to 75) · 300 days/year · Monte Carlo seed 20261208. Figures above are
from the deterministic `use_osm=False` run; an OSM-network run can differ slightly.

---

## 2. The five defence topics

### (a) MNL IIA versus Nested Logit / Spatial GEV on overlapping bus-rail corridors

**Likely question.** "Your mode choice is multinomial logit. Doesn't IIA fail exactly
where bus and rail overlap?"

**30-second answer.**

> Yes - IIA is a known simplification, not something I claim is literally true. Plain
> MNL forces the ratio of any two mode probabilities to be independent of a third
> mode. On a shared corridor bus and rail are much closer substitutes than either is
> to car, so MNL will overstate rail-car substitution and understate bus-rail
> substitution. What protects our headline is that we use an incremental M2.1 pivot:
> the observed base shares are preserved and ASCs are calibrated per purpose to
> London mode targets. So base shares are anchored; the substitution elasticities
> are the weak part. A nested logit with a public-transport nest - or a corridor/spatial
> GEV - is the stage-2 test, and I would report the cross-elasticity matrix before
> trusting the BCR.

**Evidence to show.**
- WLO shares (aggregate): rail 25.3% -> 24.3%, bus 11.7% -> 11.0%, car 63.0% -> 64.7%;
  mode-shift car-km -10,446/day.
- SL11 runs over the same corridor as the stopping route 472 (North Greenwich -
  Woolwich - Abbey Wood) and overlaps the Elizabeth line and DLR at Woolwich and Abbey
  Wood - the textbook overlap case.
- The ASC calibration is per purpose (commute, business, leisure) against the
  scenario mode targets; it is documented in `state.json` under `demand.asc`.

**If pressed.**
- "Which nest?" Try PT (rail + bus) versus car first; then corridor-specific nests.
  The nesting parameter sigma tells you how much within-nest correlation exists. If
  sigma is close to one, MNL is fine; if it is significantly below one, benefits move.
- "Why not spatial GEV?" We have OD pairs and zone centroids, so a spatial correlation
  term is feasible, but with 16-21 zones it would be weakly identified. That is a
  data limitation, not a modelling preference.
- "Does it change the decision?" Probably not the sign: FRA P5 is 8.48 (WLO) and 1.66
  (SL11), and every tornado arm stays above one. It can change the magnitude.

---

### (b) Rule of a Half versus log-sum compensating variation under strong pricing/income effects

**Likely question.** "Why use the Rule of a Half instead of a proper log-sum CV?
Fares and incomes change."

**30-second answer.**

> The Rule of a Half is the TAG convention: half the sum of base and scheme trips
> times the change in generalised cost. It is exact for a linear demand curve and
> small changes with no income effects. We apply it to the change in the log-sum
> composite cost, so it already carries the logit structure - but it is still a
> first-order approximation. A pure log-sum CV is theoretically consistent with the
> logit model and captures option value across alternatives. Under strong fare or
> income effects neither is exact: the logsum assumes a constant marginal utility of
> income, and the Rule of a Half ignores curvature. So I treat the gap between them
> as a model-risk band, not as proof that one is right. If the panel wants a single
> decision number, I would use the logsum CV with an income adjustment and report the
> Rule of a Half alongside it.

**Evidence to show.**
- Daily consumer surplus (Rule of a Half on the composite cost): £2.95m WLO,
  £22,932 SL11.
- PV user benefits (Rule of a Half): £28,066.4m WLO, £230.8m SL11.
- Do **not** compare the daily and PV numbers directly - different objects and
  different horizons.

**If pressed.**
- "Which is bigger?" It depends on the sign of the income and fare effects; do not
  assert a direction. Say: they agree to first order, diverge as the change grows,
  and we would report both.
- "Why not use exact consumer surplus?" Because we would need income elasticities by
  group; the SDI gives direction, not elasticities. That is the honest gap.
- "What about affordability?" The SDI affordability row is neutral in both runs; the
  average fare change is -4.6% (WLO) and effectively zero (SL11).

---

### (c) Static OD versus dependent development / LUTM induced demand

**Likely question.** "Your OD matrix is static. Doesn't development around the new
stations change demand - and make your benefits bigger or smaller?"

**30-second answer.**

> Correct, and I want to be precise about what we do. O and D totals come from zone
> population and employment, solved by a doubly constrained gravity/IPF. Land-use
> growth is exogenous: +9% population and +12% employment for WLO, +3%/+3% for SL11. The
> scheme changes mode split and accessibility, not where people live or work. A LUTM
> or dependent-development model would make activity endogenous: accessibility up,
> attractiveness up, development up, demand up. We quantify the channel instead of
> pretending it is zero: the +9% trip change is exactly the population scaling, not
> an induced-demand elasticity, and induced car-km (+1.25m/day WLO) is reported
> separately from mode-shift car-km (-7,233/day). So if land use responds fully, the
> induced car-km channel can swamp the net car-km saving. That is a stage-2
> sensitivity, and it is the main reason I would not bank the absolute BCR.

**Evidence to show.**
- `demand.totals.trips_delta_daily` = 179,334 = 1,992,600 x 9% (WLO); 32,616 = 3% of base
  (SL11). Pure growth.
- `appraisal.car_vkm`: change_daily -10,446; induced_daily +1,259,859; full_scheme_daily
  10,709,588 (WLO).
- Slide 8 of the deck: future-mobility matrix with "Not modelled / Partial" labels.

**If pressed.**
- "What would make benefits bigger?" Development and agglomeration feedback around the
  new stations - the LUTM equilibrium would raise demand, and with it both benefits and
  costs.
- "What would make them smaller?" Development redirected away from the corridor, or
  capacity crowding that we do not model.
- "Why is static OD acceptable?" It isolates the transport effect for a comparative
  appraisal; it is not acceptable for a scheme business case without an LUTM test.

---

### (d) Reference Class Forecasting / optimism bias versus Monte Carlo FRA

**Likely question.** "Why do you need Reference Class Forecasting if you already have
a Monte Carlo?"

**30-second answer.**

> They answer different questions. Optimism bias is a deterministic Green Book uplift
> on capital cost - 40% here (WLO) and 30% (SL11) - which anchors the central case to a
> more realistic cost. The Monte Carlo is uncertainty propagation: 1,000 draws over
> eight parameters with stated distributions, giving P5/P50/P95 and P(BCR>1). It shows
> decision risk given the ranges, but it is not evidence that the ranges are right.
> Reference Class Forecasting would evidence the capex distribution from outturn data
> of similar projects. If the RCF p80 capex were above our assumed LogNormal(1, 0.20),
> the BCR would fall. So: OB for the central case, FRA for decision risk, RCF for the
> evidence base - in that order.

**Evidence to show.**
- FRA: P5/P50/P95 = 8.48/13.28/20.61 (WLO), 1.66/2.33/3.24 (SL11); P(BCR>1) = 100%.
- Tornado OB arm: 14.80 at 20% -> 12.30 at 60% (WLO); 2.36 -> 2.25 (SL11).
- Weakest arm across all parameters: 10.83 (WLO), 2.10 (SL11) - no switching value
  (BCR = 1) is reached inside any tested range.
- MC parameters are listed in `state.json` (`appraisal.monte_carlo.parameters`) with
  seed 20261208.

**If pressed.**
- "Are the distributions justified?" VoT and capex are LogNormal, OB is Uniform(20%,
  60%), demand/fares/opex Normal or LogNormal. These are assumptions consistent with
  TAG-style practice, not estimated from data. That is exactly what RCF would fix.
- "Why not correlated draws?" Correlation between capex overruns and demand shortfalls
  would widen the tails. Our independent draws are optimistic on tail risk - say so.
- "Does the conclusion survive?" Yes across every single-parameter arm and across all
  1,000 MC draws in these runs; the P5 is the number to quote.

---

### (e) Sketch-model governance boundaries versus full statutory WebTAG models

**Likely question.** "Would DfT accept this as a business case?"

**30-second answer.**

> No - and we do not claim it. This is a strategic sketch model for comparative option
> appraisal: it is WebTAG-shaped, not WebTAG-compliant. The claims I stand behind are
> relative ranking, direction of effects and mechanism checks - not the absolute BCR.
> A statutory model needs count validation, DfT model agreement, TAG data-book values,
> an uncertainty log, RCF, a full scheme appraisal and a local model validation report.
> Our governance controls are scenario-as-data with schema validation, a versioned
> codebase with tests, a deterministic Monte Carlo seed, documented price base and
> discounting, and a published data-cache manifest. The honest boundary is: use this
> to sift options and frame the OBC; do not use it to release funds.

**Evidence to show.**
- `README.md` "Limitations" section and `DESIGN_SPEC.md` for the presentation layer.
- Every run writes 20 artefacts to `outputs/<slug>/`; the deck reads `state.json` and
  the exported PNGs.
- Deck slide 11 (management case): "OBC and FBC gates... not the statutory business
  case."

**If pressed.**
- "What is missing?" Validation against observed counts, a proper assignment model,
  origin-destination data, capacity/crowding, an uncertainty log, and RCF.
- "Then why trust any of it?" Trust the ordering and the mechanism, not the decimal.
  The WLO and SL11 ranking is robust to every tested tornado arm; the absolute BCR is
  not bankable.
- "What would you do with two more weeks?" Estimate a nested logit / spatial GEV,
  compute log-sum CV with income effects, run LUTM and RCF sensitivities, and validate
  against counts. That is the stage-2 list on slide 12.

---

## 3. Rapid fire

| Question | One-line answer |
| :--- | :--- |
| Why is the WLO BCR 13.4? | Benefits are dominated by commuter and leisure user benefits (£28.1bn PV) against £2.15bn PV costs; the accessibility gain is large relative to capex. Treat it as strategic, not bankable. |
| Why is SL11 only "High"? | Opex (£209.5m PV) dominates capex (£37.3m PV) and the accessibility gain is small (+3.2%); BCR 2.33, P5 1.66. |
| Is P(BCR>1) = 100% credible? | It is a model output for 1,000 draws with the stated ranges. Quote P5 (8.48 / 1.66), not the probability. |
| Why does car share *rise* when you add rail? | Aggregate shares are composition-weighted and the scheme OD matrix carries land-use growth. The conditional logit shift per OD cell is a separate object; use car-km (-10,446/day) or the elasticities as the scheme effect. |
| Is the +9% trip change induced demand? | No. It is exactly the population scaling on origin totals. Induced car-km is reported separately. |
| Why is the average fare change negative? | The trip mix moves toward lower-fare services (e.g. the feeder bus); nominal fares were not cut. Revenue still rises. |
| Why no equity flags? | The severance audit finds no zone with combined high need and adverse severance, and the SDI has no adverse group scores. Magnitudes still differ by IMD band: +27.7%, +31.5%, +21.7% Hansen change for IMD 1-3, 4-6, 7-10 (WLO). |
| What is the discounting? | HM Treasury 2026 schedule: 3.00% for years 1-30, 2.50% for 31-75, 2.25% after. `discount.vintage: "legacy"` reproduces the old 3.5%/3.0% profile. |
| What is the biggest weakness? | The absolute BCR and the unvalidated substitution structure - not the direction of the result. |
| What would you do with two more weeks? | NL/spatial GEV, logsum CV with income effects, LUTM dependent development, RCF capex, count validation. |

---

## 4. QA watch-outs (do not quote these)

- **Zone-level `delta_access_pct`** is unstable where `access_base` is near zero
  (Neasden shows 1,470,352% in WLO). Quote Hansen ratios or monetised benefit instead.
- **Aggregate mode shares** are composition-affected; do not present them as the
  scheme's conditional mode shift.
- **`fare_change_pct`** is already in percent in `state.json`; do not divide by 100 again.
- **Monte Carlo ranges** are assumptions, not empirical distributions. Do not call the
  FRA "validated".
- **The BCR** is a sketch-model result. Never say "bankable" or "WebTAG-compliant".
- The equity/severance audit is a screening flag, not a full distributional appraisal
  (no income elasticities by group).

---

## 5. Closing script (30 seconds)

> West London Orbital and Superloop SL11 both pass the economic test in this sketch
> appraisal - BCR 13.43 and 2.33, P5 8.48 and 1.66 - and every tornado arm stays above
> one. The honest limits are substitution (MNL/IIA), the consumer-surplus approximation,
> static land use, assumption-driven capex distributions, and the sketch-model boundary.
> We would take both into the Outline Business Case, with the stage-2 tests named on
> the final slide.
