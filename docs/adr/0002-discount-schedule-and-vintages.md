# 0002 - Discount schedule and vintages

- Status: Accepted
- Date: 2026-12-16

## Context

Appraisal results must be reproducible and comparable across releases, but the
discount rates ImperialTAG applies come from external guidance that changes.
The HM Treasury Green Book profile used before October 2026 was 3.5% for years
1-30 and 3.0% thereafter. The revised guidance effective 28 October 2026 sets
3.00% for years 1-30, 2.50% for years 31-75 and 2.25% for years 76-125.

A single hard-coded pair of rates would silently change every past result when
the guidance is updated, and scenarios written for an older release could no
longer be reproduced. The public helper `discount_factors` already exposed
`rate_1`, `rate_2` and `switch_year` arguments, so existing callers had to keep
working as well.

## Decision

1. Discount guidance is stored as a named *vintage*: an ordered sequence of
   `(until_year, rate)` segments in `DISCOUNT_VINTAGES`
   (`src/imperialtag/params.py`). Each value is a registered `Parameter` with
   source, version, effective date and a note, so every rate traces back to its
   guidance:
   - `2026`: `((30, 0.030), (75, 0.025), (125, 0.0225))`, HM Treasury,
     28 October 2026.
   - `legacy`: `((30, 0.035), (inf, 0.030))`, The Green Book (2022), kept to
     reproduce v2.0 results.
2. Default scenario assumptions use `{"vintage": "2026", "horizon_years": 60}`.
   The 60-year horizon is an ImperialTAG appraisal convention, not part of the
   discount guidance.
3. A scenario discount block resolves in this order (`discount_schedule` in
   `src/imperialtag/cba.py`):
   1. an explicit `schedule` of `[until_year, rate]` pairs;
   2. explicit legacy `rate_1` / `rate_2` / `switch_year` fields;
   3. the named `vintage`.
4. Scenario validation (`src/imperialtag/config.py`) rejects an unknown vintage,
   a non-increasing or non-finite schedule, rates at or below -100%, and a
   horizon outside 1-200 years.
5. Discounting compounds each segment; if the schedule ends before the horizon,
   the last rate continues. Reporting (`discount_segments`) truncates segments at
   the horizon and merges adjacent equal rates.

## Consequences

- Updating to new guidance means adding a vintage and its `Parameter` entry, not
  editing the model. Old scenarios keep their numbers by naming the old vintage
  or by carrying explicit rates.
- The two-rate form remains supported but is legacy: it is used only when a
  scenario supplies the old fields. New scenarios should use a vintage.
- Results depend on the vintage, so an appraisal must state which one it used;
  the report includes the discount segments and the appraisal metadata carries
  the discount block.
- A direct API call with an unknown vintage falls back to `2026`; scenario
  validation prevents that from happening through the CLI or web workspace.
- `tests/test_cba.py` covers the 2026 and legacy factor profiles, the precedence
  order and the segment truncation.
