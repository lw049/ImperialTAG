"""Portfolio comparison of appraisal options: dominance frontier, MCDA ranking,
staged (real-options) decisions and portfolio totals.

Options are flat records as produced by :func:`option_record`; hand-built dicts
with the same keys work too.  Missing keys, ``None``, non-finite values and
duplicate ids are tolerated: metrics default to zero and the first record for an
id wins.
"""

from __future__ import annotations

import math

from .cba import mcda, smarter_weights

DEFAULT_CRITERIA = ("bcr", "npv_m", "accessibility_change_pct", "p_bcr_gt_1",
                    "carbon_tonnes")
DEFAULT_SCENARIOS = {"pessimistic": 0.5, "central": 1.0, "optimistic": 1.8}
_LOWER_IS_BETTER = ("carbon", "cost", "capex", "opex", "risk")


def _block(value) -> dict:
    """A dict view of a possibly missing or malformed block."""
    return value if isinstance(value, dict) else {}


def _num(value, default: float = 0.0) -> float:
    """Coerce to float, mapping None, bad text and NaN to a default."""
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(out) else out


def _bounded(value: float) -> float:
    """Clamp infinities to a large finite sentinel so min-max stays finite."""
    return value if math.isfinite(value) else (1e12 if value > 0 else -1e12)


def _first(*values):
    """First value that is not None."""
    for value in values:
        if value is not None:
            return value
    return None


def _slug(text) -> str:
    """Lowercase, hyphenated id from arbitrary text."""
    out = "".join(ch.lower() if ch.isalnum() else "-" for ch in str(text))
    return "-".join(part for part in out.split("-") if part) or "option"


def _clean(options) -> list[dict]:
    """Dict options with unique ids, first occurrence kept, input order preserved."""
    seen: set[str] = set()
    out: list[dict] = []
    for index, option in enumerate(options or []):
        if not isinstance(option, dict):
            continue
        record = dict(option)
        label = str(_first(record.get("id"), record.get("name")) or f"option-{index + 1}")
        if label in seen:
            continue
        seen.add(label)
        record["id"] = label
        out.append(record)
    return out


def _lower_is_better(criterion: str) -> bool:
    """True for carbon, cost, capex, opex and risk criteria."""
    key = str(criterion).lower()
    return any(token in key for token in _LOWER_IS_BETTER)


def option_record(result: dict, name: str | None = None) -> dict:
    """One flat portfolio record from an appraisal result, tolerating missing keys."""
    result = _block(result)
    kpis = _block(result.get("kpis"))
    appraisal = _block(result.get("appraisal"))
    npv = _block(appraisal.get("npv"))
    meta = _block(result.get("meta"))
    carbon = _block(_first(appraisal.get("carbon"), result.get("carbon")))
    costs = _block(appraisal.get("costs"))
    monte_carlo = _block(_first(result.get("monte_carlo"), appraisal.get("monte_carlo")))
    accessibility = _block(_block(result.get("tables")).get("accessibility"))
    label = _first(name, meta.get("name"), result.get("name"))
    oid = _first(result.get("id"), result.get("slug"), meta.get("slug"))
    if oid is None:
        oid = _slug(label or "option")
    return {
        "id": str(oid),
        "name": str(label if label is not None else oid),
        "bcr": _num(_first(result.get("bcr"), kpis.get("bcr"), npv.get("bcr"))),
        "npv_m": _num(_first(result.get("npv_m"), kpis.get("npv_m"), npv.get("net_m"))),
        "capex_m": _num(_first(result.get("capex_m"), kpis.get("capex_m"),
                               costs.get("capex_total_m"), costs.get("capex_gross_m"))),
        "carbon_tonnes": _num(_first(result.get("carbon_tonnes"),
                                     kpis.get("carbon_tonnes"), carbon.get("net_tonnes"))),
        "accessibility_change_pct": _num(_first(
            result.get("accessibility_change_pct"), kpis.get("accessibility_change_pct"),
            accessibility.get("change_pct"))),
        "p_bcr_gt_1": _num(_first(result.get("p_bcr_gt_1"), kpis.get("p_bcr_gt_1"),
                                 kpis.get("monte_carlo_p_bcr_gt_1"),
                                 monte_carlo.get("prob_bcr_gt_1"))),
    }


def efficient_frontier(options: list[dict], cost_key: str = "capex_m",
                       benefit_key: str = "npv_m") -> list[dict]:
    """Non-dominated options (lower cost, higher benefit), sorted by cost."""
    rows = [(_num(option.get(cost_key)), _num(option.get(benefit_key)), option)
            for option in _clean(options)]
    keep: list[dict] = []
    for index, (cost, benefit, option) in enumerate(rows):
        dominated = any(
            cost2 <= cost and benefit2 >= benefit and (cost2 < cost or benefit2 > benefit)
            for other, (cost2, benefit2, _) in enumerate(rows) if other != index)
        if not dominated:
            keep.append(option)
    keep.sort(key=lambda option: (_num(option.get(cost_key)),
                                  -_num(option.get(benefit_key)), str(option.get("id"))))
    return keep


def compare_options(options: list[dict], criteria: dict | None = None,
                    weights: dict | None = None) -> dict:
    """Score and rank options across criteria, normalising each criterion's direction."""
    options = _clean(options)
    criteria = [str(c) for c in (criteria or DEFAULT_CRITERIA)]
    if not options or not criteria:
        return {"scores": {}, "weights": {}, "ranking": [], "best": None, "frontier": []}
    scores = {
        str(option["id"]): {
            c: _bounded(_num(option.get(c))) * (-1.0 if _lower_is_better(c) else 1.0)
            for c in criteria}
        for option in options
    }
    w = ({c: _num(weights.get(c)) for c in criteria} if isinstance(weights, dict)
         else smarter_weights(criteria))
    if sum(w.values()) <= 0:
        w = smarter_weights(criteria)
    ranked = mcda(criteria, scores, w)
    ranking = ranked["ranking"]
    return {"scores": ranked["scores"], "weights": ranked["weights"],
            "normalised_scores": ranked["normalised_scores"], "ranking": ranking,
            "best": ranking[0] if ranking else None,
            "frontier": efficient_frontier(options)}


def staged_decision(options: list[dict], scenarios: dict[str, float] | None = None,
                    wait_cost_pct: float = 2.0) -> dict:
    """Commit now vs pilot-and-wait, valuing the option to abandon a bad scenario."""
    options = _clean(options)
    raw = scenarios if isinstance(scenarios, dict) else DEFAULT_SCENARIOS
    scen = {str(k): _num(v, 1.0) for k, v in raw.items()} or dict(DEFAULT_SCENARIOS)
    wait_rate = _num(wait_cost_pct, 2.0) / 100.0
    rows: list[dict] = []
    for option in options:
        npv = _num(option.get("npv_m"))
        capex = _num(option.get("capex_m"))
        values = [npv * multiplier for multiplier in scen.values()]
        commit = sum(values) / len(values)
        wait_cost = wait_rate * (abs(capex) or abs(npv))
        wait = sum(max(value, 0.0) for value in values) / len(values) - wait_cost
        rows.append({"id": option["id"], "name": option.get("name") or option["id"],
                     "commit_now_m": round(commit, 4), "wait_value_m": round(wait, 4),
                     "wait_cost_m": round(wait_cost, 4),
                     "option_value_m": round(wait - commit, 4),
                     "decision": "wait" if wait > commit else "commit"})
    ranking = sorted(rows, key=lambda row: (-row["option_value_m"], row["id"]))
    return {"scenarios": scen, "wait_cost_pct": _num(wait_cost_pct, 2.0), "options": rows,
            "ranking": [row["id"] for row in ranking],
            "recommended": ranking[0]["id"] if ranking else None,
            "summary": {"wait": sum(1 for row in rows if row["decision"] == "wait"),
                        "commit": sum(1 for row in rows if row["decision"] == "commit")}}


def portfolio_summary(options: list[dict], budget_m: float | None = None) -> dict:
    """Portfolio totals, aggregate BCR, frontier count and an optional budgeted package."""
    options = _clean(options)
    capex = sum(_num(option.get("capex_m")) for option in options)
    npv = sum(_num(option.get("npv_m")) for option in options)
    carbon = sum(_num(option.get("carbon_tonnes")) for option in options)
    bcr = (npv + capex) / capex if capex > 0 else (math.inf if npv > 0 else 0.0)
    frontier = efficient_frontier(options)
    package = None
    if budget_m is not None:
        budget = max(_num(budget_m), 0.0)
        candidates = sorted((option for option in options if _num(option.get("npv_m")) > 0),
                            key=lambda option: (-(_num(option.get("npv_m"))
                                                  / max(_num(option.get("capex_m")), 1e-9)),
                                                -_num(option.get("npv_m")),
                                                str(option.get("id"))))
        picked: list[dict] = []
        spent = 0.0
        for option in candidates:
            cost = max(_num(option.get("capex_m")), 0.0)
            if spent + cost <= budget + 1e-9:
                picked.append(option)
                spent += cost
        package = {"budget_m": round(budget, 4), "capex_m": round(spent, 4),
                   "npv_m": round(sum(_num(option.get("npv_m")) for option in picked), 4),
                   "carbon_tonnes": round(sum(_num(option.get("carbon_tonnes"))
                                              for option in picked), 4),
                   "options": [option["id"] for option in picked],
                   "remaining_m": round(budget - spent, 4)}
    return {"count": len(options),
            "totals": {"capex_m": round(capex, 4), "npv_m": round(npv, 4),
                       "carbon_tonnes": round(carbon, 4)},
            "bcr": round(bcr, 4) if math.isfinite(bcr) else bcr,
            "frontier_count": len(frontier),
            "frontier": [option["id"] for option in frontier],
            "package": package}
