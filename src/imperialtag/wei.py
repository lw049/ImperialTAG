"""Wider Economic Impacts following DfT TAG Unit A2.1.

Three Level-3 channels are monetised alongside the core (Level-1) appraisal:

* **Agglomeration** - effective employment density ``ED_i = sum_j E_j exp(-gamma c_ij)``
  is computed before and after the intervention.  Firms and workers become more
  productive when they can reach more workers/jobs within a given travel cost,
  so ``delta_GVA_i = epsilon_agg * clip((ED1_i - ED0_i) / ED0_i, -1, 1) * GVA_i``.
* **Imperfect competition** - a mark-up uplift equal to 10% of business user
  benefits (the TAG convention).
* **Labour supply** - the Exchequer recovers the tax wedge on the additional
  labour supply induced by the accessibility change.

The module reports the Core BCR and an Adjusted BCR that adds the present
value of the WEIs to the Level-1 benefits.
"""

from __future__ import annotations

import math

import numpy as np

DEFAULT_WEI_PARAMS: dict[str, float] = {
    "agglomeration_elasticity": 0.04,
    "density_decay_gamma": 1.0,
    "gva_per_worker_gbp": 70000.0,
    "imperfect_competition_uplift": 0.10,
    "labour_supply_elasticity": 0.10,
    "gross_wage_gbp": 40000.0,
    "tax_wedge_rate": 0.32,
}


def effective_density(employment: np.ndarray, cost: np.ndarray,
                      gamma: float = 1.0, cost_floor: float = 1e-6) -> np.ndarray:
    """ED_i = sum_j E_j * exp(-gamma * c_ij).  Infinite costs contribute nothing.

    The exponential deterrence is used because the costs fed in are composite
    log-sum costs, which are legitimately negative; a power form would need a
    floor and collapse every negative cost to the same weight.  ``cost_floor``
    is kept for signature compatibility and is no longer used.
    """
    employment = np.asarray(employment, dtype=float)
    cost = np.asarray(cost, dtype=float)
    if cost.shape != (employment.size, employment.size):
        raise ValueError("cost must be a square matrix matching employment")
    if np.any(employment < 0):
        raise ValueError("employment must be non-negative")
    if gamma <= 0:
        raise ValueError("gamma must be positive")
    finite = np.isfinite(cost)
    weights = np.zeros_like(cost)
    weights[finite] = np.exp(-gamma * cost[finite])
    return weights @ employment


def agglomeration_productivity(employment: np.ndarray, cost0: np.ndarray,
                               cost1: np.ndarray, gva_per_worker: float = 70000.0,
                               gamma: float = 1.0, elasticity: float = 0.04,
                               employment_scheme: np.ndarray | None = None) -> dict:
    """Zone-level effective density, productivity change and GVA delta.

    ``gva_per_worker`` may be a scalar or a per-zone array (e.g. sector GVA
    per worker), which is broadcast against employment.  ``employment_scheme``
    is the scheme-side employment for the density change; it defaults to the
    base vector.  The density change is clipped to +/-100% so a weakly
    connected zone cannot dominate the monetisation.
    """
    employment = np.asarray(employment, dtype=float)
    scheme_employment = (employment if employment_scheme is None
                         else np.asarray(employment_scheme, dtype=float))
    ed0 = effective_density(employment, cost0, gamma)
    ed1 = effective_density(scheme_employment, cost1, gamma)
    gva = employment * np.asarray(gva_per_worker, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = np.where(ed0 > 0, (ed1 - ed0) / ed0, 0.0)
    pct = np.clip(pct, -1.0, 1.0)
    delta_gva = float(elasticity) * pct * gva
    weights = employment / employment.sum() if employment.sum() > 0 else None
    mean_pct = float(np.average(pct, weights=weights)) if weights is not None else 0.0
    return {
        "ed_base": ed0,
        "ed_scheme": ed1,
        "ed_change_pct": pct * 100.0,
        "ed_base_mean": float(np.average(ed0, weights=weights)) if weights is not None else 0.0,
        "ed_scheme_mean": float(np.average(ed1, weights=weights)) if weights is not None else 0.0,
        "mean_change_pct": mean_pct * 100.0,
        "gva_base": gva,
        "delta_gva": delta_gva,
        "delta_gva_total": float(delta_gva.sum()),
        "elasticity": float(elasticity),
        "gamma": float(gamma),
    }


def imperfect_competition(business_benefits_m: float, uplift_rate: float = 0.10) -> float:
    """Mark-up uplift, GBP m PV: 10% of business user benefits by TAG default."""
    return float(uplift_rate) * float(business_benefits_m)


def labour_supply_tax_wedge(density_change_pct: float, total_employment: float,
                            gross_wage: float = 40000.0, tax_wedge_rate: float = 0.32,
                            elasticity: float = 0.10) -> dict:
    """Additional labour supply and the Exchequer tax-wedge revenue (GBP/year)."""
    delta_workers = (float(elasticity) * float(density_change_pct) / 100.0
                     * float(total_employment))
    annual_tax = delta_workers * float(gross_wage) * float(tax_wedge_rate)
    return {"delta_workers": delta_workers, "annual_tax_gbp": annual_tax,
            "elasticity": float(elasticity), "tax_wedge_rate": float(tax_wedge_rate),
            "gross_wage_gbp": float(gross_wage)}


def _r(value, digits: int = 6):
    if isinstance(value, (list, tuple, np.ndarray)):
        return [_r(v, digits) for v in value]
    if isinstance(value, (np.floating, float)):
        value = float(value)
        return round(value, digits) if math.isfinite(value) else None
    return value


def wei_appraisal(employment_base: np.ndarray, employment_scheme: np.ndarray,
                  cost_base: np.ndarray, cost_scheme: np.ndarray,
                  business_benefits_m: float, core_bcr: float,
                  core_benefits_m: float, core_costs_m: float,
                  discount_factors: np.ndarray,
                  zone_ids: list[str] | None = None,
                  params: dict | None = None) -> dict:
    """Monetise TAG A2.1 WEIs and report Core vs WEI-adjusted BCR."""
    p = dict(DEFAULT_WEI_PARAMS)
    p.update({k: float(v) for k, v in (params or {}).items()
              if k in DEFAULT_WEI_PARAMS and v is not None})
    employment_base = np.asarray(employment_base, dtype=float)
    employment_scheme = np.asarray(employment_scheme, dtype=float)
    cost_base = np.asarray(cost_base, dtype=float)
    cost_scheme = np.asarray(cost_scheme, dtype=float)
    if not (employment_base.shape == employment_scheme.shape
            == (cost_base.shape[0],) == (cost_scheme.shape[0],)):
        raise ValueError("employment vectors and cost matrices must share a zone count")

    agg = agglomeration_productivity(
        employment_base, cost_base, cost_scheme,
        gva_per_worker=p["gva_per_worker_gbp"],
        gamma=p["density_decay_gamma"],
        elasticity=p["agglomeration_elasticity"],
        employment_scheme=employment_scheme)
    pv_factor = float(np.sum(np.asarray(discount_factors, dtype=float)))
    agg_pv_m = agg["delta_gva_total"] * pv_factor / 1e6

    ic_pv_m = imperfect_competition(business_benefits_m, p["imperfect_competition_uplift"])

    labour = labour_supply_tax_wedge(agg["mean_change_pct"], float(employment_base.sum()),
                                     gross_wage=p["gross_wage_gbp"],
                                     tax_wedge_rate=p["tax_wedge_rate"],
                                     elasticity=p["labour_supply_elasticity"])
    labour_pv_m = labour["annual_tax_gbp"] * pv_factor / 1e6

    wei_total_m = agg_pv_m + ic_pv_m + labour_pv_m
    core_npv_m = float(core_benefits_m) - float(core_costs_m)
    adjusted_npv_m = core_npv_m + wei_total_m
    adjusted_bcr = ((float(core_benefits_m) + wei_total_m) / float(core_costs_m)
                    if float(core_costs_m) > 0 else None)

    zone_rows = []
    if zone_ids is not None and len(zone_ids) == employment_base.size:
        for i, zid in enumerate(zone_ids):
            zone_rows.append({
                "id": zid,
                "employment_base": _r(employment_base[i], 3),
                "ed_base": _r(agg["ed_base"][i], 4),
                "ed_scheme": _r(agg["ed_scheme"][i], 4),
                "ed_change_pct": _r(agg["ed_change_pct"][i], 8),
                "gva_base_m": _r(agg["gva_base"][i] / 1e6, 4),
                "delta_gva_m_per_year": _r(agg["delta_gva"][i] / 1e6, 6),
            })

    return {
        "method": "DfT TAG Unit A2.1 Wider Economic Impacts (Level 3)",
        "params": {k: _r(v) for k, v in p.items()},
        "levels": {
            "level_1_core": {"bcr": _r(core_bcr), "benefits_m": _r(core_benefits_m),
                             "costs_m": _r(core_costs_m), "npv_m": _r(core_npv_m)},
            "level_3_wei": {"agglomeration_m": _r(agg_pv_m),
                            "imperfect_competition_m": _r(ic_pv_m),
                            "labour_supply_m": _r(labour_pv_m),
                            "total_m": _r(wei_total_m)},
        },
        "core_bcr": _r(core_bcr),
        "adjusted_bcr": _r(adjusted_bcr),
        "core_npv_m": _r(core_npv_m),
        "adjusted_npv_m": _r(adjusted_npv_m),
        "wei_uplift_m": _r(wei_total_m),
        "agglomeration": {
            "elasticity": _r(agg["elasticity"]), "gamma": _r(agg["gamma"]),
            "ed_base_mean": _r(agg["ed_base_mean"], 4),
            "ed_scheme_mean": _r(agg["ed_scheme_mean"], 4),
            "mean_change_pct": _r(agg["mean_change_pct"], 8),
            "delta_gva_m_per_year": _r(agg["delta_gva_total"] / 1e6, 6),
            "pv_m": _r(agg_pv_m),
        },
        "imperfect_competition": {
            "business_benefits_m": _r(business_benefits_m),
            "uplift_rate": _r(p["imperfect_competition_uplift"]),
            "pv_m": _r(ic_pv_m),
        },
        "labour_supply": {
            "delta_workers": _r(labour["delta_workers"], 3),
            "annual_tax_m": _r(labour["annual_tax_gbp"] / 1e6, 6),
            "pv_m": _r(labour_pv_m),
        },
        "discount_factor_sum": _r(pv_factor, 6),
        "zones": zone_rows,
    }
