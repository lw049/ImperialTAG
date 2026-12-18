# Exercise 4 - Discounting Vintages and Price Bases

**Example:** `teaching/examples/04_discounting_and_price_base.py`
**Time:** 20 minutes
**Aims:** compare the 2026 and legacy Green Book discount schedules, verify a
present value by hand, and convert between price bases and years.

## Before you start

```bash
python teaching/examples/04_discounting_and_price_base.py
```

## Questions

1. The example prints PV of 1m GBP a year for 60 years as 28.22m under the 2026
   schedule and 25.38m under the legacy schedule. Compute the percentage
   difference and explain its sign using the two schedules.
2. By hand, compute the annuity factor for the first 30 years at 3.0%:
   `(1 - 1.03^-30) / 0.03`. Compare with the 60-year PV of 28.22m and say what
   the extra 30 years add.
3. The 2026 schedule is 3.0% to year 30, 2.5% to year 75, 2.25% after. Which
   segment applies at year 40, and which at year 20?
4. A 100 GBP value in 2023 prices becomes 110.11 GBP in 2026 prices. What
   average annual inflation rate does that imply over the three years? Is it
   real or nominal, and what does the TAG GDP deflator measure?
5. Value of time uprating from 2026 to 2036 is x1.1605. Show that this is
   consistent with 1.5% a year in real terms, and state why the uprating is
   applied rather than the deflator for this purpose.
6. A colleague compares your 2026-vintage appraisal with a published 2019
   benchmark that used 3.5%/3.0%. What must you do to make the comparison
   fair?

## Solutions

1. (28.22 - 25.38) / 25.38 = **+11.2%**. The 2026 schedule discounts less
   heavily (3.0% instead of 3.5% early, 2.5% instead of 3.0% later), so the same
   nominal stream has a larger present value.
2. (1 - 1.03^-30) / 0.03 = (1 - 0.4120) / 0.03 = **19.60**. The full 60-year PV
   is 8.62m higher: years 31-60 are discounted at 2.5%, so they still add
   substantial value even though they are far in the future.
3. Year 40 falls in the 2.5% segment (after year 30, before 75); year 20 is in
   the 3.0% segment.
4. 110.11 / 100 = 1.1011 over three years, so 1.1011^(1/3) - 1 = **3.26% a
   year**. It is a real-terms factor: the GDP deflator strips general price
   inflation, so values are expressed in constant 2026 prices.
5. 1.015^10 = **1.1605**. The uprating grows values of time in real terms (TAG
   A1.3), reflecting expected real income growth; the deflator instead converts
   a value from one price base to another without growing it.
6. Re-run or re-discount the comparison on a common vintage - set
   `discount.vintage` to `legacy` for the benchmark comparison - and put both in
   the same price base before comparing BCRs. Mixing vintages attributes a
   discounting change to the scheme.
