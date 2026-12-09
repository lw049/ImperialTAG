"""Multi-stakeholder consensus with Rank-Order Centroid (ROC/ROD) weights.

Each stakeholder ranks the appraisal criteria.  The rank-order centroid
weights for a ranking of K items are::

    w_k = (1/K) * sum_{j=k}^{K} 1/j          (k = 1 is the top-ranked item)

which sum to 1 and are strictly decreasing.  Averaging the four stakeholders'
weights gives the Group Compromise weighting, and comparing the individual
rankings exposes where the personas disagree.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

CRITERIA: tuple[str, ...] = (
    "Value for money (BCR)",
    "Distributional equity",
    "Accessibility & ridership",
    "Deliverability & cost",
    "Carbon & environment",
    "Growth & wider impacts",
)

STAKEHOLDERS: tuple[dict, ...] = (
    {"id": "treasury", "name": "Treasury Economist", "initials": "TE",
     "lens": "National public value, fiscal discipline and the Green Book case.",
     "ranking": ("Value for money (BCR)", "Growth & wider impacts", "Deliverability & cost",
                 "Carbon & environment", "Accessibility & ridership", "Distributional equity")},
    {"id": "resident", "name": "Local Equity / Resident Advocate", "initials": "RE",
     "lens": "Who benefits, who is severed, and whether vulnerable residents are protected.",
     "ranking": ("Distributional equity", "Accessibility & ridership", "Carbon & environment",
                 "Value for money (BCR)", "Deliverability & cost", "Growth & wider impacts")},
    {"id": "operator", "name": "Transit Operator", "initials": "TO",
     "lens": "Ridership, reliability, operating cost and a deliverable timetable.",
     "ranking": ("Accessibility & ridership", "Deliverability & cost", "Value for money (BCR)",
                 "Carbon & environment", "Distributional equity", "Growth & wider impacts")},
    {"id": "freight", "name": "Commercial / Freight Lobby", "initials": "CL",
     "lens": "Economic growth, access to labour and markets, and low-friction delivery.",
     "ranking": ("Growth & wider impacts", "Deliverability & cost", "Value for money (BCR)",
                 "Accessibility & ridership", "Carbon & environment", "Distributional equity")},
)


def rod_weights(ranking: Sequence[str]) -> dict[str, float]:
    """Exact rank-order centroid weights, w_k = (1/K) * sum_{j=k}^{K} 1/j."""
    items = list(ranking)
    if not items:
        return {}
    if len(set(items)) != len(items):
        raise ValueError("ranking must not contain duplicates")
    k = len(items)
    weights: dict[str, float] = {}
    for position, item in enumerate(items, start=1):
        weights[str(item)] = sum(1.0 / j for j in range(position, k + 1)) / k
    return weights


def group_weights(rankings: Mapping[str, Sequence[str]],
                  stakeholder_weights: Mapping[str, float] | None = None) -> dict[str, float]:
    """Weighted average of the stakeholders' ROD weights (equal weights by default)."""
    if not rankings:
        return {}
    sw = dict(stakeholder_weights or {})
    total = sum(float(sw.get(name, 1.0)) for name in rankings)
    out: dict[str, float] = {}
    for name, ranking in rankings.items():
        weight = float(sw.get(name, 1.0)) / total if total > 0 else 0.0
        for criterion, value in rod_weights(ranking).items():
            out[criterion] = out.get(criterion, 0.0) + weight * value
    return out


def kendall_tau(a: Sequence[str], b: Sequence[str]) -> float:
    """Kendall tau-a between two rankings of the same items."""
    items = [item for item in a if item in set(b)]
    if len(items) < 2:
        return 0.0
    rank_b = {item: i for i, item in enumerate(b)}
    concordant = discordant = 0
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            sign = (rank_b[items[i]] - rank_b[items[j]])
            concordant += sign > 0
            discordant += sign < 0
    pairs = concordant + discordant
    return (concordant - discordant) / pairs if pairs else 0.0


def analyse(rankings: Mapping[str, Sequence[str]] | None = None,
            stakeholder_weights: Mapping[str, float] | None = None) -> dict:
    """Full consensus matrix: per-stakeholder weights, compromise and divergence."""
    personas = STAKEHOLDERS
    rankings = rankings or {p["name"]: p["ranking"] for p in personas}
    criteria: list[str] = []
    for ranking in rankings.values():
        for criterion in ranking:
            if criterion not in criteria:
                criteria.append(str(criterion))

    rows = []
    for persona in personas:
        ranking = rankings.get(persona["name"])
        if ranking is None:
            continue
        weights = rod_weights(ranking)
        rows.append({**{k: persona[k] for k in ("id", "name", "initials", "lens")},
                     "ranking": list(ranking),
                     "ranks": {c: i + 1 for i, c in enumerate(ranking)},
                     "weights": {c: round(w, 6) for c, w in weights.items()}})

    group = group_weights(rankings, stakeholder_weights)
    group_total = sum(group.values()) or 1.0
    group = {c: v / group_total for c, v in group.items()}
    compromise = sorted(group, key=lambda c: group[c], reverse=True)

    divergence = []
    for criterion in criteria:
        ranks = [row["ranks"].get(criterion) for row in rows if criterion in row["ranks"]]
        if not ranks:
            continue
        weights = [row["weights"].get(criterion, 0.0) for row in rows]
        divergence.append({
            "criterion": criterion,
            "min_rank": min(ranks), "max_rank": max(ranks),
            "rank_spread": max(ranks) - min(ranks),
            "weight_min": round(min(weights), 6), "weight_max": round(max(weights), 6),
            "ranks": {row["name"]: row["ranks"].get(criterion) for row in rows
                      if criterion in row["ranks"]},
            "contested": (max(ranks) - min(ranks)) >= 3,
        })
    divergence.sort(key=lambda d: (-d["rank_spread"], d["criterion"]))

    pairwise = []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            pairwise.append({"a": rows[i]["name"], "b": rows[j]["name"],
                             "kendall_tau": round(kendall_tau(rows[i]["ranking"],
                                                             rows[j]["ranking"]), 4)})

    return {
        "method": "Rank-Order Centroid (ROC) multi-stakeholder consensus",
        "criteria": criteria,
        "stakeholders": rows,
        "group_weights": {c: round(v, 6) for c, v in group.items()},
        "compromise_ranking": compromise,
        "divergence": divergence,
        "pairwise_kendall": pairwise,
        "weights_sum": round(float(sum(group.values())), 12),
    }
