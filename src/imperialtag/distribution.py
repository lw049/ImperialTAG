"""Matrix balancing and doubly-constrained demand distribution.

Two solvers are provided:

* :func:`furness` - vectorised iterative proportional fitting (IPF), alternating
  row and column scaling until both marginals match their targets.
* :func:`doubly_constrained_gravity` - the simultaneous
  distribution/modal-split gravity model

      T_ijk = A'_i * O_i * B'_j * D_j * exp(-lambda * c_ijk)

  using the composite logsum impedance

      C_ij = -(1/beta) * ln(sum_k exp(-lambda * c_ijk)).

  Because the right-hand side is an IPF of the seed ``exp(-lambda_g * C_ij)``
  to ``O`` and ``D``, the solver reuses the Furness engine and returns the
  balancing factors ``A'`` and ``B'``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .generalised_cost import (MODES, PURPOSES, TransportModel, incremental_logit,
                               composite_cost, vot_gbp_per_hour)


# ---------------------------------------------------------------------------
# IPF / Furness
# ---------------------------------------------------------------------------
@dataclass
class BalanceResult:
    matrix: np.ndarray
    iterations: int
    max_error: float
    row_factors: np.ndarray
    col_factors: np.ndarray


def _logsumexp(a: np.ndarray, axis: int) -> np.ndarray:
    mx = np.max(a, axis=axis, keepdims=True)
    mx = np.where(np.isfinite(mx), mx, 0.0)
    with np.errstate(divide="ignore"):
        out = np.squeeze(mx, axis=axis) + np.log(np.sum(np.exp(a - mx), axis=axis))
    return out


def furness(seed: np.ndarray, row_targets: np.ndarray, col_targets: np.ndarray,
            tol: float = 1e-10, max_iter: int = 2000) -> BalanceResult:
    """Vectorised Furness IPF: alternate row/column scaling to the marginals.

    Runs in log space so extreme seeds or targets cannot overflow.
    """
    seed = np.asarray(seed, dtype=float)
    rows = np.asarray(row_targets, dtype=float)
    cols = np.asarray(col_targets, dtype=float)
    if seed.ndim != 2 or seed.shape != (rows.size, cols.size):
        raise ValueError("seed must be (len(row_targets), len(col_targets))")
    if np.any(rows < 0) or np.any(cols < 0):
        raise ValueError("marginals must be non-negative")
    if seed.sum() <= 0:
        raise ValueError("seed matrix must have positive total")

    with np.errstate(divide="ignore"):
        log_m = np.where(seed > 0, np.log(seed), -np.inf)
    # IPF is scale invariant: shift the log seed to keep everything <= 1.
    offset = float(np.max(log_m[np.isfinite(log_m)]))
    log_m = log_m - offset
    log_r = np.zeros(rows.size)
    log_c = np.zeros(cols.size)
    err = math.inf
    it = 0
    for it in range(1, max_iter + 1):
        cur = log_m + log_r[:, None] + log_c[None, :]
        lr = _logsumexp(cur, axis=1)
        need = rows > 0
        if np.any(need & ~np.isfinite(lr)):
            raise ValueError("seed row with zero mass cannot meet a positive target")
        step = np.full(rows.size, -np.inf)
        step[need] = np.log(rows[need]) - lr[need]
        log_r = log_r + step
        cur = log_m + log_r[:, None] + log_c[None, :]
        lc = _logsumexp(cur, axis=0)
        need = cols > 0
        if np.any(need & ~np.isfinite(lc)):
            raise ValueError("seed column with zero mass cannot meet a positive target")
        step = np.full(cols.size, -np.inf)
        step[need] = np.log(cols[need]) - lc[need]
        log_c = log_c + step
        m = np.exp(log_m + log_r[:, None] + log_c[None, :])
        err = max(float(np.abs(m.sum(axis=1) - rows).max()),
                  float(np.abs(m.sum(axis=0) - cols).max()))
        if err < tol:
            break
    # T = seed * row_factor * col_factor; the offset shift is returned to row.
    # Factors are diagnostic, so clip to the float range for extreme seeds.
    row_factors = np.exp(np.clip(log_r - offset, -745.0, 709.0))
    col_factors = np.exp(np.clip(log_c, -745.0, 709.0))
    return BalanceResult(matrix=m, iterations=it, max_error=err,
                         row_factors=row_factors, col_factors=col_factors)


def doubly_constrained_gravity(O: np.ndarray, D: np.ndarray, cost: np.ndarray,
                               lam: float, tol: float = 1e-10,
                               max_iter: int = 2000) -> BalanceResult:
    """T_ij = A'_i O_i B'_j D_j exp(-lambda C_ij) via IPF on the logsum seed."""
    cost = np.asarray(cost, dtype=float)
    seed = np.zeros_like(cost)
    finite = np.isfinite(cost)
    seed[finite] = np.exp(-lam * cost[finite])
    res = furness(seed, np.asarray(O, dtype=float), np.asarray(D, dtype=float),
                  tol=tol, max_iter=max_iter)
    return res


# ---------------------------------------------------------------------------
# Vectorised logit helpers
# ---------------------------------------------------------------------------
def _row_softmax(utilities: np.ndarray) -> np.ndarray:
    finite = np.isfinite(utilities)
    masked = np.where(finite, utilities, -np.inf)
    mx = np.max(masked, axis=1, keepdims=True)
    mx = np.where(np.isfinite(mx), mx, 0.0)
    exps = np.where(finite, np.exp(masked - mx), 0.0)
    totals = exps.sum(axis=1, keepdims=True)
    return np.divide(exps, totals, out=np.zeros_like(exps), where=totals > 0)


def logit_share_matrix(costs: np.ndarray, lam: float, asc: np.ndarray,
                       extra: np.ndarray | None = None) -> np.ndarray:
    """costs (N, M) -> shares (N, M). Rows with no available mode are all zero."""
    u = -lam * np.where(np.isfinite(costs), costs, np.inf) + asc[None, :]
    if extra is not None:
        u = u + extra
    return _row_softmax(u)


def incremental_logit_matrix(p0: np.ndarray, c0: np.ndarray, c1: np.ndarray,
                             lam: float, extra0: np.ndarray | None = None,
                             extra1: np.ndarray | None = None) -> np.ndarray:
    """M2.1 incremental logit, vectorised over rows; each row still sums to 1.

    ``extra0``/``extra1`` are optional utility corrections (for example the
    Path Size Logit term ``beta*ln(PS_k)``) in the base and scheme cases.
    """
    both = np.isfinite(c0) & np.isfinite(c1)
    with np.errstate(invalid="ignore"):
        delta = np.where(both, c1 - c0, 0.0)
    extra = 0.0
    if extra0 is not None or extra1 is not None:
        e0 = np.zeros_like(delta) if extra0 is None else np.asarray(extra0, dtype=float)
        e1 = np.zeros_like(delta) if extra1 is None else np.asarray(extra1, dtype=float)
        extra = e1 - e0
    terms = np.where(both, p0 * np.exp(np.clip(-lam * delta + extra, -700.0, 700.0)), 0.0)
    totals = terms.sum(axis=2, keepdims=True)
    out = np.divide(terms, totals, out=np.array(p0, copy=True), where=totals > 0)
    return out


def composite_cost_matrix(costs: np.ndarray, lam: float, beta: float) -> np.ndarray:
    """C_ij = -(1/beta)*ln(sum_k exp(-lambda*c_ijk)), numerically stable.

    Accepts either (N, M) for one OD pair or (N, N, M) for a matrix.
    """
    arr = np.asarray(costs, dtype=float)
    single = arr.ndim == 2
    if single:
        arr = arr[None, :, :]
    finite = np.isfinite(arr)
    masked = np.where(finite, arr, np.inf)
    m = np.min(masked, axis=2)
    m_safe = np.where(np.isfinite(m), m, 0.0)
    s = np.sum(np.where(finite, np.exp(-lam * (masked - m_safe[:, :, None])), 0.0), axis=2)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = (lam * m_safe - np.log(s)) / beta
    out = np.where(s > 0, out, np.inf)
    return out[0] if single else out


def calibrate_asc_matrix(costs: np.ndarray, modes: list[str], targets: dict,
                         lam: float, extra: np.ndarray | None = None,
                         iterations: int = 300, tol: float = 1e-11,
                         weights: np.ndarray | None = None) -> np.ndarray:
    """Vectorised ASC calibration to target aggregate shares.

    ``weights`` (one per OD row) let the calibration match demand-weighted
    shares rather than an unweighted average over the matrix.
    """
    n, m = costs.shape[0], costs.shape[1]
    target = np.array([max(float(targets.get(k, 0.0)), 1e-9) for k in modes])
    target = target / target.sum()
    w = np.ones(n) if weights is None else np.asarray(weights, dtype=float)
    w = w / max(w.sum(), 1e-12)
    asc = np.zeros(m)
    for _ in range(iterations):
        shares = logit_share_matrix(costs, lam, asc, extra)
        agg = (shares * w[:, None]).sum(axis=0)
        agg = np.maximum(agg, 1e-12)
        step = np.log(target / agg)
        asc += step
        asc -= asc.mean()
        if np.max(np.abs(step)) < tol:
            break
    return asc


# ---------------------------------------------------------------------------
# Demand model
# ---------------------------------------------------------------------------
def trip_ends(zones: list[dict], purpose: str, values: dict) -> tuple[np.ndarray, np.ndarray]:
    """Origins from population, destinations from employment/population mix."""
    pop = np.array([float(z["population"]) for z in zones])
    emp = np.array([float(z["employment"]) for z in zones])
    share = float(values["purpose_shares"][purpose])
    total = pop.sum() * float(values["trips_per_person_day"]) * share
    O = pop / pop.sum() * total
    if purpose in ("commute", "business"):
        attract = emp
    else:
        attract = 0.5 * emp + 0.5 * pop
    D = attract / attract.sum() * total
    return O, D


def _cost_stack(model: TransportModel, purpose: str) -> np.ndarray:
    """(n_zones, n_zones, n_modes) generalised cost in pounds."""
    zids = [z["id"] for z in model.zones]
    idx = {z: i for i, z in enumerate(zids)}
    costs = model.cost_matrix(purpose)
    stack = np.full((len(zids), len(zids), len(MODES)), np.inf)
    for m, mode in enumerate(MODES):
        for (o, d), c in costs.get(mode, {}).items():
            if o in idx and d in idx:
                stack[idx[o], idx[d], m] = c
    return stack


def _car_extra(zones: list[dict]) -> np.ndarray:
    """(N, M) utility shift reflecting car availability from ownership."""
    n = len(zones)
    extra = np.zeros((n * n, len(MODES)))
    car_col = MODES.index("car")
    for i, z in enumerate(zones):
        own = min(1.0, max(0.05, float(z["car_ownership"])))
        extra[i * n:(i + 1) * n, car_col] = math.log(own)
    return extra


@dataclass
class DemandResult:
    zone_ids: list[str]
    modes: list[str]
    purposes: dict
    totals: dict
    mode_share_base: dict
    mode_share_scheme: dict
    asc: dict

    def summary(self) -> dict:
        return {
            "zones": len(self.zone_ids),
            "modes": self.modes,
            "totals": self.totals,
            "mode_share_base": self.mode_share_base,
            "mode_share_scheme": self.mode_share_scheme,
            "asc": self.asc,
            "purposes": {p: {k: v for k, v in d.items() if k != "arrays"}
                         for p, d in self.purposes.items()},
        }


def build_demand(scenario: dict, base_model: TransportModel,
                 scheme_model: TransportModel) -> DemandResult:
    values = scenario["assumptions"]["values"]
    base_zones = base_model.zones
    scheme_zones = scheme_model.zones
    zids = [z["id"] for z in base_zones]
    lam = float(values["logit_lambda"])
    lam_g = float(values["gravity_lambda"])
    beta = float(values["logsum_beta"])
    beta_ps = float(values.get("path_size_beta", 0.5))
    targets = values["mode_targets"]
    extra = _car_extra(base_zones)
    n = len(zids)

    asc: dict[str, np.ndarray] = {}
    purposes: dict = {}
    share0_list, share1_list, weight_list = [], [], []
    total_base = total_scheme = 0.0
    cs_total = 0.0

    for purpose in PURPOSES:
        c0 = _cost_stack(base_model, purpose)
        c1 = _cost_stack(scheme_model, purpose)
        # Path Size Logit: beta*ln(PS_k) corrects the MNL IIA bias where a
        # mode's corridor overlaps another mode's corridor.
        ps0 = base_model.path_size_extra(purpose, beta_ps).reshape(n, n, len(MODES))
        ps1 = scheme_model.path_size_extra(purpose, beta_ps).reshape(n, n, len(MODES))
        extra_p = extra + ps0.reshape(-1, len(MODES))
        O0, D0 = trip_ends(base_zones, purpose, values)
        O1, D1 = trip_ends(scheme_zones, purpose, values)
        row_weights = np.outer(O0, D0).ravel()
        asc_p = calibrate_asc_matrix(c0.reshape(-1, len(MODES)), list(MODES), targets,
                                     lam, extra_p, weights=row_weights)
        asc[purpose] = asc_p
        p0 = logit_share_matrix(c0.reshape(-1, len(MODES)), lam, asc_p, extra_p).reshape(n, n, len(MODES))
        p1 = incremental_logit_matrix(p0, c0, c1, lam, extra0=ps0, extra1=ps1)
        C0 = composite_cost_matrix(c0, lam, beta)
        C1 = composite_cost_matrix(c1, lam, beta)

        T0 = doubly_constrained_gravity(O0, D0, C0, lam_g)
        T1 = doubly_constrained_gravity(O1, D1, C1, lam_g)
        T0m = T0.matrix[:, :, None] * p0
        T1m = T1.matrix[:, :, None] * p1
        with np.errstate(invalid="ignore"):
            cs_ij = 0.5 * (T0.matrix + T1.matrix) * (C0 - C1)
        cs_ij = np.where(np.isfinite(cs_ij), cs_ij, 0.0)
        f0 = np.where(np.isfinite(C0), T0.matrix, 0.0)
        f1 = np.where(np.isfinite(C1), T1.matrix, 0.0)
        share0 = np.divide(T0m.sum(axis=(0, 1)), f0.sum(), out=np.zeros(len(MODES)),
                           where=f0.sum() > 0)
        share1 = np.divide(T1m.sum(axis=(0, 1)), f1.sum(), out=np.zeros(len(MODES)),
                           where=f1.sum() > 0)
        weight = max(f0.sum(), 1e-9)
        share0_list.append(dict(zip(MODES, share0.tolist())))
        share1_list.append(dict(zip(MODES, share1.tolist())))
        weight_list.append(weight)
        total_base += float(T0.matrix.sum())
        total_scheme += float(T1.matrix.sum())
        cs_total += float(np.nansum(cs_ij))

        purposes[purpose] = {
            "O": O0.round(3).tolist(), "D": D0.round(3).tolist(),
            "trips_base": round(float(T0.matrix.sum()), 3),
            "trips_scheme": round(float(T1.matrix.sum()), 3),
            "share_base": {m: round(float(s), 6) for m, s in zip(MODES, share0)},
            "share_scheme": {m: round(float(s), 6) for m, s in zip(MODES, share1)},
            "consumer_surplus_gbp_day": round(float(np.nansum(cs_ij)), 2),
            "furness_iterations": {"base": T0.iterations, "scheme": T1.iterations},
            "furness_error": {"base": T0.max_error, "scheme": T1.max_error},
            "arrays": {"T0": T0.matrix, "T1": T1.matrix, "p0": p0, "p1": p1,
                       "C0": C0, "C1": C1, "cs_ij": cs_ij},
        }

    # Weight each purpose by its trip total when aggregating mode shares.
    def weighted(shares: list[dict]) -> dict:
        total = sum(weight_list) or 1.0
        agg = {m: 0.0 for m in MODES}
        for s, w in zip(shares, weight_list):
            for m in MODES:
                agg[m] += s.get(m, 0.0) * w
        return {m: round(float(v / total), 6) for m, v in agg.items()}

    totals = {
        "trips_base_daily": round(total_base, 3),
        "trips_scheme_daily": round(total_scheme, 3),
        "trips_delta_daily": round(total_scheme - total_base, 3),
        "consumer_surplus_gbp_day": round(cs_total, 2),
    }
    return DemandResult(zone_ids=zids, modes=list(MODES), purposes=purposes, totals=totals,
                        mode_share_base=weighted(share0_list),
                        mode_share_scheme=weighted(share1_list),
                        asc={p: {m: round(float(v), 6) for m, v in zip(MODES, a)}
                             for p, a in asc.items()})
