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
                     ("Price of Anarchy", "assignment.price_of_anarchy")),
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
                     ("NPV / BCR", "npv"),
                     ("Value for money", "vfm"),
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

_TOPICS_BY_ID = {topic["id"]: topic for topic in TOPICS}
_LEVELS_BY_ID = {level["id"]: level for level in LEVELS}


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
    """Topic list and the three progressive levels (JSON-safe)."""
    return {"levels": [_public_level(level) for level in LEVELS],
            "topics": [_public_topic(topic) for topic in TOPICS]}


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
        "trace": trace_meta,
        "next_topics": [ids[(position + 1) % len(ids)], ids[(position + 2) % len(ids)]],
    }
