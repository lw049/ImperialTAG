"""Two-level nested logit with exact log-sum welfare.

Modes are grouped into nests (by default public transport = rail/bus, active =
cycle/walk and car on its own).  The nest dissimilarity parameter ``mu`` lies in
``(0, 1]``: ``mu = 1`` collapses the model exactly to multinomial logit (MNL),
while ``mu < 1`` allows correlation between alternatives in the same nest.

Within a nest the conditional choice is::

    P(m | nest) = exp(V_m / mu) / sum_{m' in nest} exp(V_m' / mu)

and the inclusive value is the within-nest logsum::

    IV_nest = ln sum_{m in nest} exp(V_m / mu).

The marginal nest probability uses the upper-level logit::

    P(nest) = exp(mu * IV_nest) / sum_{nest'} exp(mu * IV_nest'),

so ``P(m) = P(nest) * P(m | nest)``.  The expected maximum utility is::

    L = (1 / mu) * ln sum_nest exp(mu * IV_nest)

and the exact nested log-sum compensating variation for a change from state 0
to state 1 is ``CV = (L1 - L0) / cost_coefficient`` (in GBP per traveller when
utilities are measured in GBP-scaled utils).

The classic red-bus/blue-bus example is included: MNL over-predicts the shift
from car to a bus whose service improved because it treats the two bus lines
as independent (IIA); the nested model first allocates demand between the bus
nest and car, so the two bus alternatives only compete inside their nest.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

import numpy as np

DEFAULT_NESTS: dict[str, tuple[str, ...]] = {
    "public_transport": ("rail", "bus"),
    "active": ("cycle", "walk"),
    "car": ("car",),
}


def resolve_nests(values: Mapping | None = None) -> dict[str, tuple[str, ...]]:
    """Nest tree from scenario ``values["nests"]``, falling back to DEFAULT_NESTS.

    ``values["nests"]`` is an object of nest name -> list of mode names.  A mode
    may appear in at most one nest and no nest may be empty; anything else
    raises ``ValueError`` so the scenario validator can report it.
    """
    raw = (values or {}).get("nests")
    if raw is None or raw == {}:
        return dict(DEFAULT_NESTS)
    if not isinstance(raw, Mapping):
        raise ValueError("'nests' must be an object of nest -> list of modes")
    out: dict[str, tuple[str, ...]] = {}
    seen: dict[str, str] = {}
    for nest, modes in raw.items():
        if isinstance(modes, str) or not isinstance(modes, Sequence):
            raise ValueError(f"nest {nest!r} must be a list of mode names")
        members = tuple(str(mode) for mode in modes)
        if not members:
            raise ValueError(f"nest {nest!r} is empty")
        for mode in members:
            if mode in seen:
                raise ValueError(f"mode {mode!r} appears in nests {seen[mode]!r} and {nest!r}")
            seen[mode] = str(nest)
        out[str(nest)] = members
    return out


def _check_mu(mu: float) -> float:
    mu = float(mu)
    if not 0.0 < mu <= 1.0:
        raise ValueError("mu must lie in (0, 1]")
    return mu


def _finite_utilities(utilities: Mapping[str, float]) -> dict[str, float]:
    return {str(k): float(v) for k, v in utilities.items()
            if math.isfinite(float(v))}


def _partition(utilities: Mapping[str, float],
               nests: Mapping[str, Sequence[str]]) -> dict[str, tuple[str, ...]]:
    """Nests restricted to available alternatives, with singleton nests for
    alternatives that no nest covers.  Raises on a mode appearing twice."""
    available = set(_finite_utilities(utilities))
    seen: dict[str, str] = {}
    out: dict[str, tuple[str, ...]] = {}
    for nest, modes in nests.items():
        members = tuple(m for m in modes if m in available)
        for m in members:
            if m in seen:
                raise ValueError(f"mode {m!r} appears in nests {seen[m]!r} and {nest!r}")
            seen[m] = nest
        if members:
            out[str(nest)] = members
    for mode in sorted(available - set(seen)):
        out[mode] = (mode,)
    return out


def inclusive_value(utilities: Mapping[str, float], nest: Sequence[str], mu: float) -> float:
    """IV_nest = ln sum_{m in nest} exp(V_m / mu), computed stably."""
    mu = _check_mu(mu)
    finite = _finite_utilities(utilities)
    values = [finite[m] for m in nest if m in finite]
    if not values:
        return -math.inf
    top = max(values)
    return top / mu + math.log(sum(math.exp((v - top) / mu) for v in values))


def inclusive_values(utilities: Mapping[str, float],
                     nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                     mu: float = 1.0) -> dict[str, float]:
    mu = _check_mu(mu)
    return {nest: inclusive_value(utilities, modes, mu)
            for nest, modes in _partition(utilities, nests).items()}


def nested_logit_shares(utilities: Mapping[str, float],
                        nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                        mu: float = 1.0) -> dict[str, float]:
    """Unconditional choice probabilities P(m) = P(nest) * P(m | nest)."""
    mu = _check_mu(mu)
    finite = _finite_utilities(utilities)
    partition = _partition(finite, nests)
    if not partition:
        return {}
    ivs = {nest: inclusive_value(finite, modes, mu) for nest, modes in partition.items()}
    top = max(ivs.values())
    upper = {nest: math.exp(mu * (iv - top)) for nest, iv in ivs.items()}
    upper_total = sum(upper.values())
    shares: dict[str, float] = {}
    for nest, modes in partition.items():
        p_nest = upper[nest] / upper_total
        inner_top = max(finite[m] for m in modes)
        inner = {m: math.exp((finite[m] - inner_top) / mu) for m in modes}
        inner_total = sum(inner.values())
        for m in modes:
            shares[m] = p_nest * inner[m] / inner_total
    return shares


def nested_logsum(utilities: Mapping[str, float],
                  nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                  mu: float = 1.0) -> float:
    """Expected maximum utility L = (1/mu) ln sum_nest exp(mu * IV_nest)."""
    mu = _check_mu(mu)
    ivs = inclusive_values(utilities, nests, mu)
    if not ivs:
        return -math.inf
    top = max(ivs.values())
    return (mu * top + math.log(sum(math.exp(mu * (iv - top)) for iv in ivs.values()))) / mu


def mnl_logsum(utilities: Mapping[str, float]) -> float:
    """Standard multinomial logsum ln sum_m exp(V_m)."""
    finite = _finite_utilities(utilities)
    if not finite:
        return -math.inf
    top = max(finite.values())
    return top + math.log(sum(math.exp(v - top) for v in finite.values()))


def compensating_variation(v0: Mapping[str, float], v1: Mapping[str, float],
                           nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                           mu: float = 1.0, cost_coefficient: float = 1.0) -> float:
    """Exact nested log-sum CV in GBP (or cost units) per traveller.

    ``cost_coefficient`` is the marginal utility of income (the logit lambda
    when utilities are written as ``-lambda * cost``).
    """
    if cost_coefficient <= 0:
        raise ValueError("cost_coefficient must be positive")
    return (nested_logsum(v1, nests, mu) - nested_logsum(v0, nests, mu)) / cost_coefficient


def compare_models(v0: Mapping[str, float], v1: Mapping[str, float],
                   nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                   mu: float = 0.5, cost_coefficient: float = 1.0) -> dict:
    """MNL vs nested logit: shares, logsums and CV for a before/after change."""
    mnl0 = nested_logit_shares(v0, nests, 1.0)
    mnl1 = nested_logit_shares(v1, nests, 1.0)
    nl0 = nested_logit_shares(v0, nests, mu)
    nl1 = nested_logit_shares(v1, nests, mu)
    mnl_cv = (mnl_logsum(v1) - mnl_logsum(v0)) / cost_coefficient
    nl_cv = compensating_variation(v0, v1, nests, mu, cost_coefficient)
    return {
        "mu": float(mu),
        "mnl": {"shares_base": mnl0, "shares_scheme": mnl1,
                "logsum_base": mnl_logsum(v0), "logsum_scheme": mnl_logsum(v1),
                "cv": mnl_cv},
        "nested": {"shares_base": nl0, "shares_scheme": nl1,
                   "inclusive_values_base": inclusive_values(v0, nests, mu),
                   "inclusive_values_scheme": inclusive_values(v1, nests, mu),
                   "logsum_base": nested_logsum(v0, nests, mu),
                   "logsum_scheme": nested_logsum(v1, nests, mu),
                   "cv": nl_cv},
        "cv_difference": nl_cv - mnl_cv,
        "share_difference_scheme": {m: nl1.get(m, 0.0) - mnl1.get(m, 0.0)
                                   for m in sorted(set(nl1) | set(mnl1))},
    }


def _row_logsumexp(values: np.ndarray) -> np.ndarray:
    """Row log-sum-exp; an all -inf row stays -inf."""
    values = np.asarray(values, dtype=float)
    top = values.max(axis=1)
    safe = np.where(np.isfinite(top), top, 0.0)
    with np.errstate(divide="ignore"):
        return safe + np.log(np.exp(values - safe[:, None]).sum(axis=1))


def _row_softmax(values: np.ndarray) -> np.ndarray:
    """Row softmax; an all -inf row is all zeros."""
    values = np.asarray(values, dtype=float)
    top = values.max(axis=1)
    safe = np.where(np.isfinite(top), top, 0.0)
    weights = np.exp(values - safe[:, None])
    totals = weights.sum(axis=1, keepdims=True)
    return np.divide(weights, totals, out=np.zeros_like(weights), where=totals > 0)


def _nest_blocks(modes: Sequence[str], nests: Mapping[str, Sequence[str]]) -> list[tuple]:
    """(nest name, member column indices), with a singleton for every uncovered mode."""
    index = {m: i for i, m in enumerate(modes)}
    blocks, covered = [], set()
    for nest, members in nests.items():
        columns = np.array([index[m] for m in members if m in index], dtype=int)
        if columns.size:
            blocks.append((str(nest), columns))
            covered.update(columns.tolist())
    for mode, column in index.items():
        if column not in covered:
            blocks.append((mode, np.array([column])))
    return blocks


def nested_logit_shares_matrix(utilities: np.ndarray, modes: Sequence[str],
                               nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                               mu: float = 1.0) -> np.ndarray:
    """Batched P(m) = P(nest) * P(m | nest); non-finite utility means unavailable."""
    mu = _check_mu(mu)
    u = np.asarray(utilities, dtype=float)
    u = np.where(np.isfinite(u), u, -np.inf)
    shares = np.zeros_like(u)
    blocks = _nest_blocks(modes, nests)
    if not blocks or u.shape[0] == 0:
        return shares
    iv = np.column_stack([_row_logsumexp(u[:, columns] / mu) for _, columns in blocks])
    p_nest = _row_softmax(mu * iv)
    for b, (_, columns) in enumerate(blocks):
        shares[:, columns] = _row_softmax(u[:, columns] / mu) * p_nest[:, [b]]
    return shares


def nested_logsum_matrix(utilities: np.ndarray, modes: Sequence[str],
                         nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                         mu: float = 1.0) -> np.ndarray:
    """Batched expected maximum utility L = (1/mu) ln sum_nest exp(mu * IV_nest)."""
    mu = _check_mu(mu)
    u = np.asarray(utilities, dtype=float)
    u = np.where(np.isfinite(u), u, -np.inf)
    blocks = _nest_blocks(modes, nests)
    if not blocks or u.shape[0] == 0:
        return np.full(u.shape[0], -np.inf)
    iv = np.column_stack([_row_logsumexp(u[:, columns] / mu) for _, columns in blocks])
    return _row_logsumexp(mu * iv) / mu


def compare_models_matrix(v0: np.ndarray, v1: np.ndarray, modes: Sequence[str],
                          nests: Mapping[str, Sequence[str]] = DEFAULT_NESTS,
                          mu: float = 0.5,
                          cost_coefficient: float = 1.0) -> dict:
    """Batched MNL vs nested logit: shares, logsums and CV, one row per choice."""
    mu = _check_mu(mu)
    if cost_coefficient <= 0:
        raise ValueError("cost_coefficient must be positive")
    u0 = np.where(np.isfinite(np.asarray(v0, dtype=float)), np.asarray(v0, dtype=float), -np.inf)
    u1 = np.where(np.isfinite(np.asarray(v1, dtype=float)), np.asarray(v1, dtype=float), -np.inf)
    mnl0, mnl1 = _row_softmax(u0), _row_softmax(u1)
    nl0 = nested_logit_shares_matrix(u0, modes, nests, mu)
    nl1 = nested_logit_shares_matrix(u1, modes, nests, mu)
    with np.errstate(invalid="ignore"):
        mnl_cv = (_row_logsumexp(u1) - _row_logsumexp(u0)) / cost_coefficient
        nl_cv = (nested_logsum_matrix(u1, modes, nests, mu)
                 - nested_logsum_matrix(u0, modes, nests, mu)) / cost_coefficient
    # Rows with no available alternative have -inf logsums: report zero welfare,
    # as the scalar implementation did by skipping them.
    mnl_cv = np.where(np.isfinite(mnl_cv), mnl_cv, 0.0)
    nl_cv = np.where(np.isfinite(nl_cv), nl_cv, 0.0)
    return {
        "mu": float(mu),
        "mnl": {"shares_base": mnl0, "shares_scheme": mnl1, "cv": mnl_cv},
        "nested": {"shares_base": nl0, "shares_scheme": nl1, "cv": nl_cv},
        "share_difference_scheme": nl1 - mnl1,
        "cv_difference": nl_cv - mnl_cv,
    }


def red_bus_blue_bus(mu: float = 0.5) -> dict:
    """Classic IIA demonstration: improving the blue bus.

    Before: car V=0, red bus V=-1, blue bus V=-1.
    After:  the blue bus improves to V=0.

    MNL moves demand from car *and* red bus in proportion to their current
    shares.  The nested model (bus nest, mu<1) keeps the bus nest share almost
    fixed and reallocates only inside it.
    """
    mu = _check_mu(mu)
    nests = {"bus": ("red_bus", "blue_bus"), "car": ("car",)}
    v0 = {"car": 0.0, "red_bus": -1.0, "blue_bus": -1.0}
    v1 = {"car": 0.0, "red_bus": -1.0, "blue_bus": 0.0}
    mnl = compare_models(v0, v1, nests, mu=1.0)
    nl = compare_models(v0, v1, nests, mu=mu)
    red_mnl = mnl["mnl"]["shares_scheme"]["red_bus"] - mnl["mnl"]["shares_base"]["red_bus"]
    red_nl = nl["nested"]["shares_scheme"]["red_bus"] - nl["nested"]["shares_base"]["red_bus"]
    return {
        "description": "Improving the blue bus: MNL ignores the bus-nest correlation, "
                       "nested logit does not.",
        "mu": mu,
        "mnl": {"base": mnl["mnl"]["shares_base"], "scheme": mnl["mnl"]["shares_scheme"]},
        "nested": {"base": nl["nested"]["shares_base"], "scheme": nl["nested"]["shares_scheme"]},
        "car_share_change_mnl": mnl["mnl"]["shares_scheme"]["car"] - mnl["mnl"]["shares_base"]["car"],
        "car_share_change_nested": nl["nested"]["shares_scheme"]["car"] - nl["nested"]["shares_base"]["car"],
        "red_bus_share_change_mnl": red_mnl,
        "red_bus_share_change_nested": red_nl,
        "iia_bias_pct": (abs(red_nl) / abs(red_mnl) - 1.0) * 100.0 if red_mnl else 0.0,
    }
