# Exercise 1 - Reading a BCR and the Five Cases

**Example:** `teaching/examples/01_bcr_and_five_cases.py` (runs the `wlo` pack)
**Time:** 20 minutes
**Aims:** read the headline appraisal numbers, trace each Five Case to the
assessment that supplies its evidence, and explain why the central BCR and the
Monte Carlo median differ.

## Before you start

Run the example and keep the output beside you:

```bash
python teaching/examples/01_bcr_and_five_cases.py
```

The scenario is `scenarios/wlo.json` (West London Orbital). The run uses the
deterministic network (`use_osm=False`), so every number is reproducible.

## Questions

1. The example prints benefits of 28,920.8 GBP m and costs of 2,153.0 GBP m PV.
   Recompute the NPV and the BCR by hand. Why is the printed BCR rounded to
   13.43 rather than 13.4329?
2. The VfM rating is "Very High". Under the 2024 DfT bands, what range of BCR
   gives "High", and what single change would push this scheme into it?
3. List the five cases by name. For each one, name a curriculum assessment the
   example printed under it (there is at least one per case).
4. The economic case reports exact log-sum CV of 32,071.5 GBP m PV against a
   Rule of Half of 28,066.4 GBP m PV (+14.3%). Which method gives the larger
   benefit, and why does the code flag a divergence at all?
5. The central BCR is 13.43 but the FRA Monte Carlo P50 is 13.28 and the mean is
   higher still. Explain why the median of the simulated BCR distribution need
   not equal the central run's BCR.
6. Which case would you quote to a decision-maker worried about local
   opposition? Give the evidence the example printed, not just the case name.

## Solutions

1. NPV = 28,920.8 - 2,153.0 = **26,767.8 GBP m**. BCR = 28,920.8 / 2,153.0 =
   **13.4329...**, printed with `:.2f` as 13.43. The underlying value is kept at
   four decimal places in `appraisal["npv"]["bcr"]`; the display rounds once.
2. The 2024 framework rates a BCR above 2.0 up to and including 4.0 as "High".
   To move from Very High to High the BCR would have to fall to 4.0 or below -
   for example a much larger cost base or a much weaker benefit stream. No small
   edit to one input does that here, which is itself the finding: the WLO case
   is not marginal.
3. Strategic, Economic, Commercial, Financial, Management. Examples printed:
   Strategic - future mobility, stakeholder alignment; Economic - exact CV vs
   Rule of Half, FRA Monte Carlo; Commercial - delivery stakeholders;
   Financial - funding stakeholders; Management - EM-DSS MCDA, stakeholder
   mitigation.
4. The exact log-sum CV is larger (+14.3%). `appraise` computes both because
   Rule of Half is the TAG convention but is only exact for small changes with
   linear demands; the log-sum CV is exact for a logit demand system. The code
   flags the comparison (`flag`) when the divergence reaches 10% or any purpose
   diverges, so a reader sees where the convention and the welfare measure
   disagree rather than silently trusting one.
5. The Monte Carlo draws value of time, capex, demand, externalities and other
   inputs from distributions centred on the base values. The BCR is a ratio,
   and the cost draws are lognormal, so the distribution is skewed: its mean sits
   above the base-case ratio while its median (P50) sits near it. The central run
   is a single point, not a distribution.
6. Management: the stakeholder mitigation line, "Residents near works:
   construction liaison, noise mitigation and compensation". The strategic case
   also reports 5 support, 4 neutral and 1 oppose with a weighted alignment of
   +18, which is the overall position rather than the mitigation.
