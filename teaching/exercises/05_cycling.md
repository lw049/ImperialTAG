# Exercise 5 - Cycling Appraisal and Latent Cycle Demand

**Example:** `teaching/examples/05_cycling.py` (runs `monument_junction_mitigated`)
**Time:** 25 minutes
**Aims:** read the A5.1 cycle block, hand-check the level-of-service and
generalised-cost formulas, and interpret the latent cycle logit.

## Before you start

```bash
python teaching/examples/05_cycling.py
```

## Questions

1. The cycle share moves from 8.0% to 8.2% while daily cycle km change by
   1,544. How can the share move so little while the kilometres move so much?
   (Hint: what is the denominator of a share?)
2. The example reports 68% of scheme cycling as segregated. Why does the
   safety benefit depend on segregation, and is its sign what you expect when
   cycle km rise?
3. Hand-check the level of service: segments of 2 km "protected" (quality 1.0)
   and 1 km "hostile" (quality 0.1). Compute `quality` and `stress_km` and
   compare with the printed 0.70 and 0.8.
4. Recompute the cycle generalised cost by hand: `c = v * (t + stress)` with
   v = 18/60 GBP per minute, t = 3 km / 15 km/h, and
   stress = (1 - quality) * 3 min/km * 3 km. You should get 4.41 GBP.
5. The latent cycle probability is 46% against a bus alternative costing
   2.40 GBP. Verify the logit by hand (`lam = 0.08`) and explain why it is below
   50% even though the trip is only 3 km.
6. Recompute the probability if the whole route were protected (quality 1.0).
   Does the ranking against the bus change? What does that say about
   infrastructure quality versus distance?

## Solutions

1. A share divides by total trips, and total demand also rises when the scheme
   improves access. Cycling km can grow strongly while the cycle share grows
   slowly if other modes' trips grow too. Always report both level and share.
2. Segregated cycling reduces the casualty rate per km (the code applies a 25%
   reduction at full segregation, scaled by the segregated share) and the
   Healthy Streets safety factor. The benefit is the avoided casualty cost
   against the extra km: positive because the scheme risk per km is lower than
   the base risk, even though exposure rises.
3. Quality = (2 x 1.0 + 1 x 0.1) / 3 = **0.70**. Stress km counts km ridden
   below 0.5 quality: for the hostile km, (0.5 - 0.1) / 0.5 = 0.8 -> **0.8 km**;
   protected km contribute zero.
4. v = 0.30 GBP/min; t = 3/15 h = 12 min; stress = 0.3 x 3 x 3 = 2.7 min.
   c = 0.30 x (12 + 2.7) = **4.41 GBP**.
5. Propensity is 1.0 at 3 km. diff = -0.08 x (4.41 - 2.40) = -0.1608;
   p = 1 / (1 + e^(0.1608)) = 1 / 2.174 = **0.46**. Below 50% because the cycle
   option is costlier than the bus: the logit only favours cycling when
   `gc_cycle < gc_alt`.
6. With quality 1.0: gc = 0.30 x 12 = **3.60 GBP**; diff = -0.08 x 1.20 =
   -0.096; p = 1 / (1 + e^(0.096)) = **52.4%**. Cycling now beats the bus, so
   yes, the ranking flips. Infrastructure quality can outweigh a short
   distance - which is exactly the policy lever a segregated route buys.
