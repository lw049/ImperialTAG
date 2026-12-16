"""Random-coefficient (mixed) logit with simulated Halton draws.

Each alternative ``i`` has a cost ``c_i`` and a cost coefficient
``beta_i ~ Normal(1, sigma_i)``.  For draw ``r`` the utility is
``V_ir = -lam * beta_ir * c_i``, the choice probability is the MNL share
within that draw, and the simulated share is the mean over draws.

Draws are scrambled Halton points mapped through the normal inverse CDF, so
results are deterministic for a given ``(draws, dims, seed)`` and repeated
scenarios reuse a cached draw matrix.  The compensating variation averages
the per-draw logsum difference (common random numbers) and reports its
standard error, which is the simulation error of the welfare estimate.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from functools import lru_cache
from statistics import NormalDist

import numpy as np

_NORMAL = NormalDist()
_EPS = 1e-12


def _primes(n: int) -> list[int]:
    """First n primes, used as Halton bases."""
    primes: list[int] = []
    candidate = 2
    while len(primes) < n:
        if all(candidate % p for p in primes if p * p <= candidate):
            primes.append(candidate)
        candidate += 1
    return primes


def _halton_column(n_draws: int, base: int, perm: np.ndarray) -> np.ndarray:
    """Radical-inverse Halton column in one base with permuted digits."""
    column = np.empty(n_draws)
    for i in range(1, n_draws + 1):
        index, fraction, value = i, 1.0 / base, 0.0
        while index:
            index, digit = divmod(index, base)
            value += perm[digit] * fraction
            fraction /= base
        column[i - 1] = value
    return column


def halton_draws(n_draws: int, n_dims: int, seed: int = 0) -> np.ndarray:
    """Scrambled Halton points of shape (n_draws, n_dims), values in (0, 1)."""
    if n_draws < 1 or n_dims < 1:
        raise ValueError("n_draws and n_dims must be positive")
    rng = np.random.default_rng(seed)
    columns = [_halton_column(n_draws, base, rng.permutation(base))
               for base in _primes(n_dims)]
    return np.clip(np.column_stack(columns), _EPS, 1.0 - _EPS)


@lru_cache(maxsize=128)
def _normal_matrix(n_draws: int, n_dims: int, seed: int) -> np.ndarray:
    halton = halton_draws(n_draws, n_dims, seed)
    inv_cdf = _NORMAL.inv_cdf
    return np.array([[inv_cdf(float(u)) for u in row] for row in halton])


def normal_draws(n_draws: int, n_dims: int, seed: int = 0) -> np.ndarray:
    """Standard normal draws from the inverse CDF of scrambled Halton points."""
    return _normal_matrix(n_draws, n_dims, seed).copy()


def _check_lam(lam: float) -> float:
    lam = float(lam)
    if lam <= 0.0:
        raise ValueError("lam must be positive")
    return lam


def _coefficient_matrix(alternatives: list[str], sigma: Mapping[str, float],
                        draws: int, seed: int) -> np.ndarray:
    """Cost coefficients beta_ir = 1 + sigma_i * z_ir, shape (draws, alts)."""
    if draws < 2:
        raise ValueError("draws must be at least 2")
    sds = np.array([float(sigma.get(a, 0.0)) for a in alternatives])
    if (sds < 0.0).any():
        raise ValueError("sigma must be non-negative")
    return 1.0 + normal_draws(draws, len(alternatives), seed) * sds


def _softmax(utilities: np.ndarray) -> np.ndarray:
    """Row-wise softmax of a (draws, alternatives) utility matrix."""
    utilities = np.where(np.isfinite(np.asarray(utilities, dtype=float)),
                         np.asarray(utilities, dtype=float), -np.inf)
    top = utilities.max(axis=1, keepdims=True)
    safe = np.where(np.isfinite(top), top, 0.0)
    weights = np.exp(utilities - safe)
    totals = weights.sum(axis=1, keepdims=True)
    return np.divide(weights, totals, out=np.zeros_like(weights), where=totals > 0)


def mixed_logit_shares(costs: Mapping[str, float], sigma: Mapping[str, float],
                       draws: int = 256, seed: int = 0,
                       lam: float = 1.0) -> dict:
    """Simulated mixed-logit shares and their standard errors."""
    lam = _check_lam(lam)
    alternatives = sorted(costs)
    if not alternatives:
        return {"shares": {}, "draws": int(draws), "seed": int(seed),
                "simulation_error": {}}
    beta = _coefficient_matrix(alternatives, sigma, draws, seed)
    cost = np.array([float(costs[a]) for a in alternatives])
    shares_per_draw = _softmax(-lam * beta * cost)
    mean = shares_per_draw.mean(axis=0)
    error = shares_per_draw.std(axis=0, ddof=1) / math.sqrt(draws)
    return {"shares": dict(zip(alternatives, map(float, mean))),
            "draws": int(draws), "seed": int(seed),
            "simulation_error": dict(zip(alternatives, map(float, error)))}


def _logsum(utilities: np.ndarray) -> np.ndarray:
    """Row-wise log-sum-exp of a (draws, alternatives) utility matrix."""
    top = utilities.max(axis=1, keepdims=True)
    return (top + np.log(np.exp(utilities - top).sum(axis=1, keepdims=True))).ravel()


def mixed_logit_cv(cost0: Mapping[str, float], cost1: Mapping[str, float],
                   sigma: Mapping[str, float], draws: int = 256, seed: int = 0,
                   lam: float = 1.0) -> dict:
    """Simulated compensating variation from cost0 to cost1, with its SE."""
    lam = _check_lam(lam)
    if set(cost0) != set(cost1):
        raise ValueError("cost0 and cost1 must cover the same alternatives")
    alternatives = sorted(cost0)
    if not alternatives:
        return {"cv": 0.0, "se": 0.0, "draws": int(draws), "seed": int(seed)}
    beta = _coefficient_matrix(alternatives, sigma, draws, seed)
    base = np.array([float(cost0[a]) for a in alternatives])
    scheme = np.array([float(cost1[a]) for a in alternatives])
    cv_per_draw = (_logsum(-lam * beta * scheme) - _logsum(-lam * beta * base)) / lam
    return {"cv": float(cv_per_draw.mean()),
            "se": float(cv_per_draw.std(ddof=1) / math.sqrt(draws)),
            "draws": int(draws), "seed": int(seed)}


def _mnl_shares(costs: Mapping[str, float], lam: float) -> dict[str, float]:
    """Deterministic multinomial logit shares of -lam * cost."""
    if not costs:
        return {}
    utilities = {a: -lam * float(c) for a, c in costs.items()}
    top = max(utilities.values())
    weights = {a: math.exp(u - top) for a, u in utilities.items()}
    total = sum(weights.values())
    return {a: w / total for a, w in weights.items()}


def _mnl_logsum(costs: Mapping[str, float], lam: float) -> float:
    """ln sum_a exp(-lam * cost_a), stable for large costs."""
    if not costs:
        return -math.inf
    values = [-lam * float(c) for c in costs.values()]
    top = max(values)
    return top + math.log(sum(math.exp(v - top) for v in values))


def compare_with_mnl(cost0: Mapping[str, float], cost1: Mapping[str, float],
                     sigma: Mapping[str, float], draws: int = 256, seed: int = 0,
                     lam: float = 1.0) -> dict:
    """MNL versus mixed-logit shares and CV for a before/after cost change."""
    lam = _check_lam(lam)
    if set(cost0) != set(cost1):
        raise ValueError("cost0 and cost1 must cover the same alternatives")
    mnl0, mnl1 = _mnl_shares(cost0, lam), _mnl_shares(cost1, lam)
    mnl_cv = (_mnl_logsum(cost1, lam) - _mnl_logsum(cost0, lam)) / lam
    mixed0 = mixed_logit_shares(cost0, sigma, draws, seed, lam)
    mixed1 = mixed_logit_shares(cost1, sigma, draws, seed, lam)
    mixed_cv = mixed_logit_cv(cost0, cost1, sigma, draws, seed, lam)
    alternatives = sorted(set(mnl1) | set(mixed1["shares"]))
    return {
        "draws": int(draws), "seed": int(seed),
        "mnl": {"shares_base": mnl0, "shares_scheme": mnl1, "cv": mnl_cv},
        "mixed": {"shares_base": mixed0["shares"],
                  "shares_scheme": mixed1["shares"],
                  "simulation_error_base": mixed0["simulation_error"],
                  "simulation_error_scheme": mixed1["simulation_error"],
                  "cv": mixed_cv["cv"], "cv_se": mixed_cv["se"]},
        "share_difference_scheme": {a: mixed1["shares"].get(a, 0.0) - mnl1.get(a, 0.0)
                                   for a in alternatives},
        "cv_difference": mixed_cv["cv"] - mnl_cv,
    }
