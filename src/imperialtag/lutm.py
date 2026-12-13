"""Manheim land-use/transport interaction (LUTM) model for CIVE70120.

The Manheim loop couples a short-term transport equilibrium (V*, S*) with a
long-term land-use feedback A_{t+1} = L(A_t, V_t, S_t): accessibility gains
change zonal population and employment, which change travel demand and costs
in the next year.  ``run_lutm`` orchestrates the years; ``spillovers`` reports
the R = M(V,T), E = Q(V,T,S), U = G(V,S) quantities of the Manheim framework.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

__all__ = [
    "ManheimState",
    "manheim_short_term",
    "spillovers",
    "land_use_update",
    "run_lutm",
]

# Land-use feedback below this relative change counts as converged.
# shortcut: fixed absolute tolerance, upgrade to an elasticity-scaled test if
# slow-converging scenarios need it.
CONVERGENCE_TOL = 1e-3


@dataclass
class ManheimState:
    """One year of the Manheim loop: land use, flows, costs and accessibility."""

    year: int
    population: np.ndarray
    employment: np.ndarray
    od_matrix: np.ndarray
    costs: np.ndarray
    accessibility: np.ndarray


def _relative_change(new, old) -> float:
    new = np.asarray(new, dtype=float)
    old = np.asarray(old, dtype=float)
    scale = max(float(np.max(np.abs(old), initial=0.0)),
                float(np.max(np.abs(new), initial=0.0)), 1e-12)
    return float(np.max(np.abs(new - old), initial=0.0)) / scale


def manheim_short_term(demand_fn, supply_fn, od0, cost0,
                       max_iter: int = 50, tol: float = 1e-6) -> dict:
    """Short-term (V*, S*) equilibrium: iterate V = demand(S), S = supply(V)."""
    od = np.asarray(od0, dtype=float).copy()
    cost = np.asarray(cost0, dtype=float).copy()
    residual = float("inf")
    iterations = 0
    for iterations in range(1, max_iter + 1):
        new_od = np.asarray(demand_fn(cost), dtype=float)
        new_cost = np.asarray(supply_fn(new_od), dtype=float)
        if new_od.shape != od.shape or new_cost.shape != cost.shape:
            raise ValueError("demand_fn/supply_fn must keep the (n, n) OD and cost shapes")
        residual = max(_relative_change(new_od, od), _relative_change(new_cost, cost))
        od, cost = new_od, new_cost
        if not np.isfinite(residual):
            break
        if residual < tol:
            return {"od": od, "cost": cost, "iterations": iterations,
                    "converged": True, "residual": residual}
    return {"od": od, "cost": cost, "iterations": iterations,
            "converged": bool(np.isfinite(residual) and residual < tol),
            "residual": residual}


def spillovers(od, costs, service, beta: float = 0.08) -> dict:
    """R = M(V,T), E = Q(V,T,S), U = G(V,S): decay-weighted interaction measures."""
    od = np.asarray(od, dtype=float)
    costs = np.asarray(costs, dtype=float)
    service = np.asarray(service, dtype=float).reshape(-1)
    if od.shape != costs.shape:
        raise ValueError("od and costs must share the (n, n) shape")
    if service.size != od.shape[0]:
        raise ValueError("service must have one value per zone")
    decay = np.exp(np.clip(-beta * costs, -700.0, 700.0))
    weighted = od * decay
    return {
        "R": weighted.sum(axis=1),               # R_i = sum_j V_ij exp(-beta T_ij)
        "E": service * od.sum(axis=0),           # E_j = S_j sum_i V_ij
        "U": float((weighted * service[None, :]).sum()),  # U = sum_ij V_ij S_j exp(-beta T_ij)
    }


def land_use_update(population, employment, accessibility,
                    pop_elasticity: float = 0.15, emp_elasticity: float = 0.10,
                    preserve_totals: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """A_{t+1} = L(A_t, V_t, S_t): zonal population/employment react to accessibility."""
    pop = np.asarray(population, dtype=float)
    emp = np.asarray(employment, dtype=float)
    access = np.asarray(accessibility, dtype=float).reshape(-1)
    if not (pop.size == emp.size == access.size):
        raise ValueError("population, employment and accessibility must share one zone dimension")
    finite = np.isfinite(access)
    if not finite.any():
        return pop.copy(), emp.copy()
    # The constant-elasticity response needs a positive accessibility level:
    # keep positive access as-is, otherwise shift the finite values above zero.
    level = access.copy()
    floor = float(level[finite].min())
    if floor <= 0:
        level = level - floor + 1e-9
    reference = float(np.mean(level[finite]))
    if reference <= 0:
        return pop.copy(), emp.copy()
    ratio = np.where(finite, level / reference, 1.0)
    new_pop = pop * ratio ** float(pop_elasticity)
    new_emp = emp * ratio ** float(emp_elasticity)
    if preserve_totals:
        for current, new in ((pop, new_pop), (emp, new_emp)):
            total = float(current.sum())
            if total > 0 and new.sum() > 0:
                new *= total / new.sum()
    return new_pop, new_emp


def run_lutm(zones: list[dict], transport_fn, years: int = 5,
             pop_elasticity: float = 0.15, emp_elasticity: float = 0.10,
             beta: float = 0.08) -> dict:
    """Multi-year Manheim LUTM loop.

    ``transport_fn(zones)`` returns ``{"od": (n,n), "costs": (n,n),
    "accessibility": (n,), "service": (n,)}``.  Each year's row records the
    transport output V_t/S_t together with the land use A_{t+1} produced by the
    feedback, so the last row matches ``final_zones``.
    """
    work = [dict(z) for z in zones]
    pop = np.array([float(z.get("population", 0.0)) for z in work], dtype=float)
    emp = np.array([float(z.get("employment", 0.0)) for z in work], dtype=float)
    rows: list[dict] = []
    converged = False
    last_change = float("inf")
    horizon = int(years)
    if not 0 <= horizon <= 50:
        # cap: each year is a full O(n^2) transport pass; long horizons belong in a batch job.
        raise ValueError("lutm years must be within [0, 50]")
    for year in range(1, horizon + 1):
        for zone, p, e in zip(work, pop, emp, strict=True):
            zone["population"], zone["employment"] = float(p), float(e)
        transport = transport_fn(work)
        od = np.asarray(transport["od"], dtype=float)
        costs = np.asarray(transport["costs"], dtype=float)
        service = np.asarray(transport.get("service", np.zeros_like(pop)), dtype=float).reshape(-1)
        if transport.get("accessibility") is not None:
            access = np.asarray(transport["accessibility"], dtype=float).reshape(-1)
        else:
            # Fallback: decayed opportunity mass by origin.
            access = np.exp(np.clip(-beta * costs, -700.0, 700.0)).sum(axis=1)
        sp = spillovers(od, costs, service, beta=beta)
        new_pop, new_emp = land_use_update(pop, emp, access, pop_elasticity,
                                           emp_elasticity, preserve_totals=True)
        last_change = max(_relative_change(new_pop, pop), _relative_change(new_emp, emp))
        state = ManheimState(year=year, population=new_pop, employment=new_emp,
                             od_matrix=od, costs=costs, accessibility=access)
        row = asdict(state)
        row["spillovers"] = {"R": sp["R"].tolist(), "E": sp["E"].tolist(), "U": sp["U"]}
        rows.append(row)
        pop, emp = new_pop, new_emp
        converged = last_change < CONVERGENCE_TOL
    for zone, p, e in zip(work, pop, emp, strict=True):
        zone["population"], zone["employment"] = float(p), float(e)
    summary = {
        "years": len(rows),
        "population_total": float(pop.sum()),
        "employment_total": float(emp.sum()),
        "accessibility_mean": float(np.mean(rows[-1]["accessibility"])) if rows else 0.0,
        "last_change": last_change,
        "converged": converged,
        "elasticities": {"population": pop_elasticity, "employment": emp_elasticity},
    }
    return {"years": rows, "final_zones": work, "converged": converged, "summary": summary}
