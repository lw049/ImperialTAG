"""Progressive "WebTAG for Dummies" teaching layer.

A lesson is a *view* over numbers ImperialTAG already produced: the registry
below fixes the narrative and the level of detail, evidence is read from the
assembled result by dotted path, and the maths drawer reuses the O-D trace from
:mod:`imperialtag.inspector`.  No transport mathematics is re-implemented here.

The eight topics map to the eight capability gaps in the readiness audit
(G1 choice set, G2 nests, G3 demand, G4 assignment, G5 junctions, G6 safety,
G7 validation, G8 appraisal).  A topic whose engine is not part of the current
run still renders: every evidence row reports ``available: false`` instead of
inventing a number.

Learnability is a design constraint, not a feature: :func:`coverage` checks
that every top-level block of an assembled result is explained by a lesson or
declared plumbing in :data:`NON_TEACHING_KEYS`, and the test suite fails when a
new block joins :data:`KNOWN_TEACHING_GAPS`.
"""

from __future__ import annotations

LEVELS = (
    {"id": "foundation", "label": "Foundation",
     "blurb": "Plain English: what the idea is and why it matters."},
    {"id": "practitioner", "label": "Practitioner",
     "blurb": "How ImperialTAG does it, in method terms."},
    {"id": "maths", "label": "Maths",
     "blurb": "The formulas behind the numbers, with the live values."},
)

TOPICS = (
    {
        "id": "choice-set", "gap": "G1", "title": "Who is in the model?",
        "question": "Which modes can a traveller choose, and who is left out?",
        "levels": {
            "foundation": (
                "A model can only choose between the options you give it. ImperialTAG "
                "compares rail, bus, car and (when enabled) cycling for every origin-"
                "destination pair, then shifts demand when a scheme changes one mode's cost."),
            "practitioner": (
                "Each mode's door-to-door cost is fare plus time valued by purpose: "
                "in-vehicle, walking, waiting and interchanges. Cycling carries an "
                "effort/risk multiplier on in-vehicle time (WebTAG A5.1), lower on "
                "segregated lanes. Mode shares come from a logit calibrated to UK "
                "targets; the scheme case is the M2.1 incremental logit."),
            "maths": (
                "c_ijk = m_ijk + v*(ict*e*t_ivt + w_walk*t_walk + rti*w_wait*t_wait "
                "+ w_int*N_int), v = VoT/60. "
                "P_k = exp(-lambda*c_k + ASC_k + beta_PS*ln PS_k) / sum. "
                "P1_k proportional to P0_k*exp(-lambda*delta_c_k)."),
        },
        "evidence": (("Mode shares (base)", "tables.mode_share.base"),
                     ("Mode shares (scheme)", "tables.mode_share.scheme"),
                     ("Cycle share (scheme)", "kpis.cycle_share_scheme"),
                     ("Cycle km change/day", "kpis.cycle_km_change_daily"),
                     ("Methods settings", "curriculum.settings")),
        "trace_steps": ("generalised_cost", "nests"),
        "formulas": (
            "c = fare + v*(ict*effort*IVT + w_walk*walk + rti*w_wait*wait + w_int*interchanges)",
            "P_k = exp(-lambda*c_k + ASC_k + beta_PS*ln PS_k) / sum_k(...)",
            "P1_k proportional to P0_k * exp(-lambda*(c1_k - c0_k))",
        ),
    },
    {
        "id": "nests", "gap": "G2", "title": "Are the options really independent?",
        "question": "Why group modes into nests, and what does mu do?",
        "levels": {
            "foundation": (
                "A nest groups options that are more alike. Someone choosing between two "
                "bus routes treats them as closer substitutes than a car, so improving one "
                "bus route should mostly steal from the other bus, not from the car."),
            "practitioner": (
                "mu controls how correlated alternatives inside a nest are: mu = 1 is "
                "ordinary logit (IIA), lower mu means stronger within-nest substitution. "
                "ImperialTAG reports the multinomial and nested models side by side, with "
                "both compensating variations and the red-bus/blue-bus demonstration."),
            "maths": (
                "P(m|nest) = exp(V_m/mu) / sum_{m' in nest} exp(V_m'/mu); "
                "IV_nest = ln sum_{m in nest} exp(V_m/mu); "
                "P(nest) = exp(mu*IV_nest) / sum_nest' exp(mu*IV_nest'); "
                "L = (1/mu)*ln sum_nest exp(mu*IV_nest); CV = (L1 - L0)/lambda."),
        },
        "evidence": (("Dissimilarity mu", "advanced.nested_logit.mu"),
                     ("Nest tree", "advanced.nested_logit.nests"),
                     ("MNL CV (weighted)", "advanced.nested_logit.mnl.cv_gbp_weighted"),
                     ("Nested CV (weighted)", "advanced.nested_logit.nested.cv_gbp_weighted"),
                     ("CV difference", "advanced.nested_logit.cv_difference_pct")),
        "trace_steps": ("nests", "welfare"),
        "formulas": (
            "IV_nest = ln sum_{m in nest} exp(V_m / mu)",
            "P(nest) = exp(mu*IV_nest) / sum_nest' exp(mu*IV_nest')",
            "CV = (L1 - L0) / lambda,  L = (1/mu)*ln sum_nest exp(mu*IV_nest)",
        ),
    },
    {
        "id": "demand", "gap": "G3", "title": "Where do trips come from?",
        "question": "How are trip ends and an origin-destination matrix built?",
        "levels": {
            "foundation": (
                "Trips start somewhere and end somewhere. The model first predicts how many "
                "trips each zone produces and attracts, then fills a table of origin-"
                "destination flows so the rows and columns add up."),
            "practitioner": (
                "A doubly constrained gravity model balances trip ends with a deterrence "
                "function that penalises long or expensive trips. Furness (IPF) alternates "
                "row and column scaling until both marginals match. The mode split then "
                "divides each OD total between modes."),
            "maths": (
                "T_ij = A_i*O_i*B_j*D_j*f(C_ij); "
                "f = exp(-beta*C) | C^-alpha | C^gamma*exp(-beta*C). "
                "Furness repeats A_i = O_i / sum_j B_j*D_j*f_ij and "
                "B_j = D_j / sum_i A_i*O_i*f_ij. T_ijm = T_ij*p_m."),
        },
        "evidence": (("Demand totals", "tables.demand"),
                     ("Mode shares", "tables.mode_share"),
                     ("Deterrence", "curriculum.deterrence"),
                     ("Accessibility", "tables.accessibility")),
        "trace_steps": ("furness",),
        "formulas": (
            "T_ij = A_i*O_i*B_j*D_j*f(C_ij)",
            "A_i = O_i / sum_j B_j*D_j*f_ij;  B_j = D_j / sum_i A_i*O_i*f_ij",
            "T_ijm = T_ij * p_m",
        ),
    },
    {
        "id": "assignment", "gap": "G4", "title": "Who gets the road?",
        "question": "How does traffic settle on a network, and what is the cost of selfish routing?",
        "levels": {
            "foundation": (
                "Once we know how many cars travel between each pair of zones, assignment "
                "loads them onto a network. Drivers choose the quickest route, but quick "
                "routes fill up, so the outcome is a balance: nobody gains by switching."),
            "practitioner": (
                "User equilibrium solves Beckmann's programme; system optimal minimises "
                "total travel time, and the Price of Anarchy measures the cost of selfish "
                "routing. Frank-Wolfe alternates an all-or-nothing direction with a line "
                "search. Stochastic methods soften route choice: Dial loads the shortest-"
                "path DAG, probit perturbs link costs and averages all-or-nothing loads, "
                "and both use successive averages to reach equilibrium."),
            "maths": (
                "t_a(v) = t0*(1 + alpha*(v/C)^gamma). "
                "UE gap = (TSTT - SPTT)/TSTT; SO gap = (mc.v - mc.y)/(mc.v). "
                "PoA = TTT(UE)/TTT(SO). Dial: L_a = exp(-theta*(t_a - (d_j - d_i))). "
                "Probit: t_a_perceived = t_a*(1 + sigma*z_a), z ~ N(0,1)."),
        },
        "evidence": (("Assignment enabled", "assignment.enabled"),
                     ("Requested methods", "assignment.requested"),
                     ("OD source", "assignment.od_source"),
                     ("Links / paths / OD pairs", "assignment.links"),
                     ("User equilibrium", "assignment.ue"),
                     ("UE convergence", "assignment.ue.convergence"),
                     ("UE path-share summary", "assignment.ue.path_share_summary"),
                     ("System optimal", "assignment.so"),
                     ("Dial", "assignment.dial"),
                     ("Dial convergence", "assignment.dial.convergence"),
                     ("Probit SUE", "assignment.probit"),
                     ("Probit convergence", "assignment.probit.convergence"),
                     ("Logit SUE", "assignment.sue"),
                     ("Price of Anarchy", "assignment.price_of_anarchy"),
                     ("Crowding max load (scheme)", "crowding.scheme.summary.max_load_factor"),
                     ("Crowding time, base - scheme", "crowding.delta.crowding_passenger_min"),
                     ("Over-capacity services", "crowding.scheme.summary.over_capacity")),
        "trace_steps": (),
        "formulas": (
            "t_a(v) = t0*(1 + alpha*(v/C)^gamma)",
            "UE gap = (TSTT - SPTT)/TSTT;  SO gap = (mc.v - mc.y)/(mc.v)",
            "PoA = TTT(UE) / TTT(SO);  SUE path share proportional to exp(-theta*t_p)",
        ),
    },
    {
        "id": "junction", "gap": "G5", "title": "Why is the light red?",
        "question": "How do signal timing, queues, buses and crossings fit together?",
        "levels": {
            "foundation": (
                "A signal gives each movement a turn. The longer the cycle and the more "
                "traffic, the longer the queue and the delay. Buses also stop to pick up "
                "passengers, and people on foot need time to cross."),
            "practitioner": (
                "Webster's method finds a cycle from lost time and critical flow ratios, "
                "splits green in proportion to demand, then estimates uniform plus overflow "
                "delay. Queues follow Little's law; bus delay adds dwell; pedestrian wait "
                "comes from red time; conflict exposure ranks conflicting movements."),
            "maths": (
                "y = q/s; Y = sum_stage max(y); C0 = (1.5L + 5)/(1 - Y). "
                "d = 0.5C(1-lambda)^2/(1-lambda*x) + 1800x^2/(q(1-x)). "
                "Queue_avg = d*q/3600. LOS bands are HCM control-delay thresholds."),
        },
        "evidence": (("Junction analysis", "junction"),
                     ("Junction variants", "junctions"),
                     ("Do-minimum vs do-something", "junction_comparison"),
                     ("Healthy Streets overall", "healthy_streets.overall"),
                     ("Red-flag status", "healthy_streets.red_flag_status"),
                     ("Walk-weight coupling", "healthy_streets.uplift")),
        "trace_steps": (),
        "formulas": (
            "y = q/s;  Y = sum_stage max(y);  C0 = (1.5L + 5)/(1 - Y)",
            "d = 0.5C(1-lambda)^2/(1-lambda*x) + 1800x^2/(q(1-x))",
            "queue_avg = d*q/3600 (Little's law)",
        ),
    },
    {
        "id": "safety", "gap": "G6", "title": "Did the scheme make it safer?",
        "question": "How do we separate a real safety gain from regression to the mean?",
        "levels": {
            "foundation": (
                "Safety analysis asks how many collisions we would have expected without "
                "the scheme, and how many we saw. Comparing raw before/after counts can "
                "mislead because a bad year is partly luck and tends to improve anyway."),
            "practitioner": (
                "Empirical Bayes shrinks the observed before count toward a safety "
                "performance function, applies a comparison-group trend, then compares the "
                "after count with that expectation. Casualty risk can be split by user "
                "group to show who carries the KSI burden."),
            "maths": (
                "w = 1/(1 + k*SPF); m_b = w*SPF + (1-w)*n_b; m_a = m_b*(c_a/c_b); "
                "theta = (n_a/m_a)/(1 + Var(m_a)/m_a^2); reduction = (1 - theta)*100. "
                "Casualty rate_g = casualties_g / exposure_g; risk ratio = rate_g / rate_all."),
        },
        "evidence": (("Safety analysis", "safety"),
                     ("Observed STATS19", "observed_data.stats19"),
                     ("Observed casualty risk", "observed_data.casualty_risk"),
                     ("Exposure proxy", "observed_data.exposure"),
                     ("Observed summary", "observed_data.summary"),
                     ("SDI matrix", "sdi.matrix"),
                     ("Cycle safety benefit", "cycle.safety_benefit_m"),
                     ("Collision context", "cycle.collision_context"),
                     ("Casualty rate", "cycle.casualty_gbp_per_km")),
        "trace_steps": (),
        "formulas": (
            "w = 1/(1 + k*SPF);  m_b = w*SPF + (1-w)*n_b;  m_a = m_b*(c_a/c_b)",
            "theta = (n_a/m_a)/(1 + Var(m_a)/m_a^2);  reduction = (1-theta)*100",
            "KSI burden: rate_g = casualties_g/exposure_g; risk_ratio = rate_g/rate_all",
        ),
    },
    {
        "id": "validation", "gap": "G7", "title": "Does it match the real world?",
        "question": "How do we know the modelled flows and bus delays are credible?",
        "levels": {
            "foundation": (
                "A model is only useful if its numbers look like the real world. "
                "Validation compares modelled flows with counts and modelled bus delays "
                "with TfL's forecasts."),
            "practitioner": (
                "GEH is the standard DfT comparison statistic: below 5 is a good match for "
                "each link. Aggregate RMSE and %RMSE summarise the fit. Bus-delay "
                "benchmarking checks the peak point forecast and the off-peak upper bound "
                "within a tolerance."),
            "maths": (
                "GEH = sqrt(2*(m-o)^2/(m+o)), pass when GEH < 5. "
                "RMSE = sqrt(mean((m-o)^2)); %RMSE = 100*RMSE/mean(o). "
                "Peak bus delay |d - 3 min| <= 0.5; off-peak 0 <= d <= 2.5 min."),
        },
        "evidence": (("Validation report", "validation"),
                     ("Observed counts", "observed_data.traffic_counts"),
                     ("Observed count validation", "observed_data.validation.counts"),
                     ("Observed bus benchmark", "observed_data.validation.bus_delay"),
                     ("Bus delays", "observed_data.bus_delays"),
                     ("Ready for", "observed_data.ready_for"),
                     ("UE gap", "assignment.ue.gap"),
                     ("SO gap", "assignment.so.gap"),
                     ("Price of Anarchy", "assignment.price_of_anarchy")),
        "trace_steps": (),
        "formulas": (
            "GEH = sqrt(2*(m-o)^2/(m+o));  pass when GEH < 5",
            "RMSE = sqrt(mean((m-o)^2));  %RMSE = 100*RMSE/mean(o)",
            "TfL benchmark: peak |d-3| <= 0.5 min; off-peak 0 <= d <= 2.5 min",
        ),
    },
    {
        "id": "appraisal", "gap": "G8", "title": "Is it worth the money, and for whom?",
        "question": "How does a transport change become a BCR, an SDI and a Five Case story?",
        "levels": {
            "foundation": (
                "The appraisal turns transport changes into money over 60 years, then asks "
                "who gains and who loses. It reports a benefit-cost ratio, a distributional "
                "matrix and a five-case story for decision makers."),
            "practitioner": (
                "Benefits are the change in consumer surplus, discounted. Rule of a Half "
                "approximates it with a trapezoid; exact log-sum CV uses the logit model's "
                "expected maximum utility and diverges when cost changes are large or "
                "income effects matter. The SDI scores seven impact dimensions for seven "
                "groups, and the AST/Five Cases map them to DfT reporting."),
            "maths": (
                "RoH_ij = 0.5*(T0+T1)*(C0-C1). "
                "CV = (1/beta)*(ln sum exp(-lambda*c1) - ln sum exp(-lambda*c0)). "
                "PV = sum_t df_t*(1+g)^t*ramp_t; df_t = 1/((1.035)^min(t,30)*(1.03)^max(0,t-30))."),
        },
        "evidence": (("Compensating variation", "cv"),
                     ("SDI matrix", "sdi"),
                     ("NPV", "kpis.npv_m"),
                     ("BCR", "kpis.bcr"),
                     ("Value for money", "kpis.vfm_rating"),
                     ("AST rows", "ast.rows"),
                     ("Economic case BCR", "cases.economic.bcr")),
        "trace_steps": ("welfare", "discount"),
        "formulas": (
            "RoH_ij = 0.5*(T0+T1)*(C0-C1)",
            "CV = (1/beta)*(ln sum exp(-lambda*c1) - ln sum exp(-lambda*c0))",
            "PV = sum_t df_t*(1+g)^t*ramp_t;  df_t from 3.5% (0-30 yr) then 3.0%",
        ),
    },
)

# WebTAG vocabulary used across the appraisal, the Methods tab and the lessons.
GLOSSARY = (
    {"term": "Appraisal",
     "definition": "The structured assessment of a transport scheme's costs, benefits and wider impacts against a do-minimum, following the Green Book and WebTAG."},
    {"term": "AST",
     "definition": "Appraisal Summary Table: the DfT one-page summary of every impact, monetised where possible, with its direction and scale."},
    {"term": "BCR",
     "definition": "Benefit-cost ratio: present value of benefits divided by present value of costs. Above 1 means benefits exceed costs."},
    {"term": "CV",
     "definition": "Compensating variation: the money that would leave a traveller as well off after a change as before it. The log-sum form is exact for a logit model."},
    {"term": "Rule of a Half",
     "definition": "A trapezoid approximation to consumer surplus: 0.5 x (trips before + trips after) x (cost before - cost after)."},
    {"term": "TEE",
     "definition": "Transport Economic Efficiency: the transport user and provider benefits and costs in the economic case."},
    {"term": "AMCB",
     "definition": "Analysis of Monetised Costs and Benefits: the table that rolls welfare, externalities, indirect taxes and costs into the economic case."},
    {"term": "SDI",
     "definition": "Social and Distributional Impact: TAG A4.2 seven-point scores for seven impact areas across seven protected groups."},
    {"term": "VfM",
     "definition": "Value for money: the DfT rating from Poor to Very High, derived from the BCR and adjusted for risk and non-monetised impacts."},
    {"term": "PV",
     "definition": "Present value: a future stream of benefits or costs discounted back to today's price base."},
    {"term": "Discount rate",
     "definition": "The annual rate that converts future values to present value. The Green Book uses 3.5%, falling to 3.0% after 30 years."},
    {"term": "Nested logit",
     "definition": "A choice model that groups similar alternatives into nests. The dissimilarity parameter mu controls how strongly options inside a nest substitute."},
    {"term": "Inclusive value",
     "definition": "The log-sum expected utility of a nest, IV = ln(sum exp(V/mu)), which feeds the upper-level choice between nests."},
    {"term": "User equilibrium",
     "definition": "A network balance where no driver can reduce travel time by switching route: the solution of Beckmann's programme."},
    {"term": "System optimal",
     "definition": "The flow pattern that minimises total travel time when a planner coordinates routes. Its objective uses marginal cost, not average cost."},
    {"term": "Price of Anarchy",
     "definition": "Total travel time under user equilibrium divided by the system-optimal total: the efficiency lost to selfish routing."},
    {"term": "SUE",
     "definition": "Stochastic user equilibrium: route choice is probabilistic (logit, probit or Dial), so drivers do not all pick the single shortest path."},
    {"term": "BPR function",
     "definition": "The volume-delay curve t = t0 x (1 + alpha x (v/c)^gamma) that congests links as flow approaches capacity."},
    {"term": "Furness (IPF)",
     "definition": "Iterative proportional fitting: alternate row and column scaling of a seed matrix until both trip-end marginals are reproduced."},
    {"term": "GEH",
     "definition": "The DfT comparison statistic sqrt(2(m-o)^2/(m+o)) between modelled and observed counts; below 5 is a good match."},
    {"term": "Empirical Bayes",
     "definition": "A before-after safety method that shrinks the observed count toward a safety performance function, adjusts for trend, then compares with the after count."},
    {"term": "KSI",
     "definition": "Killed or seriously injured: the STATS19 severity classes that carry most of the safety burden."},
    {"term": "Webster timing",
     "definition": "A signal cycle formula C0 = (1.5L + 5)/(1 - Y) using lost time and the sum of critical flow ratios, with green split by demand."},
    {"term": "Five Case Model",
     "definition": "The DfT/Green Book business-case structure: strategic, economic, commercial, financial and management cases."},
)

# Three checkpoint questions per topic, graded in the browser.
CHECKPOINTS = {
    "choice-set": (
        {"prompt": "A traveller compares a £3 rail fare with a £2 bus fare. What else does ImperialTAG put into the comparison?",
         "options": ("Nothing - the cheapest fare always wins",
                     "Generalised cost: time valued by purpose, plus walking, waiting and interchange",
                     "Only the distance between zones"),
         "answer": 1,
         "explanation": "Fare is only one part. Generalised cost adds time valued by purpose (in-vehicle, walking, waiting and interchange), so a cheaper but slower option can lose."},
        {"prompt": "A scheme cuts rail costs on one O-D pair. How does the incremental logit use the base model?",
         "options": ("P1 is proportional to P0 times exp(-lambda times the cost change)",
                     "It throws the base shares away and starts from 50/50",
                     "It moves every traveller to rail"),
         "answer": 0,
         "explanation": "The incremental form keeps the calibrated base shares and reweights them by the cost change, so the scheme case stays anchored to the base."},
        {"prompt": "Why does cycling carry an effort/risk multiplier on in-vehicle time?",
         "options": ("To make sure nobody cycles",
                     "Because cycling has no fare",
                     "Because effort and road risk make a minute of cycling worth more than a minute on a train"),
         "answer": 2,
         "explanation": "The multiplier (WebTAG A5.1) raises the disutility of cycling time; it is lower on segregated lanes where risk is lower."},
    ),
    "nests": (
        {"prompt": "In a nested logit, what does mu below 1 mean?",
         "options": ("Options in a nest are more similar, so substitution within the nest is stronger than between nests",
                     "The model collapses to a simple average",
                     "Demand is multiplied by mu"),
         "answer": 0,
         "explanation": "mu is the dissimilarity parameter. At 1 the nests are independent (ordinary logit); below 1 a change in one bus route mostly steals from other bus routes."},
        {"prompt": "What does the red-bus/blue-bus demonstration show?",
         "options": ("That buses are always faster",
                     "That adding a near-identical bus route should mostly steal riders from the other bus, not the car",
                     "That fares should be equal"),
         "answer": 1,
         "explanation": "Under IIA a new red bus would take share proportionally from every mode, including cars, which is implausible. Nests let close substitutes compete."},
        {"prompt": "Why do the multinomial and nested CVs differ?",
         "options": ("Because one is in pounds and the other in minutes",
                     "Because nested CV allows for correlation between alternatives inside a nest, changing expected utility",
                     "Because nested CV ignores costs"),
         "answer": 1,
         "explanation": "The nested log-sum accounts for the shared unobserved part of nest members, so its expected maximum utility differs from the MNL one."},
    ),
    "demand": (
        {"prompt": "A doubly constrained gravity model balances...",
         "options": ("Only origin trip ends", "Only destination trip ends",
                     "Both origin and destination trip ends"),
         "answer": 2,
         "explanation": "Both marginals are fixed: every row sums to its origin total and every column to its destination total."},
        {"prompt": "What does Furness (IPF) repeat?",
         "options": ("Row and column scaling until both marginals match",
                     "One shortest-path search",
                     "Random draws from a normal distribution"),
         "answer": 0,
         "explanation": "Furness alternates A_i and B_j updates; the matrix converges to the one that reproduces both trip-end totals."},
        {"prompt": "What does the deterrence function penalise?",
         "options": ("Long or expensive trips", "Cheap trips", "Only walking"),
         "answer": 0,
         "explanation": "The deterrence function falls with cost, so distant or expensive pairs attract less of the demand."},
    ),
    "assignment": (
        {"prompt": "At user equilibrium...",
         "options": ("Total travel time is minimised",
                     "No driver can gain by switching route",
                     "Every link runs at free flow"),
         "answer": 1,
         "explanation": "Each driver takes the best route given everyone else's; the outcome is not the system optimum, which is why the Price of Anarchy is above 1."},
        {"prompt": "The relative user-equilibrium gap is...",
         "options": ("TTT(UE)/TTT(SO)", "(TSTT - SPTT)/TSTT", "(v/C)^2"),
         "answer": 1,
         "explanation": "TSTT is total system travel time on the current flows and SPTT the shortest-path total: the gap is the share of travel time a driver could save by re-routing."},
        {"prompt": "In Dial or logit SUE, what does theta control?",
         "options": ("How sharply route choice responds to cost: larger is closer to all-or-nothing",
                     "The number of lanes",
                     "The Price of Anarchy"),
         "answer": 0,
         "explanation": "theta is the logit scale. At zero, efficient paths share demand evenly; as it grows, nearly all demand takes the shortest path."},
    ),
    "junction": (
        {"prompt": "Webster's cycle grows when...",
         "options": ("Lost time falls", "The critical flow ratios Y rise towards 1", "There are fewer approaches"),
         "answer": 1,
         "explanation": "C0 = (1.5L + 5)/(1 - Y): as Y approaches 1 the denominator shrinks and the cycle explodes, which is why the plan is capped and flagged as oversaturated."},
        {"prompt": "What is x = flow / capacity?",
         "options": ("Degree of saturation", "Green time in seconds", "Queue length in vehicles"),
         "answer": 0,
         "explanation": "x compares demand with what the green can serve. Above 1 the approach is oversaturated and the delay formula adds a cycle of unmet demand."},
        {"prompt": "The average queue is estimated from delay by...",
         "options": ("BPR", "GEH", "Little's law: queue = delay x flow"),
         "answer": 2,
         "explanation": "Little's law relates average vehicles in the system to arrival rate and time spent, giving queue_avg = delay_s x flow_vph / 3600."},
    ),
    "safety": (
        {"prompt": "Why shrink the raw before count toward a safety performance function?",
         "options": ("Because a bad year is partly luck and tends to regress to the mean anyway",
                     "To make the scheme look better",
                     "Because counts are always wrong"),
         "answer": 0,
         "explanation": "Regression to the mean would otherwise credit the scheme with an improvement that would have happened without it."},
        {"prompt": "When is the Empirical Bayes weight high?",
         "options": ("When the observed count is very noisy",
                     "When the safety performance function is precise relative to the observed count",
                     "When the scheme is expensive"),
         "answer": 1,
         "explanation": "w = 1/(1 + k*SPF): a small SPF variance puts most weight on the predicted count, a noisy observed count gets less."},
        {"prompt": "A group risk ratio of 2 means...",
         "options": ("Its casualty rate is twice the pooled rate",
                     "It has twice as many casualties",
                     "The scheme made it twice as safe"),
         "answer": 0,
         "explanation": "The risk ratio is the group's casualty rate divided by the overall rate, so 2 is double the average risk per unit of exposure."},
    ),
    "validation": (
        {"prompt": "A GEH below 5 means...",
         "options": ("The model failed", "The link is over capacity",
                     "The modelled count is a good match to the observed count"),
         "answer": 2,
         "explanation": "GEH is scale-free and below 5 is the DfT/TAG convention for a good match on that link or screenline."},
        {"prompt": "%RMSE normalises RMSE by...",
         "options": ("The mean observed count", "The number of links", "The modelled total"),
         "answer": 0,
         "explanation": "Dividing by the mean observed count makes the error comparable across networks of different size."},
        {"prompt": "The off-peak bus-delay benchmark is...",
         "options": ("An upper bound (0 to 2.5 minutes by default), not a point target",
                     "A minimum of 2 minutes", "Exactly 2 minutes"),
         "answer": 0,
         "explanation": "TfL gives +2 minutes as an upper bound off-peak; peak is the 3-minute point forecast within the tolerance."},
    ),
    "appraisal": (
        {"prompt": "Rule of a Half approximates benefits with...",
         "options": ("A trapezoid over trips and cost: 0.5 x (T0+T1) x (C0-C1)",
                     "A 60-year discount sum", "The GEH statistic"),
         "answer": 0,
         "explanation": "It is the area of the trapezoid under a linear demand curve between the before and after costs and trips."},
        {"prompt": "The exact log-sum CV can diverge from Rule of a Half when...",
         "options": ("The horizon is short", "Cost changes are large or income effects matter", "There is no scheme"),
         "answer": 1,
         "explanation": "The trapezoid is exact only for small changes on a linear demand curve; large price changes and income effects bend it."},
        {"prompt": "Why do discount factors change after year 30?",
         "options": ("Benefits stop after 30 years", "Inflation ends",
                     "The Green Book rate falls from 3.5% to 3.0%"),
         "answer": 2,
         "explanation": "The declining long-term discount rate reflects the lower observed social discount rate for distant benefits."},
    ),
}

# Live maths rows per topic: (label, dotted result path, display format).  The
# lesson resolves each path against the assembled result; nothing is recomputed.
MATHS_BLOCKS = {
    "choice-set": (
        {"id": "shares", "title": "Mode shares and cost",
         "formula": ("c = m + v*(ict*e*t_ivt + w_walk*t_walk + rti*w_wait*t_wait + w_int*N_int); "
                     "P_k = exp(-lambda*c_k + ASC_k + beta_PS*ln PS_k) / sum"),
         "rows": (("Base mode shares", "tables.mode_share.base", "text"),
                  ("Scheme mode shares", "tables.mode_share.scheme", "text"),
                  ("Cycle share, scheme", "kpis.cycle_share_scheme", "share"),
                  ("Cycle km change per day", "kpis.cycle_km_change_daily", "num1"),
                  ("Deterrence", "curriculum.deterrence", "text"),
                  ("Accessibility method", "tables.accessibility.method", "text"))},
    ),
    "nests": (
        {"id": "nest-structure", "title": "Nests, inclusive values and CV",
         "formula": ("IV_nest = ln sum_m exp(V_m/mu); P(nest) = exp(mu*IV_nest) / sum_nest'; "
                     "L = (1/mu)*ln sum_nest exp(mu*IV_nest); CV = (L1-L0)/lambda"),
         "rows": (("Dissimilarity mu", "advanced.nested_logit.mu", "num2"),
                  ("Nest tree", "advanced.nested_logit.nests", "text"),
                  ("MNL CV (weighted, GBP/trip)", "advanced.nested_logit.mnl.cv_gbp_weighted", "gbp"),
                  ("Nested CV (weighted, GBP/trip)", "advanced.nested_logit.nested.cv_gbp_weighted", "gbp"),
                  ("CV difference", "advanced.nested_logit.cv_difference_pct", "signed_pct"),
                  ("Scheme share difference", "advanced.nested_logit.share_difference_scheme", "text"),
                  ("Red-bus/blue-bus IIA bias", "advanced.nested_logit.red_bus_blue_bus.iia_bias_pct", "signed_pct"))},
    ),
    "demand": (
        {"id": "gravity-furness", "title": "Gravity, deterrence and Furness",
         "formula": ("T_ij = A_i*O_i*B_j*D_j*f(C_ij); "
                     "A_i = O_i / sum_j B_j*D_j*f_ij;  B_j = D_j / sum_i A_i*O_i*f_ij;  T_ijm = T_ij*p_m"),
         "rows": (("Demand totals", "tables.demand", "text"),
                  ("Deterrence", "curriculum.deterrence", "text"),
                  ("Accessibility method", "tables.accessibility.method", "text"),
                  ("Accessibility change", "tables.accessibility.change_pct", "signed_pct"),
                  ("Base mode shares", "tables.mode_share.base", "text"),
                  ("Scheme mode shares", "tables.mode_share.scheme", "text"))},
    ),
    "assignment": (
        {"id": "volume-delay", "title": "Volume-delay and equilibrium gap",
         "formula": ("t_a(v) = t0*(1 + alpha*(v/C)^gamma); "
                     "UE gap = (TSTT - SPTT)/TSTT; SO gap = (mc.v - mc.y)/(mc.v)"),
         "rows": (("OD source", "assignment.od_source", "text"),
                  ("Links", "assignment.links", "num0"),
                  ("Paths", "assignment.paths", "num0"),
                  ("OD pairs", "assignment.od_pairs", "num0"),
                  ("UE total time (veh-min)", "assignment.ue.total_time", "minutes"),
                  ("UE gap", "assignment.ue.gap", "num6"),
                  ("UE iterations", "assignment.ue.iterations", "num0"),
                  ("UE converged", "assignment.ue.converged", "bool"),
                  ("SO total time (veh-min)", "assignment.so.total_time", "minutes"),
                  ("SO gap", "assignment.so.gap", "num6"),
                  ("SO iterations", "assignment.so.iterations", "num0"),
                  ("SO converged", "assignment.so.converged", "bool"))},
        {"id": "price-of-anarchy", "title": "Price of Anarchy",
         "formula": "PoA = TTT(UE)/TTT(SO); efficiency loss = (TTT(UE) - TTT(SO))/TTT(SO)",
         "rows": (("UE total time", "assignment.price_of_anarchy.ue_total_time", "minutes"),
                  ("SO total time", "assignment.price_of_anarchy.so_total_time", "minutes"),
                  ("Price of Anarchy", "assignment.price_of_anarchy.poa", "num4"),
                  ("Efficiency loss", "assignment.price_of_anarchy.efficiency_loss_pct", "pct"),
                  ("SUE vs UE total time", "assignment.sue_vs_ue_total_time_pct", "signed_pct"))},
        {"id": "stochastic-loading", "title": "Stochastic loading",
         "formula": ("Dial: L_a = exp(-theta*(t_a - (d_j - d_i))); "
                     "Probit: t_perceived = t_a*(1 + sigma*z_a), z ~ N(0,1); "
                     "SUE: P(path) proportional to exp(-theta*t_path)"),
         "rows": (("Dial theta", "assignment.dial.theta", "num2"),
                  ("Dial gap", "assignment.dial.gap", "num6"),
                  ("Dial iterations", "assignment.dial.iterations", "num0"),
                  ("Dial converged", "assignment.dial.converged", "bool"),
                  ("Probit sigma", "assignment.probit.sigma", "num2"),
                  ("Probit draws", "assignment.probit.draws", "num0"),
                  ("Probit seed", "assignment.probit.seed", "num0"),
                  ("Probit gap", "assignment.probit.gap", "num6"),
                  ("Probit iterations", "assignment.probit.iterations", "num0"),
                  ("Probit converged", "assignment.probit.converged", "bool"),
                  ("SUE theta", "assignment.sue.theta", "num2"),
                  ("SUE gap", "assignment.sue.gap", "num6"),
                  ("SUE iterations", "assignment.sue.iterations", "num0"),
                  ("SUE converged", "assignment.sue.converged", "bool"),
                  ("SUE expected min cost", "assignment.sue.expected_min_cost", "num4"))},
        {"id": "path-shares", "title": "Path shares",
         "formula": "share_p = h_p / sum_p h_p for each OD",
         "rows": (("UE top shares", "assignment.ue.path_share_summary.top", "share_list"),
                  ("Dial top shares", "assignment.dial.path_share_summary.top", "share_list"),
                  ("Probit top shares", "assignment.probit.path_share_summary.top", "share_list"),
                  ("SUE top shares", "assignment.sue.path_share_summary.top", "share_list"))},
    ),
    "junction": (
        {"id": "webster-timing", "title": "Webster timing",
         "formula": "y = q/s;  Y = sum_stage max(y);  C0 = (1.5L + 5)/(1 - Y)",
         "rows": (("Cycle (s)", "junction.timing.cycle_s", "seconds"),
                  ("Critical flow ratios", "junction.timing.critical_y", "text"),
                  ("Y total", "junction.timing.y_total", "num2"),
                  ("Lost time (s)", "junction.timing.lost_time_s", "seconds"),
                  ("Green by stage", "junction.timing.green_by_stage", "text"),
                  ("Capacity by approach", "junction.timing.capacity_vph", "text"),
                  ("Degree of saturation", "junction.timing.degree_of_saturation", "text"),
                  ("Oversaturated", "junction.timing.oversaturated", "bool"))},
        {"id": "delay-queue", "title": "Delay and queue",
         "formula": ("d = 0.5C(1-lambda)^2/(1-lambda*x) + 1800x^2/(q(1-x));  "
                     "queue_avg = d*q/3600 (Little's law)"),
         "rows": (("Total flow (veh/h)", "junction.simulation.total_flow_vph", "num0"),
                  ("Average delay (s/veh)", "junction.simulation.average_delay_s", "seconds"),
                  ("Junction LOS", "junction.simulation.junction_los", "text"),
                  ("Worst approach", "junction.simulation.worst_approach", "text"),
                  ("Max degree of saturation", "junction.simulation.max_degree_of_saturation", "num2"),
                  ("Total delay (veh-h)", "junction.simulation.total_delay_veh_h", "num1"))},
        {"id": "bus-crossing", "title": "Buses, crossings and conflicts",
         "formula": ("bus delay = queue delay + dwell; pedestrian wait from red time; "
                     "exposure = flow_a*flow_b*window"),
         "rows": (("Bus flow (veh/h)", "junction.bus.bus_flow_vph", "num1"),
                  ("Average bus delay (s)", "junction.bus.average_bus_delay_s", "seconds"),
                  ("Passenger delay (h)", "junction.bus.passenger_delay_hr", "num2"),
                  ("Dwell (s)", "junction.bus.dwell_s", "seconds"),
                  ("Max average crossing wait (s)", "junction.crossing.max_average_wait_s", "seconds"),
                  ("Max total crossing (s)", "junction.crossing.max_total_s", "seconds"),
                  ("Conflict window (h)", "junction.conflicts.window_h", "num1"))},
    ),
    "safety": (
        {"id": "empirical-bayes", "title": "Empirical Bayes before-after",
         "formula": ("w = 1/(1 + k*SPF); m_b = w*SPF + (1-w)*n_b; m_a = m_b*(c_a/c_b); "
                     "theta = (n_a/m_a)/(1 + Var(m_a)/m_a^2); reduction = (1-theta)*100"),
         "rows": (("EB weight", "safety.before_after.eb_weight", "num3"),
                  ("Expected before", "safety.before_after.expected_before", "num2"),
                  ("Expected after", "safety.before_after.expected_after", "num2"),
                  ("Comparison ratio", "safety.before_after.comparison_ratio", "num3"),
                  ("Index of effectiveness", "safety.before_after.index_of_effectiveness", "num3"),
                  ("Reduction", "safety.before_after.reduction_pct", "pct"),
                  ("95% CI low", "safety.before_after.ci95_low", "num2"),
                  ("95% CI high", "safety.before_after.ci95_high", "num2"),
                  ("p-value", "safety.before_after.p_value", "num4"))},
        {"id": "casualty-risk", "title": "Casualty risk by group",
         "formula": "rate_g = casualties_g/exposure_g; risk_ratio = rate_g/rate_all; KSI share = ksi_g/sum_g ksi_g",
         "rows": (("KSI Gini", "safety.casualty_risk.ksi_gini", "num3"),
                  ("Overall casualties", "safety.casualty_risk.overall.casualties", "num0"),
                  ("Overall KSI", "safety.casualty_risk.overall.ksi", "num0"),
                  ("Overall casualty rate", "safety.casualty_risk.overall.casualty_rate", "num4"),
                  ("Overall KSI rate", "safety.casualty_risk.overall.ksi_rate", "num4"),
                  ("Groups", "safety.casualty_risk.groups", "text"),
                  ("Near misses per collision", "safety.near_misses.near_miss_per_collision", "num2"),
                  ("Weighted severity", "safety.near_misses.weighted_severity_score", "num2"))},
    ),
    "validation": (
        {"id": "geh", "title": "GEH count comparison",
         "formula": "GEH = sqrt(2*(m-o)^2/(m+o)); pass when GEH < 5",
         "rows": (("GEH threshold", "validation.counts.geh_pass_threshold", "num1"),
                  ("Count pairs", "validation.counts.count", "num0"),
                  ("Pairs passing", "validation.counts.count_passing", "num0"),
                  ("Share passing", "validation.counts.share_passing", "share"),
                  ("RMSE", "validation.counts.rmse", "num2"),
                  ("%RMSE", "validation.counts.pct_rmse", "num1"),
                  ("Mean bias", "validation.counts.mean_bias", "num2"),
                  ("R squared", "validation.counts.r2", "num3"),
                  ("Regression slope", "validation.counts.slope", "num3"),
                  ("Overall passed", "validation.passed", "bool"))},
        {"id": "bus-benchmark", "title": "TfL bus-delay benchmark",
         "formula": "peak: |d - 3| <= tol;  off-peak: 0 <= d <= 2 + tol",
         "rows": (("Tolerance (min)", "validation.bus_delay.tolerance_min", "num2"),
                  ("Peak modelled", "validation.bus_delay.periods.peak.modelled", "num2"),
                  ("Peak forecast", "validation.bus_delay.periods.peak.forecast", "num2"),
                  ("Peak difference", "validation.bus_delay.periods.peak.difference", "num2"),
                  ("Peak passed", "validation.bus_delay.periods.peak.passed", "bool"),
                  ("Off-peak modelled", "validation.bus_delay.periods.off_peak.modelled", "num2"),
                  ("Off-peak forecast", "validation.bus_delay.periods.off_peak.forecast", "num2"),
                  ("Off-peak upper bound", "validation.bus_delay.periods.off_peak.upper", "num2"),
                  ("Off-peak passed", "validation.bus_delay.periods.off_peak.passed", "bool"))},
        {"id": "capacity", "title": "Capacity screen",
         "formula": "vc = flow/capacity; overloaded when vc > 1",
         "rows": (("Share overloaded", "validation.capacities.share_overloaded", "share"),
                  ("Overloaded links", "validation.capacities.overloaded", "text"))},
    ),
    "appraisal": (
        {"id": "welfare", "title": "Welfare: exact CV vs Rule of a Half",
         "formula": ("RoH = 0.5*(T0+T1)*(C0-C1); "
                     "CV = (1/beta)*(ln sum exp(-lambda*c1) - ln sum exp(-lambda*c0))"),
         "rows": (("Exact CV (GBP m PV)", "cv.cv_m_pv", "gbp_m"),
                  ("Rule of a Half (GBP m PV)", "cv.rule_of_half_m_pv", "gbp_m"),
                  ("Divergence", "cv.divergence_pct", "signed_pct"),
                  ("Flagged", "cv.flag", "bool"),
                  ("Exact CV (GBP/day)", "cv.cv_gbp_day", "gbp"),
                  ("Rule of a Half (GBP/day)", "cv.rule_of_half_gbp_day", "gbp"),
                  ("Commute exact CV", "cv.by_purpose.commute.cv", "gbp"),
                  ("Commute Rule of a Half", "cv.by_purpose.commute.rule_of_half", "gbp"),
                  ("Commute divergence", "cv.by_purpose.commute.divergence_pct", "signed_pct"))},
        {"id": "npv", "title": "NPV and BCR",
         "formula": "PV = sum_t df_t*(1+g)^t*ramp_t;  BCR = benefits/costs",
         "rows": (("BCR", "kpis.bcr", "num2"),
                  ("NPV (GBP m)", "kpis.npv_m", "gbp_m"),
                  ("Benefits (GBP m)", "kpis.benefits_m", "gbp_m"),
                  ("Costs (GBP m)", "kpis.costs_m", "gbp_m"),
                  ("Value for money", "kpis.vfm_rating", "text"),
                  ("Economic case BCR", "cases.economic.bcr", "num2"))},
        {"id": "sdi", "title": "Distributional matrix",
         "formula": "score = clip_7(magnitude x likelihood x group sensitivity)",
         "rows": (("Groups", "sdi.groups", "list"),
                  ("Impacts", "sdi.impacts", "list"),
                  ("Matrix", "sdi.matrix", "text"))},
    ),
}

_TOPICS_BY_ID = {topic["id"]: topic for topic in TOPICS}
_LEVELS_BY_ID = {level["id"]: level for level in LEVELS}

# Scheme archetypes: any project is a bundle of levers, and each bucket has its
# own appraisal method.  Topics name the lessons that explain a bucket and
# examples are runnable scenario slugs in this repository.
BUCKETS = (
    {
        "id": "new-link", "title": "New or expanded link",
        "question": "Does connecting two places create enough travel-time savings?",
        "levers": ("services", "stations", "zones", "capex/opex"),
        "appraisal": "CBA on travel-time savings, wider impacts and distribution",
        "trap": "Optimism bias, and double-counting wider impacts already in time savings",
        "topics": ("demand", "appraisal"),
        "examples": ("wlo", "edinburgh-rail-reopening", "southampton-port-access"),
    },
    {
        "id": "service-upgrade", "title": "Service upgrade (frequency, speed, capacity)",
        "question": "How much of the benefit is time saved versus crowding and reliability?",
        "levers": ("services: headway, speed, capacity", "reopened stations"),
        "appraisal": "CBA on user benefits, capacity and operating cost",
        "trap": "Capacity benefits vanish if crowding is never priced",
        "topics": ("assignment", "appraisal"),
        "examples": ("newcastle-metro-renewal", "glasgow-subway-upgrade",
                     "leeds-mass-transit"),
    },
    {
        "id": "street-reallocation", "title": "Street reallocation and public realm",
        "question": "Who gains the space, and what happens to displaced people and buses?",
        "levers": ("services (reroute/remove)", "junction variants",
                   "healthy_streets", "zones: car_surcharge_gbp"),
        "appraisal": "Multi-modal CBA: time, health, severance, safety, distribution",
        "trap": "Counting the walking uplift but not the displaced car and bus delay",
        "topics": ("junction", "safety", "appraisal"),
        "examples": ("monument-junction", "sl11"),
    },
    {
        "id": "junction-road-layout", "title": "Junction and road layout",
        "question": "How much delay does the new layout remove, and for whom?",
        "levers": ("junction variants (in_base/in_scheme)", "car_network penalties",
                   "zones"),
        "appraisal": "Junction delay and capacity, then CBA",
        "trap": "Average delay hides one oversaturated arm: check v/c, not just LOS",
        "topics": ("junction", "assignment"),
        "examples": ("monument-junction",),
    },
    {
        "id": "access-equity", "title": "Access and equity at stations",
        "question": "Who is excluded today, and does the scheme change that?",
        "levers": ("station_access penalties", "healthy_streets", "SDI"),
        "appraisal": "Distributional and equity appraisal; cost-effectiveness",
        "trap": "Average time savings hide the group who cannot travel at all",
        "topics": ("safety", "appraisal"),
        "examples": (),
    },
    {
        "id": "operations-renewal", "title": "Operations, renewal and non-travel works",
        "question": "Is this a transport benefit at all, or a cost-effectiveness case?",
        "levers": ("capex/opex", "assumptions"),
        "appraisal": "Cost-effectiveness, engineering options, risk",
        "trap": "Forcing asset renewal into a BCR invents benefits: use cost-effectiveness",
        "topics": ("appraisal",),
        "examples": (),
    },
    {
        "id": "pricing-demand", "title": "Pricing and demand management",
        "question": "Does the price change behaviour enough to justify the charge?",
        "levers": ("assumptions.values", "zones: car_surcharge_gbp", "service fares"),
        "appraisal": "CBA with revenue, redistribution and elasticity; double-divergence",
        "trap": "Ignoring what the revenue funds, or the regressive incidence",
        "topics": ("demand", "appraisal"),
        "examples": ("cambridge-congestion-charge", "birmingham-caz-hypothecation",
                     "nottingham-workplace-parking-levy", "manchester-bee-fare-cap"),
    },
    {
        "id": "land-use-development", "title": "Land use and development",
        "question": "How much is transport benefit, and how much is land use responding?",
        "levers": ("zones: population/employment", "land_use_growth",
                   "o_growth_pct/d_growth_pct"),
        "appraisal": "CBA plus wider economic impacts and land value capture",
        "trap": "Additionality: growth that would have happened anyway is not a benefit",
        "topics": ("demand", "appraisal"),
        "examples": ("cardiff-metro-tod",),
    },
)

# Result blocks that teach nothing on their own (rendering and run metadata).
# Every other top-level key of an assembled result must be referenced by a
# lesson before it can ship.
NON_TEACHING_KEYS = {
    "map": "rendering payload for the map view",
    "meta": "run metadata (scenario name, timestamp, version)",
    "report_markdown": "rendered report text",
    "strategy": "packaged strategy documents",
}

# Ratchet: blocks that predate the coverage contract.  This set may only
# shrink - a new result block must be taught by a topic (or declared plumbing
# in NON_TEACHING_KEYS), never appended here.
KNOWN_TEACHING_GAPS = frozenset({
    "amcb", "carbon", "cost_checks", "emdss", "evaluation", "future_mobility",
    "monte_carlo", "public_accounts", "risk_register", "stakeholders", "tee",
    "tornado", "vfm",
})


def coverage(result: dict) -> dict:
    """Which top-level result blocks a lesson explains.

    Returns ``{"covered", "exempt", "uncovered", "complete"}``; ``uncovered``
    must stay a subset of :data:`KNOWN_TEACHING_GAPS`.
    """
    covered = {path.split(".")[0] for topic in TOPICS for _, path in topic["evidence"]}
    covered |= {path.split(".")[0] for blocks in MATHS_BLOCKS.values()
                for block in blocks for _, path, _ in block["rows"]}
    keys = set(result)
    uncovered = sorted(keys - covered - set(NON_TEACHING_KEYS))
    return {"covered": sorted(keys & covered),
            "exempt": sorted(keys & set(NON_TEACHING_KEYS)),
            "uncovered": uncovered,
            "complete": not uncovered}


def _get(obj, path: str):
    """Read a dotted path from nested dicts/lists; None when absent."""
    current = obj
    for part in str(path).split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, (list, tuple)) and part.isdigit():
            index = int(part)
            current = current[index] if 0 <= index < len(current) else None
        else:
            return None
        if current is None:
            return None
    return current


def _public_topic(topic: dict) -> dict:
    return {key: topic[key] for key in ("id", "gap", "title", "question")}


def _public_level(level: dict) -> dict:
    return {key: level[key] for key in ("id", "label", "blurb")}


def catalogue() -> dict:
    """Topic list, the three progressive levels and the glossary (JSON-safe)."""
    return {"levels": [_public_level(level) for level in LEVELS],
            "topics": [_public_topic(topic) for topic in TOPICS],
            "buckets": [dict(bucket) for bucket in BUCKETS],
            "glossary": [dict(row) for row in GLOSSARY]}


def _maths_blocks(topic_id: str, result: dict | None) -> list[dict]:
    """Resolve each registered maths row from the result by dotted path."""
    blocks = []
    for block in MATHS_BLOCKS.get(topic_id, ()):
        rows = []
        for label, path, fmt in block["rows"]:
            value = _get(result or {}, path)
            rows.append({"label": label, "path": path, "format": fmt,
                         "available": value is not None, "value": value})
        blocks.append({"id": block["id"], "title": block["title"],
                       "formula": block["formula"], "rows": rows})
    return blocks


def lesson(topic_id: str, level: str = "foundation", result: dict | None = None,
           trace: dict | None = None) -> dict:
    """One lesson at one level, with evidence pulled from an assembled result.

    ``result`` is the output of :func:`imperialtag.reporting.assemble_result` and
    ``trace`` is an optional :func:`imperialtag.inspector.trace_od` payload.  The
    lesson never computes transport maths: it only selects and labels values.
    """
    topic = _TOPICS_BY_ID.get(str(topic_id))
    if topic is None:
        raise ValueError(f"unknown teaching topic {topic_id!r}; "
                         f"choose one of {sorted(_TOPICS_BY_ID)}")
    level_row = _LEVELS_BY_ID.get(str(level))
    if level_row is None:
        raise ValueError(f"unknown teaching level {level!r}; "
                         f"choose one of {sorted(_LEVELS_BY_ID)}")

    evidence = []
    for label, path in topic["evidence"]:
        value = _get(result or {}, path)
        evidence.append({"label": label, "path": path,
                         "available": value is not None, "value": value})

    wanted = set(topic.get("trace_steps") or ())
    maths = [step for step in (trace or {}).get("steps", [])
             if not wanted or step.get("id") in wanted]
    trace_meta = {"available": bool(trace),
                  "origin": (trace or {}).get("origin"),
                  "destination": (trace or {}).get("destination"),
                  "purpose": (trace or {}).get("purpose"),
                  "summary": (trace or {}).get("summary")}

    ids = [row["id"] for row in TOPICS]
    position = ids.index(topic["id"])
    return {
        "contract": {"version": 1,
                     "source": "assemble_result + inspector.trace_od",
                     "note": "Evidence is read by dotted path; formulas are labels, not recomputation."},
        "topic": _public_topic(topic),
        "level": _public_level(level_row),
        "levels": [_public_level(row) for row in LEVELS],
        "narrative": topic["levels"][level_row["id"]],
        "evidence": evidence,
        "formulas": list(topic.get("formulas") or ()),
        "maths": maths,
        "maths_blocks": _maths_blocks(topic["id"], result),
        "checkpoints": [dict(row) for row in CHECKPOINTS.get(topic["id"], ())],
        "trace": trace_meta,
        "previous_topic": ids[(position - 1) % len(ids)],
        "next_topic": ids[(position + 1) % len(ids)],
        "next_topics": [ids[(position + 1) % len(ids)], ids[(position + 2) % len(ids)]],
    }
