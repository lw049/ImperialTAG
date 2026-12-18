# ImperialTAG - 12-minute presentation script

**Deck:** ImperialTAG / CIVE70120 hackathon
**Total time:** 12:00 (720 seconds), hard stop
**Speakers:** 6 (S1-S6)
**Golden rule:** every handover is a sentence, not a pause. The next speaker starts
on their cue line while the previous slide is still fading.

## Run sheet

| Time | Duration | Speaker | Section | Slides |
| :--- | ---: | :--- | :--- | :--- |
| 0:00-2:00 | 120 s | S1 | Context and Manheim diagnosis | 1-3 |
| 2:00-4:00 | 120 s | S2 | Paradigm and data justification | 4-6 |
| 4:00-6:00 | 120 s | S3 | Demand and network modelling | 7-9 |
| 6:00-8:30 | 150 s | S4 | Economic and uncertainty case | 10-12 |
| 8:30-10:15 | 105 s | S5 | Distributional and ethical appraisal | 13-14 |
| 10:15-12:00 | 105 s | S6 | Five-case verdict and close | 15-16 |

---

## S1 - Context and Manheim diagnosis (0:00-2:00, slides 1-3)

**[0:00-0:20] Hook.**
"Greater London moves on a network that is already full at the peak. Every
decision to add a corridor is really a decision about who gets the spare
capacity, when, and at what price. ImperialTAG is our answer: a UK-wide
appraisal suite that takes a scheme from a JSON scenario to a WebTAG-style
five-case result in seconds."

**[0:20-0:50] The problem.**
"We studied the West London Orbital and the Superloop SL11. Both add
capacity. Both change the peak. And both raise the same question: is the
benefit real, or is it an artefact of a model that assumes every new route is
independent of the ones beside it?"

**[0:50-1:30] Manheim diagnosis.**
"Manheim gives us the diagnostic frame: a demand model, a supply model, and a
loading procedure that brings them together. Our diagnosis is that a classic
trip-based model passes the demand and supply tests but fails at the
interaction: overlapping corridors, chained trips and time-of-day choice are
where the answers get soft. Those three failures are exactly what this
presentation fixes."

**[1:30-2:00] Roadmap and handover.**
"We will show the diagnosis, the paradigm and data decision, the demand and
network modelling, the economic and uncertainty case, the distributional
lenses, and the five-case verdict. Over to S2 for the methodology."

---

## S2 - Paradigm and data justification (2:00-4:00, slides 4-6)

**[2:00-2:15] Handover.**
"Thank you. The first design decision is not a parameter. It is the paradigm."

**[2:15-2:55] The advisor.**
"We built a Methodology and Data Strategy Advisor. It scores the policy on
five dimensions: spatial scope, tour chaining, intra-household constraints,
time-of-day sensitivity, and price and income effects. For the West London
Orbital it returns a weighted score around 0.62, which lands on a Tour-Based
model: trips are chained, the peak matters, but we are not yet paying for a
full synthetic population. If a scenario pushes time-of-day sensitivity above
0.75, or tour chaining above 0.6 with real household constraints, the advisor
escalates to ABM. If the network is small and flat, it stays trip-based. The
recommendation always arrives with its strengths and its limitations, so the
choice is auditable."

**[2:55-3:35] The data plan.**
"The same advisor generates a TAG Unit M1.2 data collection plan: revealed
preference with a 7-day diary, stated preference for time, cost, reliability
and real-time information, mobile network data for matrix validation,
Smartcard and Oyster for transit chains, and pervasive Wi-Fi and Bluetooth
sensors for cordon flows. The sample sizes scale with the spatial detail the
model needs. Each method is labelled with the model component it feeds."

**[3:35-4:00] The ethical line and handover.**
"One thing is non-negotiable. We reject unvalidated LLM-generated synthetic
data as evidence. TAG M1.2 requires observed, documented and auditable data
with inspectable provenance and error properties. Synthetic data is allowed in
unit-test fixtures and demo screens, clearly labelled, and never in an
appraisal result. That is a statutory position, not a preference. Over to S3."

---

## S3 - Demand and network modelling (4:00-6:00, slides 7-9)

**[4:00-4:10] Handover.**
"With the paradigm settled, here is what actually runs."

**[4:10-4:50] Demand.**
"Demand is a doubly constrained gravity model in log-space: Furness IPF on the
logsum seed, so extreme costs cannot overflow. Mode choice is a three-mode
logit - rail, bus, car - calibrated to London mode targets with aggregated
shares. Scheme impacts use the WebTAG M2.1 incremental logit, so the scheme
case is anchored to the calibrated base instead of being re-estimated from
scratch. Every row still sums to one."

**[4:50-5:25] The three econometric extensions.**
"Three corrections sit on top. First, Path Size Logit: PS_k equals the sum
over links of length share divided by the number of alternatives using that
link. When a new express bus runs beside the rail corridor, its links are
shared, its Path Size falls below one, and the IIA over-prediction is removed.
Second, ICT productive travel time: Wi-Fi or USB-equipped rail and express
services get an in-vehicle-time discount, 0.85 by default, and real-time
passenger information discounts wait time and its reliability penalty.
Third, departure-time choice: a peak, shoulder and off-peak logit with early
and late schedule-delay penalties, which reports peak-spreading relief and the
elasticity of the peak share to real-time information."

**[5:25-6:00] Network.**
"Walking uses the cached OSM graph when present, otherwise a deterministic
network with a 1.3 detour factor. Routing is a multi-criteria Dijkstra that
carries in-vehicle time, wait, interchanges, boarded services and access walk
in the label, so the reported components are exactly consistent with the
optimal path. Accessibility is Hansen logsum; the severance audit flags
deprived and car-free zones that lose stop access. Over to S4 for the money."

---

## S4 - Economic and uncertainty case (6:00-8:30, slides 10-12)

**[6:00-6:10] Handover.**
"Thanks. Now the question every scheme sponsor asks: what is it worth?"

**[6:10-6:55] The appraisal.**
"We use the HM Treasury Green Book profile: 3.00 percent for years 1 to 30,
2.50 percent for years 31 to 75 and 2.25 percent after - the 28 October 2026
schedule - a 60-year horizon, and real 2026 prices. User benefits
come from the Rule of a Half on the change in generalised cost, split across
business, commute and leisure values of time - 35, 7 and 7 pounds an hour.
Externalities are valued per car vehicle-kilometre: greenhouse gases, air
quality, noise, congestion and accidents. The output is the standard family:
TEE, Public Accounts, AMCB, BCR and VfM rating. On the West London Orbital the
BCR is about 13.4 (Very High); on SL11 it is about 2.3 (High)."

**[6:55-7:35] Where the risk is.**
"A BCR is a point estimate, so we attack it. Tornado analysis ranks the
parameters by their swing; value of time and capital cost dominate. Monte
Carlo runs a thousand draws over value of time, capex, externalities, demand,
revenue, growth, optimism bias and opex, and reports P5, P50, P95 and the
probability that the BCR exceeds one. The seed is fixed, so the result is
reproducible."

**[7:35-8:10] TAG Unit M4 uncertainty log.**
"Every run auto-generates a TAG Unit M4 uncertainty log in three classes.
Model parameter error: value of time, optimism bias, externality values, the
mode-choice scale with its Path Size prior, and demand level. National demand
growth: the Common Analytical Scenarios - low, central and high - anchored to
the Monte Carlo BCR percentiles. Local dependent-development risk: the
population and employment trajectory, zone-specific origin and destination
growth, and construction cost. Each entry has an owner, a distribution, a
range and a status, so nothing is silently assumed."

**[8:10-8:30] Handover.**
"The uncertainty case is honest: the range is published, not hidden. Over to
S5 to ask who gets the benefits."

---

## S5 - Distributional and ethical appraisal (8:30-10:15, slides 13-14)

**[8:30-8:40] Handover.**
"A positive net benefit is not the same as a fair one."

**[8:40-9:20] Three lenses.**
"We report three ethical lenses side by side. Utilitarian: total zone benefit
and net surplus, plus the mean benefit per capita. Egalitarian: the Gini of
per-capita benefit across zones, and the share of benefits that reaches the
most deprived population quintile ranked by IMD - for the West London Orbital
that share is just under 20 percent against a population share of just over
22 percent, so the scheme is roughly proportional but not progressive. And
sufficientarian: the share of zones and population meeting a 15-minute access
floor, the share meeting a log-sum threshold set at half the best-served
zone, and a motility score built from access, car ownership and income."

**[9:20-9:55] Reading the numbers honestly.**
"On the current network, no West London Orbital zone clears 15 minutes to the
employment base - the median is about 23 minutes - while 95 percent clear the
log-sum floor. That is not a contradiction: the 15-minute city is a walking and
cycling standard, and the log-sum says the opportunity set is broad even when
the nearest job is far. The bottom quintile motility is lower than the average,
which is exactly the group a scheme should lift. We show both, and we do not
tune the threshold until the scheme looks good."

**[9:55-10:15] Handover.**
"Distribution is a case in its own right. But the five-case model asks for a
verdict, so over to S6."

---

## S6 - Five-case verdict and close (10:15-12:00, slides 15-16)

**[10:15-10:25] Handover.**
"Thank you. The five cases, in one breath each."

**[10:25-11:05] The cases.**
"Strategic: the problem is peak capacity and west London opportunity-area access;
the objective is to shift trips and widen access; the option is a new rail link
against a do-minimum. Economic: positive NPV, BCR above one, VfM at least High,
with a P5-P95 range that stays honest under the Monte Carlo. Commercial:
delivered by TfL as sponsor through a design-and-build contract under the GLA
programme. Financial: capex including 40 percent optimism bias, opex, and fare
revenue that offsets part of the grant; the net public funding requirement is
explicit. Management: a programme board, quarterly assurance, and the TAG M4
risks tracked with owners - cost, demand, equity and delivery."

**[11:05-11:35] The verdict.**
"Our verdict: proceed to outline business case, with three conditions. One,
estimate the mode-choice scale and Path Size coefficient on real RP/SP data.
Two, validate the synthetic-population assumptions with MND and smartcard evidence
before any ABM upgrade. Three, publish the distributional lenses beside the BCR
in every decision gate. The model is fast, the evidence is traceable, and the
uncertainty is on the table."

**[11:35-12:00] Close.**
"ImperialTAG: from a scenario file to a five-case appraisal, with the
methodology, the data plan, the ethical lenses and the uncertainty log
generated together. Thank you - we are happy to take questions."

---

## Speaker briefs

### S1 - Context and Manheim
- **Must say:** London peak capacity, WLO and SL11, Manheim demand/supply/loading.
- **Slide 1:** title and one-line product statement.
- **Slide 2:** the two schemes and their maps.
- **Slide 3:** Manheim diagram with the three failure points circled.
- **Cue to S2:** "Over to S2 for the methodology."

### S2 - Paradigm and data
- **Must say:** five dimensions, weighted score 0.62 for WLO, Tour-Based, ABM
  escalation rule, TAG M1.2 plan, rejection of unvalidated LLM synthetic data.
- **Slide 4:** the radar/bar of the five scores.
- **Slide 5:** recommendation card with pros and cons.
- **Slide 6:** data collection matrix and the synthetic-data red line.
- **Cue to S3:** "Over to S3."

### S3 - Demand and network
- **Must say:** gravity + Furness, three-mode logit, incremental M2.1, PSL
  formula, ICT discount, departure-time choice, Dijkstra labels, Hansen.
- **Slide 7:** demand pipeline diagram.
- **Slide 8:** three extension cards (PSL, ICT, time of day) with one number each.
- **Slide 9:** network and accessibility map.
- **Cue to S4:** "Over to S4 for the money."

### S4 - Economic and uncertainty
- **Must say:** Green Book discounting, Rule of a Half, VoT, externalities,
  TEE/PA/AMCB/BCR, tornado, Monte Carlo, TAG M4 three classes and CAS.
- **Slide 10:** BCR and NPV headline with the VfM chip.
- **Slide 11:** tornado and Monte Carlo histogram.
- **Slide 12:** TAG M4 log excerpt with the three categories.
- **Cue to S5:** "Over to S5 to ask who gets the benefits."

### S5 - Distributional and ethical
- **Must say:** utilitarian, egalitarian (Gini, bottom quintile IMD share),
  sufficientarian (15-minute share, log-sum threshold, motility), honest
  reading of the 15-minute result.
- **Slide 13:** three lens cards side by side.
- **Slide 14:** access map with bottom-quintile callout.
- **Cue to S6:** "Over to S6."

### S6 - Verdict
- **Must say:** five cases, verdict proceed to OBC, three conditions.
- **Slide 15:** five-case summary grid with the VfM chip.
- **Slide 16:** three conditions and the closing line.
- **No cue:** stop at 12:00 and invite questions.

## Backup lines (if a judge interrupts)

- **"Why not ABM everywhere?"** Because the advisor only escalates when the
  evidence demands it; the data burden of a synthetic population must be earned
  by tour, household and time-of-day complexity.
- **"Why is the 15-minute share zero?"** Because the standard is walking and
  cycling; the log-sum floor and motility score show the opportunity set.
  We report both rather than tune the threshold.
- **"Is the BCR credible?"** It is a strategic appraisal with a published
  Monte Carlo range and a fixed seed, not a business-case sign-off.
- **"Can an LLM replace survey data?"** No. TAG M1.2 requires observed,
  auditable evidence; unvalidated synthetic data is rejected.
