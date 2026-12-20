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

from .generalised_cost import (MODES, PURPOSES, TransportModel, mode_index,
                               vot_gbp_per_hour)
from .nested_logit import DEFAULT_NESTS, nested_logit_shares, nested_logsum
from .spatial import DETOUR_FACTOR, haversine_m

# Extra alternative used only by the opt-in nested-active mode choice.  Cycle is
# already in MODES; walk is appended last so every existing mode index (rail 0,
# bus 1, car 2, cycle 3) is preserved for the appraisal.
ACTIVE_MODES: tuple[str, ...] = ("walk",)
NESTED_MODES: tuple[str, ...] = MODES + ACTIVE_MODES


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
    converged: bool = True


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
    if int(max_iter) < 1:
        raise ValueError("max_iter must be at least 1")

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
                         row_factors=row_factors, col_factors=col_factors,
                         converged=bool(err < tol))


def doubly_constrained_gravity(O: np.ndarray, D: np.ndarray, cost: np.ndarray,
                               lam: float, tol: float = 1e-10,
                               max_iter: int = 2000) -> BalanceResult:
    """T_ij = A'_i O_i B'_j D_j exp(-lambda C_ij) via IPF on the logsum seed."""
    return doubly_constrained_gravity_deterrence(O, D, cost, kind="exponential",
                                                beta=lam, tol=tol, max_iter=max_iter)


def deterrence(cost, kind: str = "exponential", beta: float = 0.1,
               alpha: float = 1.0, gamma: float = 1.0) -> np.ndarray:
    """Deterrence f(c): exp(-beta*c) | c**-alpha | c**gamma * exp(-beta*c) (Tanner)."""
    c = np.asarray(cost, dtype=float)
    out = np.zeros_like(c)
    finite = np.isfinite(c)
    if kind == "exponential":
        out[finite] = np.exp(-beta * c[finite])
    elif kind == "power":
        # shortcut: non-positive costs are floored at 1e-6 so c**-alpha is finite.
        out[finite] = np.maximum(c[finite], 1e-6) ** (-alpha)
    elif kind == "tanner":
        # shortcut: non-positive costs are floored at 1e-6 (Tanner is defined
        # for a positive cost); revisit if negative logsum impedances matter.
        cc = np.maximum(c[finite], 1e-6)
        out[finite] = cc ** gamma * np.exp(-beta * cc)
    else:
        raise ValueError(f"unknown deterrence kind: {kind!r}")
    return out


def doubly_constrained_gravity_deterrence(O, D, cost, kind="exponential",
                                          beta=0.1, alpha=1.0, gamma=1.0,
                                          tol: float = 1e-10,
                                          max_iter: int = 2000) -> BalanceResult:
    """Doubly-constrained gravity with a selectable deterrence function.

    ``beta`` is the destination-deterrence parameter of the distribution model,
    deliberately SEPARATE from the mode-split logit ``lambda`` (different
    behavioural margins): pass ``gravity_lambda`` here, not ``logit_lambda``.
    """
    cost = np.asarray(cost, dtype=float)
    seed = deterrence(cost, kind=kind, beta=beta, alpha=alpha, gamma=gamma)
    return furness(seed, np.asarray(O, dtype=float), np.asarray(D, dtype=float),
                   tol=tol, max_iter=max_iter)


def estimate_od_matrix(link_counts, path_incidence, prior, weights=None,
                       max_iter: int = 100, tol: float = 1e-6) -> dict:
    """Constrained GLS/IPF inverse-OD estimation matching V_obs_a = sum_ij T_ij p_ij^a.

    Entropy-prior GLS solved by weighted IPF (sequential link scaling)
    T_ij <- T_ij * prod_a (V_obs_a / V_hat_a)^{w_a p_ij^a}, which keeps
    T_ij >= 0.  ``path_incidence`` is (n_links, n_od_pairs); returns
    {"matrix", "link_counts", "max_error", "iterations", "converged"}.
    """
    P = np.asarray(path_incidence, dtype=float)
    V = np.asarray(link_counts, dtype=float).ravel()
    if P.ndim != 2 or P.shape[0] != V.size:
        raise ValueError("path_incidence must be (n_links, n_od_pairs) matching link_counts")
    prior_arr = np.asarray(prior, dtype=float).ravel()
    if prior_arr.size != P.shape[1]:
        raise ValueError("prior must have one entry per OD pair")
    if np.any(prior_arr < 0) or np.any(V < 0):
        raise ValueError("counts and prior must be non-negative")
    w = np.ones_like(V) if weights is None else np.asarray(weights, dtype=float).ravel()
    if w.size != V.size:
        raise ValueError("weights must have one entry per link")
    T = prior_arr.copy()
    vhat = P @ T
    scale = max(1.0, float(V.max()) if V.size else 1.0)
    err = math.inf
    it = 0
    for it in range(1, max_iter + 1):
        for a in range(V.size):
            if V[a] <= 0 or w[a] <= 0:
                continue
            vhat_a = float(P[a] @ T)
            if vhat_a <= 0:
                continue
            with np.errstate(divide="ignore"):
                log_factor = w[a] * math.log(V[a] / vhat_a)
            # shortcut: per-link step clipped to exp(+/-5) for numerical
            # stability on very inconsistent counts.
            factor = math.exp(min(5.0, max(-5.0, log_factor)))
            T = T * np.where(P[a] > 0, factor ** P[a], 1.0)
        vhat = P @ T
        err = float(np.abs(vhat - V).max()) if V.size else 0.0
        if err <= tol * scale:
            break
    return {"matrix": T, "link_counts": vhat, "max_error": err,
            "iterations": it, "converged": bool(err <= tol * scale)}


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
    shares rather than an unweighted average over the matrix.  Alternatives
    that are unavailable in every row are held at zero and dropped from the
    target normalisation, so an omitted mode cannot distort the others.
    """
    n, m = costs.shape[0], costs.shape[1]
    available = np.isfinite(costs).any(axis=0)
    target = np.array([max(float(targets.get(k, 0.0)), 1e-9) if available[i] else 0.0
                       for i, k in enumerate(modes)])
    if target.sum() <= 0:
        target = available.astype(float)
        if target.sum() <= 0:
            return np.zeros(m)
    target = target / target.sum()
    w = np.ones(n) if weights is None else np.asarray(weights, dtype=float)
    w = w / max(w.sum(), 1e-12)
    # A mode cannot take more than the weighted share of rows where it exists;
    # without this projection the solver chases an impossible target forever.
    cap = (np.isfinite(costs) * w[:, None]).sum(axis=0)
    for _ in range(m):
        over = np.maximum(target - cap, 0.0)
        if over.sum() <= 1e-12:
            break
        target = np.minimum(target, cap)
        room = cap - target
        if room.sum() <= 1e-12:
            break
        target = target + over.sum() * room / room.sum()
    asc = np.zeros(m)
    active = available & (target > 0)
    for _ in range(iterations):
        shares = logit_share_matrix(costs, lam, asc, extra)
        agg = (shares * w[:, None]).sum(axis=0)
        error = np.where(active, target - agg, 0.0)
        if np.max(np.abs(error)) < max(float(tol), 1e-7):
            break
        # Newton step on diag(agg) - agg agg^T, restricted to active modes.
        # The plain fixed point overshoots (the share response is damped by
        # 1 - share) and never converged within 300 iterations.
        jacobian = np.diag(agg) - np.outer(agg, agg)
        step = np.zeros(m)
        idx = np.where(active)[0]
        if len(idx):
            step[idx] = np.linalg.lstsq(jacobian[np.ix_(idx, idx)], error[idx],
                                       rcond=None)[0]
        asc += np.clip(step, -10.0, 10.0)
        if available.any():
            asc[available] -= asc[available].mean()
    asc[~available] = 0.0
    return asc


# ---------------------------------------------------------------------------
# CIVE70120 category analysis (trip generation by household stratum)
# ---------------------------------------------------------------------------
CAR_OWNERSHIP_BANDS = ("0", "1", "2+")
INCOME_STRATA = ("low", "mid", "high")

# Average persons per household (ONS-style), used to turn population into households.
PERSONS_PER_HOUSEHOLD = 2.4
# Share of car-owning households with two or more cars.
TWO_PLUS_CAR_SHARE = 0.30
# Income elasticity of trip making and the stratum income index (-0.5 .. +0.5).
INCOME_TRIP_ELASTICITY = 0.15
INCOME_INDEX = {"low": -0.5, "mid": 0.0, "high": 0.5}
# Car-ownership multiplier on the household trip rate.
CAR_TRIP_FACTOR = {"0": 0.8, "1": 1.0, "2+": 1.2}


def household_strata(zones: list[dict]) -> dict[str, dict[tuple[str, str], float]]:
    """N_{i,h}: households in zone i by (car-ownership band, income stratum).

    Split documented: households = population / 2.4; ``car_ownership`` c is the
    share of households with at least one car, so the bands are
    (1-c, (1-0.30)c, 0.30c); income strata are a tent kernel on the
    IMD-scaled income position (decile 10 = richest).
    """
    out: dict[str, dict[tuple[str, str], float]] = {}
    positions = {"low": 0.0, "mid": 0.5, "high": 1.0}
    for z in zones:
        hh = float(z.get("population", 0.0)) / PERSONS_PER_HOUSEHOLD
        c = min(1.0, max(0.0, float(z.get("car_ownership", 0.0))))
        band = {"0": 1.0 - c, "1": (1.0 - TWO_PLUS_CAR_SHARE) * c,
                "2+": TWO_PLUS_CAR_SHARE * c}
        d = (float(z.get("imd_decile", 5)) - 1.0) / 9.0
        inc = {s: max(1e-9, 1.0 - abs(d - q) / 0.5) for s, q in positions.items()}
        inc_total = sum(inc.values())
        out[z["id"]] = {(b, s): hh * band[b] * inc[s] / inc_total
                       for b in CAR_OWNERSHIP_BANDS for s in INCOME_STRATA}
    return out


def category_analysis(zones: list[dict], values: dict, purpose: str = "commute",
                      telework_share: float = 0.0) -> dict:
    """Category analysis T_i^p = sum_h N_{i,h} * R_h^p (CIVE70120 trip generation).

    R_h^p = 2.4 * trips_per_person_day * purpose_share
    * (1 + income elasticity * income index) * car factor; for the commute
    purpose a share of the trips becomes virtual activity (tele-working) and is
    returned separately as ``virtual_trips``.
    """
    n = len(zones)
    strata = household_strata(zones)
    base = (PERSONS_PER_HOUSEHOLD * float(values.get("trips_per_person_day", 1.8))
            * float(values.get("purpose_shares", {}).get(purpose, 0.0)))
    rates = {f"{b}|{s}": base * (1.0 + INCOME_TRIP_ELASTICITY * INCOME_INDEX[s])
             * CAR_TRIP_FACTOR[b]
             for b in CAR_OWNERSHIP_BANDS for s in INCOME_STRATA}
    tele = min(1.0, max(0.0, float(telework_share))) if purpose == "commute" else 0.0
    by_stratum: dict[str, np.ndarray] = {}
    origins = np.zeros(n)
    for key, rate in rates.items():
        b, s = key.split("|")
        contrib = np.array([strata[z["id"]][(b, s)] for z in zones]) * rate
        by_stratum[key] = contrib
        origins = origins + contrib
    virtual = float(origins.sum() * tele)
    origins = origins * (1.0 - tele)
    return {"origin_totals": origins, "by_stratum": by_stratum,
            "trip_rates": rates, "telework_share": tele,
            "virtual_trips": virtual, "purpose": purpose}


def _category_diagnostic(cat0: dict | None, cat1: dict | None) -> dict:
    """JSON-safe summary of a category-analysis run for DemandResult.purposes."""
    if cat0 is None:
        return {"enabled": False}
    return {
        "enabled": True,
        "purpose": cat0["purpose"],
        "telework_share": cat0["telework_share"],
        "virtual_trips": round(float(cat0["virtual_trips"]), 3),
        "origin_totals": np.round(cat0["origin_totals"], 3).tolist(),
        "origin_totals_scheme": np.round(cat1["origin_totals"], 3).tolist(),
        "by_stratum": {k: np.round(v, 3).tolist() for k, v in cat0["by_stratum"].items()},
        "trip_rates": {k: round(float(v), 6) for k, v in cat0["trip_rates"].items()},
    }


# ---------------------------------------------------------------------------
# Demand model
# ---------------------------------------------------------------------------
def _positive_share(values: np.ndarray, total: float) -> np.ndarray:
    """Shares summing to ``total`` with no zero entry, so IPF always has support."""
    v = np.maximum(np.asarray(values, dtype=float), 0.0)
    if v.sum() <= 0:
        v = np.ones_like(v)
    share = np.maximum(v / v.sum(), 1e-12)
    return share / share.sum() * total


def trip_ends(zones: list[dict], purpose: str, values: dict) -> tuple[np.ndarray, np.ndarray]:
    """Origins from population, destinations from employment/population mix."""
    pop = np.array([float(z["population"]) for z in zones])
    emp = np.array([float(z["employment"]) for z in zones])
    share = float(values["purpose_shares"][purpose])
    total = pop.sum() * float(values["trips_per_person_day"]) * share
    O = _positive_share(pop, total)
    if purpose in ("commute", "business"):
        attract = emp
    else:
        attract = 0.5 * emp + 0.5 * pop
    D = _positive_share(attract, total)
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
    car_col = mode_index("car")
    for i, z in enumerate(zones):
        own = min(1.0, max(0.05, float(z["car_ownership"])))
        extra[i * n:(i + 1) * n, car_col] = math.log(own)
    return extra


def _pad_last_axis(arr: np.ndarray, width: int, fill: float = 0.0) -> np.ndarray:
    """Pad or trim the last axis to ``width`` (mode axis for walk-inclusive arrays)."""
    arr = np.asarray(arr, dtype=float)
    if arr.shape[-1] == width:
        return arr
    if arr.shape[-1] > width:
        return arr[..., :width]
    pad = np.full(arr.shape[:-1] + (width - arr.shape[-1],), fill)
    return np.concatenate([arr, pad], axis=-1)


def _walk_cost_column(model: TransportModel, purpose: str) -> np.ndarray:
    """(n, n) walk generalised cost in GBP, as the last alternative.

    Uses network distance from the scenario walk network; where the synthetic
    network is disconnected it falls back to the same 1.3 great-circle detour
    factor the network construction uses.
    """
    zids = [z["id"] for z in model.zones]
    coords = {z["id"]: (float(z["lon"]), float(z["lat"])) for z in model.zones}
    out = np.full((len(zids), len(zids)), np.inf)
    vot_min = vot_gbp_per_hour(model.values, purpose) / 60.0
    speed = float(model.values["walk_speed_kmh"])
    w_walk = float(model.values["walk_weight"])
    for i, origin in enumerate(zids):
        distances = model.network.distances_from(origin)
        for j, destination in enumerate(zids):
            if i == j:
                continue
            metres = distances.get(destination, math.inf)
            if not math.isfinite(metres):
                metres = haversine_m(*coords[origin], *coords[destination]) * DETOUR_FACTOR
            out[i, j] = vot_min * w_walk * (metres / 1000.0 / speed * 60.0)
    return out


def _extended_cost_stack(model: TransportModel, purpose: str) -> np.ndarray:
    """(n, n, len(NESTED_MODES)) cost stack: the core modes plus walk."""
    core = _cost_stack(model, purpose)
    walk = _walk_cost_column(model, purpose)
    return np.concatenate([core, walk[..., None]], axis=2)


def nested_mode_choice(costs: np.ndarray, asc: np.ndarray, extra: np.ndarray | None,
                       modes: list[str], nests: dict | None = None,
                       mu: float = 0.5, lam: float = 0.08,
                       beta: float | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Nested-logit shares and log-sum composite cost for every OD pair.

    ``costs`` is (n, n, modes), ``asc`` and ``extra`` are indexed by the same
    mode order (``extra`` is flattened row-major as i*n+j).  Returns
    ``(probabilities, composite_cost_gbp)``; the composite cost is
    ``-logsum / beta`` (``beta`` defaults to ``lam``) because utilities are
    ``-lam * cost`` and ``beta`` is the marginal utility of income.
    """
    beta = lam if beta is None else float(beta)
    if beta <= 0:
        raise ValueError("beta must be positive")
    costs = np.asarray(costs, dtype=float)
    nests = DEFAULT_NESTS if nests is None else nests
    n_i, n_j, n_m = costs.shape
    probs = np.zeros_like(costs)
    composite = np.full((n_i, n_j), np.inf)
    for i in range(n_i):
        for j in range(n_j):
            cost_row = costs[i, j]
            usable = np.isfinite(cost_row)
            if not usable.any():
                continue
            row = i * n_j + j
            utilities = {
                modes[k]: (-lam * float(cost_row[k]) + float(asc[k])
                           + (float(extra[row, k]) if extra is not None else 0.0))
                for k in range(n_m) if usable[k]}
            shares = nested_logit_shares(utilities, nests, mu)
            # Match the MNL composite-cost convention: ASCs and path-size
            # corrections shape the shares, not the logsum impedance.
            cost_utilities = {modes[k]: -lam * float(cost_row[k])
                              for k in range(n_m) if usable[k]}
            logsum = nested_logsum(cost_utilities, nests, mu)
            for k in range(n_m):
                probs[i, j, k] = shares.get(modes[k], 0.0)
            composite[i, j] = -logsum / beta
    return probs, composite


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
    curriculum = scenario["assumptions"].get("curriculum", {}) or {}
    use_category = bool(curriculum.get("category_analysis", False))
    telework = float(curriculum.get("telework_share", 0.0))
    det_kind = str(curriculum.get("deterrence", "exponential"))
    det_alpha = float(curriculum.get("deterrence_alpha", 1.0))
    det_gamma = float(curriculum.get("deterrence_gamma", 1.0))
    # Opt-in nested-active mode choice: adds walk to the alternative set and
    # evaluates the active (cycle/walk), public-transport and car nests.
    use_nested = str(curriculum.get("mode_choice", "mnl")).lower() == "nested"
    choice_modes = list(NESTED_MODES if use_nested else MODES)
    nests = DEFAULT_NESTS
    mu = float(values.get("nest_mu", 0.5))

    asc: dict[str, np.ndarray] = {}
    purposes: dict = {}
    share0_list, share1_list, weight_list = [], [], []
    total_base = total_scheme = 0.0
    cs_total = 0.0

    for purpose in PURPOSES:
        if use_nested:
            c0 = _extended_cost_stack(base_model, purpose)
            c1 = _extended_cost_stack(scheme_model, purpose)
            width = c0.shape[2]
            # Path Size Logit correction stays on the core modes; walk has one
            # route per OD so its path-size factor is 1.
            ps0 = _pad_last_axis(
                base_model.path_size_extra(purpose, beta_ps).reshape(n, n, len(MODES)), width)
            ps1 = _pad_last_axis(
                scheme_model.path_size_extra(purpose, beta_ps).reshape(n, n, len(MODES)), width)
            extra0 = _pad_last_axis(extra, width) + ps0.reshape(-1, width)
            extra1 = _pad_last_axis(_car_extra(scheme_zones), width) + ps1.reshape(-1, width)
        else:
            c0 = _cost_stack(base_model, purpose)
            c1 = _cost_stack(scheme_model, purpose)
            # Path Size Logit: beta*ln(PS_k) corrects the MNL IIA bias where a
            # mode's corridor overlaps another mode's corridor.
            ps0 = base_model.path_size_extra(purpose, beta_ps).reshape(n, n, len(MODES))
            ps1 = scheme_model.path_size_extra(purpose, beta_ps).reshape(n, n, len(MODES))
            extra_p = extra + ps0.reshape(-1, len(MODES))
        O0, D0 = trip_ends(base_zones, purpose, values)
        O1, D1 = trip_ends(scheme_zones, purpose, values)
        cat0 = cat1 = None
        if use_category:
            cat0 = category_analysis(base_zones, values, purpose, telework)
            cat1 = category_analysis(scheme_zones, values, purpose, telework)
            O0, O1 = cat0["origin_totals"], cat1["origin_totals"]
            # Keep the doubly-constrained problem consistent: rescale the
            # destination attractions to the category-analysis origin total.
            if D0.sum() > 0:
                D0 = D0 * (O0.sum() / D0.sum())
            if D1.sum() > 0:
                D1 = D1 * (O1.sum() / D1.sum())
        row_weights = np.outer(O0, D0).ravel()
        if use_nested:
            asc_p = calibrate_asc_matrix(
                c0.reshape(-1, width), choice_modes, targets, lam, extra0,
                weights=row_weights)
            asc[purpose] = asc_p
            p0, C0 = nested_mode_choice(c0, asc_p, extra0, choice_modes, nests, mu, lam,
                                        beta=beta)
            p1, C1 = nested_mode_choice(c1, asc_p, extra1, choice_modes, nests, mu, lam,
                                        beta=beta)
        else:
            asc_p = calibrate_asc_matrix(c0.reshape(-1, len(MODES)), list(MODES), targets,
                                         lam, extra_p, weights=row_weights)
            asc[purpose] = asc_p
            p0 = logit_share_matrix(c0.reshape(-1, len(MODES)), lam, asc_p, extra_p).reshape(n, n, len(MODES))
            p1 = incremental_logit_matrix(p0, c0, c1, lam, extra0=ps0, extra1=ps1)
            C0 = composite_cost_matrix(c0, lam, beta)
            C1 = composite_cost_matrix(c1, lam, beta)

        # IPF tolerance is relative to the trip total: an absolute 1e-10 is
        # unreachable at UK trip counts and burns all 2000 iterations.
        ipf_tol = max(1e-10, 1e-10 * float(max(O0.sum(), O1.sum())))
        T0 = doubly_constrained_gravity_deterrence(O0, D0, C0, kind=det_kind,
                                                   beta=lam_g, alpha=det_alpha,
                                                   gamma=det_gamma, tol=ipf_tol)
        T1 = doubly_constrained_gravity_deterrence(O1, D1, C1, kind=det_kind,
                                                   beta=lam_g, alpha=det_alpha,
                                                   gamma=det_gamma, tol=ipf_tol)
        T0m = T0.matrix[:, :, None] * p0
        T1m = T1.matrix[:, :, None] * p1
        with np.errstate(invalid="ignore"):
            cs_ij = 0.5 * (T0.matrix + T1.matrix) * (C0 - C1)
        cs_ij = np.where(np.isfinite(cs_ij), cs_ij, 0.0)
        f0 = np.where(np.isfinite(C0), T0.matrix, 0.0)
        f1 = np.where(np.isfinite(C1), T1.matrix, 0.0)
        share0 = np.divide(T0m.sum(axis=(0, 1)), f0.sum(), out=np.zeros(len(choice_modes)),
                           where=f0.sum() > 0)
        share1 = np.divide(T1m.sum(axis=(0, 1)), f1.sum(), out=np.zeros(len(choice_modes)),
                           where=f1.sum() > 0)
        weight = max(f0.sum(), 1e-9)
        share0_list.append(dict(zip(choice_modes, share0.tolist(), strict=True)))
        share1_list.append(dict(zip(choice_modes, share1.tolist(), strict=True)))
        weight_list.append(weight)
        total_base += float(T0.matrix.sum())
        total_scheme += float(T1.matrix.sum())
        cs_total += float(np.nansum(cs_ij))

        purposes[purpose] = {
            "O": O0.round(3).tolist(), "D": D0.round(3).tolist(),
            "trips_base": round(float(T0.matrix.sum()), 3),
            "trips_scheme": round(float(T1.matrix.sum()), 3),
            "share_base": {m: round(float(s), 6) for m, s in zip(choice_modes, share0, strict=True)},
            "share_scheme": {m: round(float(s), 6) for m, s in zip(choice_modes, share1, strict=True)},
            "consumer_surplus_gbp_day": round(float(np.nansum(cs_ij)), 2),
            "furness_iterations": {"base": T0.iterations, "scheme": T1.iterations},
            "furness_error": {"base": T0.max_error, "scheme": T1.max_error},
            "furness_converged": {"base": T0.converged, "scheme": T1.converged},
            "category": _category_diagnostic(cat0, cat1),
            "deterrence": {"kind": det_kind, "beta": lam_g,
                           "alpha": det_alpha, "gamma": det_gamma},
            "arrays": {"T0": T0.matrix, "T1": T1.matrix, "p0": p0, "p1": p1,
                       "C0": C0, "C1": C1, "cs_ij": cs_ij, "c0": c0, "c1": c1},
        }

    # Weight each purpose by its trip total when aggregating mode shares.
    def weighted(shares: list[dict]) -> dict:
        total = sum(weight_list) or 1.0
        agg = {m: 0.0 for m in choice_modes}
        for s, w in zip(shares, weight_list, strict=True):
            for m in choice_modes:
                agg[m] += s.get(m, 0.0) * w
        return {m: round(float(v / total), 6) for m, v in agg.items()}

    totals = {
        "trips_base_daily": round(total_base, 3),
        "trips_scheme_daily": round(total_scheme, 3),
        "trips_delta_daily": round(total_scheme - total_base, 3),
        "consumer_surplus_gbp_day": round(cs_total, 2),
    }
    return DemandResult(zone_ids=zids, modes=choice_modes, purposes=purposes, totals=totals,
                        mode_share_base=weighted(share0_list),
                        mode_share_scheme=weighted(share1_list),
                        asc={p: {m: round(float(v), 6) for m, v in zip(choice_modes, a, strict=True)}
                             for p, a in asc.items()})


# Average crowding penalty slope: TAG M3.4 values standing above seated, and
# crushed conditions above standing, so in-vehicle time is inflated by
# alpha * max(load_factor - 1, 0).  A daily average load understates the peak.
CROWDING_ALPHA = 0.3
CROWDING_PEAK_FACTOR = 1.6
SERVICE_HOURS_PER_DAY = 16.0
SEATED_LOAD, STANDING_LOAD = 0.75, 1.0


def _service_passenger_hours(demand: DemandResult, model: TransportModel,
                             t_key: str, p_key: str) -> dict[str, float]:
    """In-vehicle passenger-hours per boarded service from one variant's demand."""
    position = {zone_id: i for i, zone_id in enumerate(demand.zone_ids)}
    hours: dict[str, float] = {}
    for purpose in PURPOSES:
        arrays = demand.purposes[purpose]["arrays"]
        trips_matrix, share = arrays[t_key], arrays[p_key]
        for mode in ("rail", "bus"):
            k = mode_index(mode)
            for (origin, destination), leg in model.legs.get(purpose, {}).get(mode, {}).items():
                if not leg.available or not leg.services or leg.ivt_min <= 0:
                    continue
                i, j = position[origin], position[destination]
                trips = float(trips_matrix[i, j] * share[i, j, k])
                if trips <= 0:
                    continue
                per_service = leg.ivt_min / len(leg.services) / 60.0
                for service_id in leg.services:
                    hours[service_id] = hours.get(service_id, 0.0) + trips * per_service
    return hours


def _crowding_summary(model: TransportModel, passenger_hours: dict[str, float],
                      hours: float, alpha: float, peak_factor: float) -> dict:
    """Peak load factors, standing status and crowding time for one variant."""
    rows = {}
    for service in model.services:
        if service.get("mode") not in ("rail", "bus"):
            continue
        sid = service["id"]
        passengers = float(passenger_hours.get(sid, 0.0))
        frequency = 60.0 / max(float(service.get("headway_min", 10.0)), 0.1)
        capacity = max(float(service.get("capacity", 0.0) or 0.0), 0.0)
        capacity_hours = capacity * frequency * hours
        if passengers <= 0 and capacity_hours <= 0:
            continue
        load = passengers / capacity_hours if capacity_hours > 0 else math.inf
        peak = load * peak_factor
        if not math.isfinite(peak):
            status = "no capacity"
        elif peak <= SEATED_LOAD:
            status = "seated"
        elif peak <= STANDING_LOAD:
            status = "standing"
        else:
            status = "crushed"
        multiplier = 1.0 + alpha * max(peak - 1.0, 0.0) if math.isfinite(peak) else 1.0
        extra = (passengers * 60.0 * alpha * max(peak - 1.0, 0.0)
                 if math.isfinite(peak) else 0.0)
        rows[sid] = {
            "mode": service.get("mode"),
            "passenger_hours": round(passengers, 4),
            "capacity_hours": round(capacity_hours, 4),
            "load_factor": round(load, 4) if math.isfinite(load) else None,
            "peak_load_factor": round(peak, 4) if math.isfinite(peak) else None,
            "status": status,
            "crowding_multiplier": round(multiplier, 6),
            "crowding_passenger_min": round(extra, 4),
        }
    peaks = [row["peak_load_factor"] for row in rows.values()
             if row["peak_load_factor"] is not None]
    total_passengers = sum(row["passenger_hours"] for row in rows.values())
    total_capacity = sum(row["capacity_hours"] for row in rows.values())
    return {
        "services": rows,
        "summary": {
            "services": len(rows),
            "passenger_hours": round(total_passengers, 4),
            "capacity_hours": round(total_capacity, 4),
            "mean_load_factor": (round(total_passengers / total_capacity, 4)
                                 if total_capacity > 0 else 0.0),
            "mean_peak_load_factor": (
                round(total_passengers * peak_factor / total_capacity, 4)
                if total_capacity > 0 else 0.0),
            "max_load_factor": round(max(peaks), 4) if peaks else 0.0,
            "crowding_passenger_min": round(
                sum(row["crowding_passenger_min"] for row in rows.values()), 4),
            "over_capacity": sorted(sid for sid, row in rows.items()
                                    if row["status"] == "crushed"),
            "no_capacity": sorted(sid for sid, row in rows.items()
                                  if row["status"] == "no capacity"),
        },
    }


def service_crowding(demand: DemandResult, base_model: TransportModel,
                     scheme_model: TransportModel, values: dict) -> dict:
    """Crowding cost per service at the peak: load factors and standing time.

    Passenger-hours come from the modelled daily demand split over each leg's
    boarded services; capacity-hours are ``capacity * frequency * service
    hours``.  The peak load is the daily average times ``crowding_peak_factor``,
    and the crowding penalty inflates in-vehicle time by
    ``alpha * max(peak_load - 1, 0)`` (TAG M3.4 style).  ``crowding_iterations``
    in run_model feeds the multipliers back into costs.
    """
    hours = float(values.get("service_hours_per_day", SERVICE_HOURS_PER_DAY))
    alpha = float(values.get("crowding_alpha", CROWDING_ALPHA))
    peak_factor = float(values.get("crowding_peak_factor", CROWDING_PEAK_FACTOR))
    base = _crowding_summary(
        base_model, _service_passenger_hours(demand, base_model, "T0", "p0"),
        hours, alpha, peak_factor)
    scheme = _crowding_summary(
        scheme_model, _service_passenger_hours(demand, scheme_model, "T1", "p1"),
        hours, alpha, peak_factor)
    return {
        "alpha": alpha,
        "peak_factor": peak_factor,
        "service_hours_per_day": hours,
        "unit": "passenger-hours per modelled day",
        "base": base,
        "scheme": scheme,
        "delta": {
            "passenger_hours": round(base["summary"]["passenger_hours"]
                                     - scheme["summary"]["passenger_hours"], 4),
            "crowding_passenger_min": round(base["summary"]["crowding_passenger_min"]
                                            - scheme["summary"]["crowding_passenger_min"], 4),
        },
    }


def crowding_multipliers(crowding: dict) -> dict[str, dict[str, float]]:
    """Per-variant in-vehicle-time multipliers implied by a crowding block."""
    return {variant: {sid: float(row["crowding_multiplier"])
                      for sid, row in (crowding.get(variant) or {}).get("services", {}).items()
                      if row.get("crowding_multiplier") is not None}
            for variant in ("base", "scheme")}
