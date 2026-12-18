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
    "estimate_elasticities",
]

# Land-use feedback below this relative change counts as converged.
# shortcut: fixed absolute tolerance, upgrade to an elasticity-scaled test if
# slow-converging scenarios need it.
CONVERGENCE_TOL = 1e-6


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


def _as_zone_vector(value) -> np.ndarray:
    return np.asarray(value, dtype=float).reshape(-1)


def _ols_slope_r2(x: np.ndarray, y: np.ndarray) -> tuple[float, float, int]:
    """Least-squares slope and R^2 of y on x (with intercept), no scipy."""
    n = int(x.size)
    if n < 2:
        return 0.0, 0.0, n
    x_mean, y_mean = float(x.mean()), float(y.mean())
    sxx = float(((x - x_mean) ** 2).sum())
    if sxx <= 0.0:
        return 0.0, 0.0, n
    slope = float(((x - x_mean) * (y - y_mean)).sum() / sxx)
    intercept = y_mean - slope * x_mean
    ss_res = float(((y - intercept - slope * x) ** 2).sum())
    ss_tot = float(((y - y_mean) ** 2).sum())
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else (1.0 if ss_res <= 0 else 0.0)
    return slope, r2, n


def estimate_elasticities(history: list[dict]) -> dict:
    """Recover the observed population/employment response to accessibility.

    Consecutive history rows are differenced in logs, one observation per zone
    and year transition: ``d log pop`` and ``d log emp`` are regressed on
    ``d log access`` with an intercept, so a constant-elasticity response
    ``A_{t+1} = A_t * (access_t / access_{t-1}) ** e`` recovers ``e``.  Rows may
    hold scalars or per-zone arrays; only positive finite values are used.
    ``n`` is the number of observations shared by both fits (the smaller
    count); elasticities and R^2 are 0.0 when there is nothing to fit.
    """
    xs_pop: list[np.ndarray] = []
    ys_pop: list[np.ndarray] = []
    xs_emp: list[np.ndarray] = []
    ys_emp: list[np.ndarray] = []
    for prev, curr in zip(history, history[1:]):
        access0 = _as_zone_vector(prev.get("accessibility", []))
        access1 = _as_zone_vector(curr.get("accessibility", []))
        pop0 = _as_zone_vector(prev.get("population", []))
        pop1 = _as_zone_vector(curr.get("population", []))
        emp0 = _as_zone_vector(prev.get("employment", []))
        emp1 = _as_zone_vector(curr.get("employment", []))
        try:
            access0, access1, pop0, pop1, emp0, emp1 = np.broadcast_arrays(
                access0, access1, pop0, pop1, emp0, emp1)
        except ValueError:
            continue
        base = ((access0 > 0) & (access1 > 0)
                & np.isfinite(access0) & np.isfinite(access1))
        if not base.any():
            continue
        with np.errstate(divide="ignore", invalid="ignore"):
            x = np.log(access1[base] / access0[base])
            for values0, values1, xs, ys in (
                    (pop0[base], pop1[base], xs_pop, ys_pop),
                    (emp0[base], emp1[base], xs_emp, ys_emp)):
                ok = (values0 > 0) & (values1 > 0) & np.isfinite(values0) & np.isfinite(values1)
                xs.append(x[ok])
                ys.append(np.log(values1[ok] / values0[ok]))

    def pooled(parts: list[np.ndarray]) -> np.ndarray:
        return np.concatenate(parts) if parts else np.zeros(0)

    pop_slope, pop_r2, n_pop = _ols_slope_r2(pooled(xs_pop), pooled(ys_pop))
    emp_slope, emp_r2, n_emp = _ols_slope_r2(pooled(xs_emp), pooled(ys_emp))
    return {"pop_elasticity": pop_slope, "emp_elasticity": emp_slope,
            "r2_pop": pop_r2, "r2_emp": emp_r2, "n": int(min(n_pop, n_emp))}


def run_lutm(zones: list[dict], transport_fn, years: int = 5,
             pop_elasticity: float = 0.15, emp_elasticity: float = 0.10,
             beta: float = 0.08, capacity_scale: float = 1.0,
             congestion_alpha: float = 0.15,
             congestion_gamma: float = 4.0,
             tol: float = CONVERGENCE_TOL) -> dict:
    """Multi-year Manheim LUTM loop with supply feedback.

    ``transport_fn(zones)`` returns ``{"od": (n,n), "costs": (n,n),
    "accessibility": (n,), "service": (n,)}``.  Each year's row records the
    transport output V_t/S_t together with the land use A_{t+1} produced by the
    feedback, so the last row matches ``final_zones``.

    Supply feedback: the OD of year ``t`` is kept, and the costs of year
    ``t+1`` are the transport costs scaled by the BPR-style factor
    ``1 + congestion_alpha * (V_t / capacity) ** congestion_gamma``.
    ``capacity`` is ``capacity_scale`` times the mean OD cell of the first year
    with positive demand (a larger ``capacity_scale`` means less congestion);
    ``congestion_alpha=0`` disables the feedback.  ``tol`` is the relative
    change below which the loop counts as ``converged``; ``residual_history``
    holds the per-year population, employment and accessibility residuals
    (accessibility has no prior year to compare with in year 1).
    """
    work = [dict(z) for z in zones]
    pop = np.array([float(z.get("population", 0.0)) for z in work], dtype=float)
    emp = np.array([float(z.get("employment", 0.0)) for z in work], dtype=float)
    rows: list[dict] = []
    residual_history: list[dict] = []
    converged = False
    last_change = float("inf")
    horizon = int(years)
    if not 0 <= horizon <= 50:
        # cap: each year is a full O(n^2) transport pass; long horizons belong in a batch job.
        raise ValueError("lutm years must be within [0, 50]")
    prev_od = None
    prev_access = None
    capacity = None
    for year in range(1, horizon + 1):
        for zone, p, e in zip(work, pop, emp, strict=True):
            zone["population"], zone["employment"] = float(p), float(e)
        transport = transport_fn(work)
        od = np.asarray(transport["od"], dtype=float).copy()
        costs = np.asarray(transport["costs"], dtype=float).copy()
        service = np.asarray(transport.get("service", np.zeros_like(pop)), dtype=float).reshape(-1)
        if capacity is None and od.size:
            mean_od = float(np.mean(od))
            if mean_od > 0:
                capacity = max(float(capacity_scale) * mean_od, 1e-12)
        if prev_od is not None and capacity is not None and congestion_alpha:
            ratio = np.clip(prev_od / capacity, 0.0, 1e6)
            costs = costs * (1.0 + float(congestion_alpha)
                             * ratio ** float(congestion_gamma))
        prev_od = od
        if transport.get("accessibility") is not None:
            access = np.asarray(transport["accessibility"], dtype=float).reshape(-1)
        else:
            # Fallback: decayed opportunity mass by origin.
            access = np.exp(np.clip(-beta * costs, -700.0, 700.0)).sum(axis=1)
        sp = spillovers(od, costs, service, beta=beta)
        new_pop, new_emp = land_use_update(pop, emp, access, pop_elasticity,
                                           emp_elasticity, preserve_totals=True)
        pop_residual = _relative_change(new_pop, pop)
        emp_residual = _relative_change(new_emp, emp)
        access_residual = (None if prev_access is None
                           else _relative_change(access, prev_access))
        prev_access = access
        last_change = max(pop_residual, emp_residual)
        residual_history.append({"year": year, "population": pop_residual,
                                 "employment": emp_residual,
                                 "accessibility": access_residual})
        state = ManheimState(year=year, population=new_pop, employment=new_emp,
                             od_matrix=od, costs=costs, accessibility=access)
        row = asdict(state)
        row["spillovers"] = {"R": sp["R"].tolist(), "E": sp["E"].tolist(), "U": sp["U"]}
        rows.append(row)
        pop, emp = new_pop, new_emp
        converged = (last_change < tol
                     and (access_residual is None or access_residual < tol))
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
    return {"years": rows, "final_zones": work, "converged": converged,
            "summary": summary, "residual_history": residual_history}
