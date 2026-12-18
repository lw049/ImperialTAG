# Exercise 3 - Uncertainty: Monte Carlo, FRA and Tornado

**Example:** `teaching/examples/03_uncertainty.py` (runs the `sl11` pack)
**Time:** 20 minutes
**Aims:** interpret the BCR distribution, read a tornado table correctly, and
choose a proportionate uncertainty analysis.

## Before you start

```bash
python teaching/examples/03_uncertainty.py
```

Central BCR 2.33, 1,000 draws, seed 20261208.

## Questions

1. The example prints P5 1.66, P50 2.33 and P95 3.24. Write one sentence a
   non-technical decision-maker would understand for each.
2. P(BCR > 1) is 100% and P(BCR > 2) is 74.9%. What is the probability the
   scheme fails the BCR > 1 test, and how much should you trust a 100% figure
   from 1,000 draws?
3. In the tornado table, operating cost shows 2.54 .. 2.15 for "+/-10%". Explain
   why the first number is larger even though the range is symmetric.
4. Demand level has the widest swing (0.47). If the demand uncertainty were
   halved from +/-10% to +/-5%, estimate the new swing and justify the estimate.
5. The Monte Carlo mean BCR is 2.37 but the central run is 2.33. Is the model
   biased? Explain using the median.
6. SL11 capex including risk is 39 GBP m and strategic risk is medium. The
   proportionality tool recommends a "standard" analysis with the scenarios
   `demand_low`, `demand_high` and `cost_pessimistic`. Why not "comprehensive"?

## Solutions

1. P5: there is a 5% chance the BCR is below 1.66 (a pessimistic but plausible
   world). P50: half the simulated worlds land below 2.33 - the typical outcome.
   P95: there is a 5% chance the BCR exceeds 3.24 (an optimistic world).
2. The point estimate of the failure probability is 0% (`1 - 1.0`). With 1,000
   draws you can only resolve probabilities to about a tenth of a percent, and
   zero observed failures does not prove zero risk - it bounds it at roughly
   3/1000 under the rule of three. Report it as "< 0.3%", not "impossible".
3. The columns are ordered by the parameter value, not by the BCR: `low_bcr`
   comes from operating cost x0.9 (cheaper, so a higher BCR of 2.54) and
   `high_bcr` from x1.1 (dearer, so 2.15). Read the labels, not the column
   order.
4. Roughly 0.23 (half of 0.47): the BCR is close to linear in the demand factor
   over a +/-10% range, so halving the range halves the swing. State it as an
   estimate and re-run the tornado to confirm.
5. No bias is implied. BCR is a ratio with skewed (lognormal) cost draws, so its
   mean exceeds its median. The median, 2.33, matches the central run; the mean
   is the expected value across worlds, not the typical one.
6. Capex of 39m is a medium scheme and medium strategic risk leaves it at the
   "standard" level. "Comprehensive" (all templates) is reserved for large or
   high-risk schemes, where the extra scenarios are proportionate to the
   decision at stake. TAG M4 leaves this choice to the promoter, so document
   the judgement.
