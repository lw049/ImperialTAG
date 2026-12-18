# Marking Guidance - CIVE70120 Teaching Pack

This guide covers the five exercise sheets in `teaching/exercises/`. Each
sheet is worth 20 marks (100 in total) and is marked against the same four
criteria, with the rubric rows weighted per sheet.

## Rubric

| Criterion | What it rewards | Marks per sheet |
| :--- | :--- | :--- |
| **A. Correct numbers** | Values match a fresh run, arithmetic is shown, units (GBP m, %, years) are right. | 6 |
| **B. Interpretation** | Explains *why* the number is what it is, in TAG terms, not just what it is. | 6 |
| **C. Evidence and traceability** | Quotes the output/module (function, field) that supports each claim; distinguishes printed rounding from underlying precision. | 4 |
| **D. Sensitivity and judgement** | Handles what-if cases correctly and states limits, assumptions or what would change the answer. | 4 |

Band descriptors: 18-20 excellent (A-D all strong) - 14-17 good (one criterion
weak) - 10-13 adequate (numbers right, interpretation thin) - below 10 marks
(numbers wrong or missing working).

## Mapping to the exercises

| Sheet | Main rubric emphasis | Key questions |
| :--- | :--- | :--- |
| `01_bcr_and_five_cases.md` | A (recompute BCR/NPV), B (VfM bands, CV vs Rule of Half), C (Five Case evidence) | Q1, Q3, Q5 |
| `02_sdi_distribution.md` | A (matrix arithmetic), B (disproportionate definition), D (fare-change counterfactual) | Q3, Q4, Q6 |
| `03_uncertainty.md` | A (percentiles, swing), B (mean vs median), D (proportionality, halved swing) | Q2, Q3, Q5 |
| `04_discounting_and_price_base.md` | A (annuity factor, percentage differences), B (vintage vs price base), C (which parameter) | Q2, Q4, Q6 |
| `05_cycling.md` | A (LOS, GC, logit by hand), B (segregation and share), D (quality counterfactual) | Q3, Q4, Q6 |

## Guidance per sheet

### 01 - BCR and Five Cases
Full marks need the hand calculation (28,920.8 / 2,153.0 = 13.4329) and the
rounded display value, a correct 2024 VfM band, and at least one named
assessment per case. Accept any defensible answer to Q6 that cites the
management mitigation *and* the strategic alignment count.

### 02 - SDI
Q3 is the discriminator: require the formula `clip7(base x sensitivity x
likelihood)` with numbers, not just "sensitivity is lower". Q4 must quote the
two-part definition (adverse **and** at least one point below the mean). Award
Q1 for noticing the three-way tie at 5, or for a correct per-row sum method
even if one sum slips.

### 03 - Uncertainty
Q3 is a common error: students who read "2.54 .. 2.15" as low/high BCR lose
criterion B marks. Q4 accepts "about half, roughly 0.23" with a linearity
argument. Q2 should mention sampling resolution (zero observed failures is an
upper bound, not proof).

### 04 - Discounting and price base
Require the 19.60 annuity factor and the +11.2% difference. Q4 must say
*real* terms and identify the GDP deflator. Q6 must name a common vintage
*and* a common price base.

### 05 - Cycling
The hand checks are exact: LOS 0.70, stress 0.8 km, GC 4.41 GBP, p 46.0%,
and 52.4% when fully protected. Q1 should mention the denominator of a share.
Q6 should say the ranking flips, not merely that the probability rises.

## Common errors and partial credit

- **Mixing price bases or vintages** (sheet 4): one mark off A, and B if the
  comparison conclusion changes.
- **Reading tornado columns as BCR order** (sheet 3): half marks on Q3 if the
  explanation is otherwise right.
- **Treating "no disproportionate groups" as "no SDI"** (sheet 2): zero for
  Q4 unless the definition is quoted.
- **Copying example output without running it**: criterion C requires the
  field or function name, so a pasted transcript with no traceability earns at
  most half of A.

## Academic integrity

Students may read the example code and any TAG unit, but answers must be their
own runs and words. Suspiciously identical working, or numbers the current code
cannot produce, should be checked by re-running the example and asking the
student to explain one line of their arithmetic.
