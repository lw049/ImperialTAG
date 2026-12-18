# Exercise 2 - Social and Distributional Impacts (TAG A4.2)

**Example:** `teaching/examples/02_sdi_distribution.py` (runs the `sl11` pack)
**Time:** 20 minutes
**Aims:** read an SDI matrix on the DfT seven-point scale, explain a zero
adverse flag, and reconstruct scores from base impact, group sensitivity and
evidence likelihood.

## Before you start

```bash
python teaching/examples/02_sdi_distribution.py
```

The matrix has seven protected-characteristic groups (rows) and seven impact
areas (columns). Scores run from -3 (large adverse) to +3 (large beneficial).

## Questions

1. Which cell has the highest score, and which group has the lowest total
   across the row? Do this by eye from the printed matrix.
2. "Affordability" is zero for every group. Look at the SL11 appraisal: its
   fare change is 0.045%. Explain in one sentence why a near-zero fare change
   produces a zero affordability score.
3. "Physical activity" is +2 for most groups but +1 for disabled people and
   older people. Using the sensitivities in `sdi.GROUP_SENSITIVITY` and the
   scoring rule `clip7(base * sensitivity * likelihood)`, show the arithmetic
   that produces the difference.
4. The distributional analysis reports no disproportionate adverse effect and
   no mitigation actions. Is that because the analysis is broken, or because of
   how "disproportionate" is defined? Quote the definition from
   `sdi.distributional_analysis`.
5. The A4.2 summary rates the scheme "beneficial" with 12 significant
   beneficial cells and 0 significant adverse cells. What makes a cell
   "significant"?
6. If the promoter raised fares by 5%, which SDI steps would change? Name the
   screening trigger and the impact area most affected.

## Solutions

1. "User benefits" is +3 for six of the seven groups (the highest cells); young
   people are +2. Summing each row, disabled people, young people and older
   people tie for the lowest total (5 each): each loses a point on one impact
   because of a below-average group sensitivity.
2. Affordability is driven by the fare change: with a 0.045% change the base
   score is effectively zero, so no sensitivity can lift it above a neutral
   score. A zero is a finding (no affordability effect), not missing data.
3. Base score for Physical activity is +2 for both cases. Disabled people have
   sensitivity 0.8: 2 x 0.8 x 0.8 (likelihood) = 1.28 -> `clip7` rounds to 1.
   Older people have 0.9: 2 x 0.9 x 0.8 = 1.44 -> 1. Most other groups have
   sensitivity >= 1.0, giving 1.6 or more -> 2.
4. It follows the definition: a group is disproportionate only when its score
   is adverse (negative) **and** at least one point worse than the cross-group
   mean for that impact. Every SL11 cell is zero or beneficial, so the
   disproportionate list is empty by construction. The assessment still reports
   beneficial cells and group profiles.
5. A cell is significant when its magnitude is at least moderate
   (|score| >= 2) and the evidence likelihood is at least 0.7 - the rule in
   `sdi.assess_impact`. Sketched impacts (severance, accidents, activity, noise)
   carry likelihood 0.8, so they can still qualify.
6. Screening: a 5% fare change crosses the full-assessment threshold
   (`FULL_ASSESSMENT_PCT = 5.0`), so the affordability trigger fires and the
   assessment stays "full". Affordability scores would rise for low-income and
   car-free groups first, and mitigation (fare concessions or caps) would be
   generated for whichever groups end up disproportionately affected.
