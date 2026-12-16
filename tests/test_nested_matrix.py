"""The batched nested-logit maths must match the scalar implementation."""

import numpy as np
import pytest

from imperialtag.nested_logit import (DEFAULT_NESTS, compare_models,
                                     compare_models_matrix,
                                     nested_logit_shares_matrix)

MODES = ["rail", "bus", "car", "cycle", "walk"]


def _random_cells(seed: int = 7, rows: int = 40) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    v0 = rng.normal(scale=2.0, size=(rows, len(MODES)))
    v1 = v0 + rng.normal(scale=1.0, size=v0.shape)
    v0[rng.random(v0.shape) < 0.2] = -np.inf
    v1[rng.random(v1.shape) < 0.2] = -np.inf
    return v0, v1


@pytest.mark.parametrize("mu", [1.0, 0.8, 0.5])
def test_matrix_matches_scalar_compare(mu):
    v0, v1 = _random_cells()
    out = compare_models_matrix(v0, v1, MODES, DEFAULT_NESTS, mu, cost_coefficient=0.08)
    for row in range(v0.shape[0]):
        a = {m: v0[row, k] for k, m in enumerate(MODES) if np.isfinite(v0[row, k])}
        b = {m: v1[row, k] for k, m in enumerate(MODES) if np.isfinite(v1[row, k])}
        if not a or not b:
            continue
        scalar = compare_models(a, b, DEFAULT_NESTS, mu, 0.08)
        for key in ("shares_base", "shares_scheme"):
            for k, mode in enumerate(MODES):
                assert out["mnl"][key][row, k] == pytest.approx(
                    scalar["mnl"][key].get(mode, 0.0), abs=1e-12)
                assert out["nested"][key][row, k] == pytest.approx(
                    scalar["nested"][key].get(mode, 0.0), abs=1e-12)
        assert out["mnl"]["cv"][row] == pytest.approx(scalar["mnl"]["cv"], rel=1e-12)
        assert out["nested"]["cv"][row] == pytest.approx(scalar["nested"]["cv"], rel=1e-12)


def test_matrix_shares_sum_to_one_and_respect_availability():
    v0, _ = _random_cells()
    shares = nested_logit_shares_matrix(v0, MODES, DEFAULT_NESTS, 0.5)
    assert np.allclose(shares.sum(axis=1), 1.0)
    assert np.all(shares[~np.isfinite(v0)] == 0.0)
