"""Small-thick + large-thin data fusion and privacy-preserving enrichment.

The Urban Systems Lab framework fuses two data regimes:

* **Small but thick** - a household survey with rich semantic attributes
  (income, car ownership, ITINERANT task-genome remote-work propensity) but
  few observations.
* **Large but thin** - an aggregate origin-destination or mobile-network flow
  matrix with full coverage but almost no attributes.

The fusion is a constrained iterative proportional fitting (IPF): thick-sample
attribute seeds are balanced to the thin matrix's row and column marginals, so
the enriched matrix keeps every thin total while cells move towards the
survey's semantics.  A privacy simulator then reports cell-level k-anonymity
and re-identification risk across spatial and temporal aggregation levels, so
an analyst can justify how far the data can be disaggregated before disclosure
control fails.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .distribution import furness

DEFAULT_ATTRIBUTES = ("income_index", "car_ownership", "remote_work_propensity")


@dataclass
class FusionResult:
    matrix: np.ndarray
    attribute_layers: dict[str, np.ndarray] = field(default_factory=dict)
    attribute_means: dict[str, np.ndarray] = field(default_factory=dict)
    iterations: int = 0
    max_error: float = 0.0
    thin_total: float = 0.0
    fused_total: float = 0.0


def _ids_from_records(records: list[dict], key: str) -> list[str]:
    return sorted({str(r[key]) for r in records if r.get(key) is not None})


def fuse_thick_thin(thin: np.ndarray, thick: list[dict], row_field: str = "origin",
                    col_field: str = "destination", weight_field: str = "weight",
                    attributes: tuple[str, ...] = DEFAULT_ATTRIBUTES,
                    row_ids: list[str] | None = None, col_ids: list[str] | None = None,
                    alpha: float = 0.5, tol: float = 1e-10,
                    max_iter: int = 2000) -> FusionResult:
    """Fuse a thick survey sample into a thin OD matrix via constrained IPF.

    ``alpha`` in [0, 1] controls how much the thick semantics move the seed;
    the final matrix is always balanced back to the thin marginals, so
    ``fused_total == thin_total`` exactly.
    """
    thin = np.asarray(thin, dtype=float)
    if thin.ndim != 2 or thin.size == 0:
        raise ValueError("thin must be a non-empty 2-D flow matrix")
    if np.any(thin < 0):
        raise ValueError("thin flows must be non-negative")
    if thin.sum() <= 0:
        raise ValueError("thin matrix must have positive total")
    if not 0.0 <= float(alpha) <= 1.0:
        raise ValueError("alpha must lie in [0, 1]")
    row_ids = list(row_ids) if row_ids is not None else _ids_from_records(thick, row_field)
    col_ids = list(col_ids) if col_ids is not None else _ids_from_records(thick, col_field)
    if len(row_ids) != thin.shape[0] or len(col_ids) != thin.shape[1]:
        raise ValueError("row_ids/col_ids must match the thin matrix shape")
    row_index = {str(v): i for i, v in enumerate(row_ids)}
    col_index = {str(v): i for i, v in enumerate(col_ids)}

    thick_od = np.zeros_like(thin)
    seeds = {attr: np.zeros_like(thin) for attr in attributes}
    for rec in thick:
        try:
            i = row_index[str(rec[row_field])]
            j = col_index[str(rec[col_field])]
            w = float(rec.get(weight_field, 1.0))
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(w) or w <= 0:
            continue
        thick_od[i, j] += w
        for attr in attributes:
            value = rec.get(attr)
            if value is None:
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(value):
                seeds[attr][i, j] += w * value

    rows = thin.sum(axis=1)
    cols = thin.sum(axis=0)
    # IPF error is in flow units: scale the tolerance to the matrix total.
    tol = float(tol) * max(float(thin.sum()), 1.0)
    floor = 1e-12 * thin + 1e-15
    thick_frac = thick_od / thick_od.sum() if thick_od.sum() > 0 else np.zeros_like(thin)
    thin_frac = thin / thin.sum()
    seed = thin_frac ** (1.0 - float(alpha)) * (thick_frac + thin_frac * 1e-6) ** float(alpha)
    seed = seed + floor
    balanced = furness(seed, rows, cols, tol=tol, max_iter=max_iter)

    layers: dict[str, np.ndarray] = {}
    means: dict[str, np.ndarray] = {}
    iterations = balanced.iterations
    max_error = balanced.max_error
    for attr in attributes:
        attr_seed = seeds[attr] + floor
        try:
            # Diagnostic attribute means: cap the iterations, these layers do not
            # converge to the IPF tolerance and their exact values are not used.
            layer = furness(attr_seed, rows, cols, tol=tol,
                            max_iter=min(int(max_iter), 100))
        except ValueError:
            continue
        layers[attr] = layer.matrix
        floor = 1e-9 * float(balanced.matrix.max()) if balanced.matrix.size else 0.0
        with np.errstate(divide="ignore", invalid="ignore"):
            # Ratios of two tiny IPF residuals in an empty cell are arbitrary.
            means[attr] = np.where(balanced.matrix > floor,
                                   layer.matrix / np.maximum(balanced.matrix, floor), 0.0)
        iterations = max(iterations, layer.iterations)
        max_error = max(max_error, layer.max_error)

    return FusionResult(matrix=balanced.matrix, attribute_layers=layers,
                        attribute_means=means, iterations=iterations,
                        max_error=max_error, thin_total=float(thin.sum()),
                        fused_total=float(balanced.matrix.sum()))


def k_anonymity(counts, threshold: int = 5) -> dict:
    """Cell-level disclosure statistics for a set of equivalence-class counts."""
    if isinstance(counts, dict):
        arr = np.array([float(v) for v in counts.values()], dtype=float)
    else:
        arr = np.asarray(counts, dtype=float).ravel()
    arr = arr[np.isfinite(arr) & (arr > 0)]
    if arr.size == 0:
        return {"cells": 0, "min_k": 0, "median_k": 0.0, "max_k": 0,
                "below_threshold": 0, "share_cells_below": 0.0,
                "share_records_below": 0.0, "reid_risk_mean": 0.0,
                "reid_risk_max": 0.0, "utility_retained": 0.0}
    total = float(arr.sum())
    below = arr[arr < threshold]
    return {
        "cells": int(arr.size),
        "min_k": int(arr.min()),
        "median_k": round(float(np.median(arr)), 2),
        "max_k": int(arr.max()),
        "below_threshold": int(below.size),
        "share_cells_below": round(float(below.size / arr.size), 4),
        "share_records_below": round(float(below.sum() / total), 4),
        "reid_risk_mean": round(float(np.mean(1.0 / arr)), 4),
        "reid_risk_max": round(float(1.0 / arr.min()), 4),
        "utility_retained": round(float(1.0 - below.sum() / total), 4),
    }


def privacy_tradeoff(records: list[dict],
                     spatial_levels: dict[str, list[str]] | None = None,
                     temporal_levels: dict[str, list[str]] | None = None,
                     threshold: int = 5) -> list[dict]:
    """k-anonymity and re-identification risk for every aggregation level pair.

    Each record is a microdata row; ``spatial_levels`` maps a label to the
    quasi-identifier fields used at that level (e.g. ``{"Zone": ["zone"],
    "Borough": ["borough"]}``) and likewise for time.  Coarser keys merge
    records into larger equivalence classes, raising ``min_k``.
    """
    spatial_levels = spatial_levels or {"All space": []}
    temporal_levels = temporal_levels or {"All time": []}
    rows: list[dict] = []
    for spatial_label, spatial_fields in spatial_levels.items():
        for temporal_label, temporal_fields in temporal_levels.items():
            fields = list(spatial_fields) + list(temporal_fields)
            counts: dict[tuple, int] = {}
            for rec in records:
                key = tuple(rec.get(field) for field in fields)
                counts[key] = counts.get(key, 0) + 1
            stats = k_anonymity(counts, threshold=threshold)
            rows.append({"spatial": spatial_label, "temporal": temporal_label,
                         "fields": fields, "threshold": int(threshold), **stats})
    return rows
