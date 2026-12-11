"""Calibration, validation and benchmarking of ImperialTAG outputs.

Three families of checks:

* count / screenline validation using the GEH statistic,
* benchmarking of bus delays against the TfL forecasts used in the Monument
  Junction appraisal,
* calibration diagnostics - least-squares scale factors and volume/capacity
  screening.

Everything is pure and returns plain dicts of Python scalars, so a result can
be dropped straight into a JSON report.
"""

from __future__ import annotations

import math

import numpy as np

# TfL forecast benchmarks supplied for the Monument Junction appraisal: peak
# is +3 minutes, off-peak up to +2 minutes (the +2 is an upper bound, not a
# point target).
TFL_BUS_DELAY_FORECAST_MIN = {"peak": 3.0, "off_peak": 2.0}

# Default absolute tolerance, in minutes, on the TfL bus-delay benchmarks.
BUS_DELAY_TOLERANCE_MIN = 0.5

# DfT / TAG convention: a pair with GEH below 5 is considered a good match.
GEH_PASS_THRESHOLD = 5.0


def geh(modelled, observed) -> np.ndarray:
    """GEH statistic for modelled vs observed counts, element-wise.

    ``GEH = sqrt(2 * (m - o)**2 / (m + o))`` as used by the DfT and TAG for
    comparing modelled flows with counts on links and screenlines.  The
    convention is that GEH < 5 is a pass for every link/pair; values are
    scale-free, so large and small flows are judged alike.  A pair that is
    zero in both counts is an exact match and scores 0.

    Inputs are broadcast against each other; the result has their common
    shape.  For a single pair pass scalars and read ``float(result)``.
    """
    m, o = np.broadcast_arrays(np.asarray(modelled, dtype=float),
                              np.asarray(observed, dtype=float))
    denom = m + o
    with np.errstate(divide="ignore", invalid="ignore"):
        stat = np.sqrt(2.0 * (m - o) ** 2 / denom)
    return np.where(denom > 0, stat, 0.0)


def validate_counts(modelled, observed, labels=None, geh_pass: float = GEH_PASS_THRESHOLD) -> dict:
    """Validate modelled counts against observed counts (links or screenlines).

    The same check serves link flows and screenline totals - a screenline is
    just an aggregate pair - so no separate function is provided.

    ``labels`` names each pair (defaults to its index).  ``geh_pass`` is the
    GEH threshold; the TAG convention is 5.

    Returns a dict with:

    * ``rows`` - per pair ``label``, ``modelled``, ``observed``, ``geh``,
      ``passed``;
    * ``count``, ``count_passing``, ``share_passing``;
    * ``rmse`` and ``pct_rmse`` (RMSE as a percentage of mean observed;
      ``nan`` when the mean is zero);
    * ``mean_bias`` (modelled - observed);
    * ``slope``, ``intercept`` and ``r2`` from regressing modelled on observed;
    * ``passed`` - True only when every pair has GEH below the threshold.
    """
    m = np.asarray(modelled, dtype=float).ravel()
    o = np.asarray(observed, dtype=float).ravel()
    if m.shape != o.shape:
        raise ValueError("modelled and observed must have the same length")
    if m.size == 0:
        raise ValueError("no count pairs to validate")
    if labels is not None and len(labels) != m.size:
        raise ValueError("labels must match the number of pairs")

    stats = geh(m, o)
    passed = stats < geh_pass
    n = int(m.size)
    n_passing = int(np.count_nonzero(passed))

    residuals = m - o
    rmse = float(np.sqrt(np.mean(residuals ** 2)))
    mean_observed = float(np.mean(o))
    pct_rmse = rmse / mean_observed * 100.0 if mean_observed else math.nan
    mean_bias = float(np.mean(residuals))

    centred_o = o - mean_observed
    ss_tot = float(np.sum(centred_o ** 2))
    if ss_tot > 0:
        slope = float(np.sum(centred_o * (m - np.mean(m))) / ss_tot)
        intercept = float(np.mean(m) - slope * mean_observed)
        ss_res = float(np.sum((m - (intercept + slope * o)) ** 2))
        r2 = 1.0 - ss_res / ss_tot
    else:
        slope = 0.0
        intercept = float(np.mean(m))
        r2 = 1.0 if np.allclose(m, o) else 0.0

    rows = [
        {
            "label": labels[i] if labels is not None else i,
            "modelled": float(m[i]),
            "observed": float(o[i]),
            "geh": float(stats[i]),
            "passed": bool(passed[i]),
        }
        for i in range(n)
    ]
    return {
        "rows": rows,
        "count": n,
        "count_passing": n_passing,
        "share_passing": n_passing / n,
        "geh_pass_threshold": float(geh_pass),
        "rmse": rmse,
        "pct_rmse": pct_rmse,
        "mean_bias": mean_bias,
        "slope": slope,
        "intercept": intercept,
        "r2": r2,
        "passed": n_passing == n,
    }


def benchmark_bus_delay(modelled_min: dict, forecast_min: dict | None = None,
                        tolerance_min: float = BUS_DELAY_TOLERANCE_MIN) -> dict:
    """Benchmark modelled bus delay against the TfL Monument Junction forecasts.

    ``modelled_min`` maps period (``"peak"`` / ``"off_peak"``) to modelled
    delay in minutes.  ``forecast_min`` overrides the default
    :data:`TFL_BUS_DELAY_FORECAST_MIN` per period.

    Peak is a point forecast (+3 min) and passes when it is within
    ``tolerance_min`` of it.  Off-peak is an upper bound: it passes when
    ``0 <= modelled <= forecast + tolerance_min`` (2 + 0.5 by default).

    Returns ``{"periods": {...}, "tolerance_min": ..., "passed": ...}`` where
    each period entry has ``modelled``, ``forecast``, ``difference``
    (modelled - forecast), ``lower``/``upper`` bounds and ``passed``.  The
    overall flag is True only when at least one period was checked and all
    checked periods pass.
    """
    forecast = dict(TFL_BUS_DELAY_FORECAST_MIN)
    if forecast_min:
        forecast.update(forecast_min)

    periods: dict[str, dict] = {}
    for period in ("peak", "off_peak"):
        if period not in modelled_min:
            continue
        modelled = float(modelled_min[period])
        target = float(forecast[period])
        if period == "peak":
            lower = target - tolerance_min
            upper = target + tolerance_min
            passed = abs(modelled - target) <= tolerance_min
        else:
            lower = 0.0
            upper = target + tolerance_min
            passed = lower <= modelled <= upper
        periods[period] = {
            "modelled": modelled,
            "forecast": target,
            "difference": modelled - target,
            "lower": lower,
            "upper": upper,
            "passed": bool(passed),
        }

    return {
        "periods": periods,
        "tolerance_min": float(tolerance_min),
        "passed": bool(periods) and all(p["passed"] for p in periods.values()),
    }


def calibrate_scale_factor(modelled, observed) -> float:
    """Least-squares multiplier ``k`` such that ``k * modelled ~ observed``.

    Minimises ``sum((k*m - o)**2)``, giving ``k = sum(o*m) / sum(m**2)``.
    Returns 0.0 when the modelled values are all zero (no scale is identified).
    """
    m = np.asarray(modelled, dtype=float)
    o = np.asarray(observed, dtype=float)
    denom = float(np.sum(m * m))
    if denom <= 0:
        return 0.0
    return float(np.sum(o * m) / denom)


def capacity_ratio_check(flows, capacities) -> dict:
    """Screen links for over-capacity loading.

    Returns per link ``flow``, ``capacity``, ``vc`` and ``overloaded``
    (``vc > 1``), plus the ``overloaded`` link indices and ``share_overloaded``.
    A zero-capacity link is ``inf`` when it carries flow and 0 otherwise.
    """
    f = np.asarray(flows, dtype=float).ravel()
    c = np.asarray(capacities, dtype=float).ravel()
    if f.shape != c.shape:
        raise ValueError("flows and capacities must have the same length")

    with np.errstate(divide="ignore", invalid="ignore"):
        vc = np.where(c > 0, f / c, np.where(f > 0, np.inf, 0.0))
    rows = [
        {
            "link": i,
            "flow": float(f[i]),
            "capacity": float(c[i]),
            "vc": float(vc[i]),
            "overloaded": bool(vc[i] > 1.0),
        }
        for i in range(f.size)
    ]
    overloaded = [row["link"] for row in rows if row["overloaded"]]
    return {
        "rows": rows,
        "overloaded": overloaded,
        "share_overloaded": len(overloaded) / f.size if f.size else 0.0,
    }


def validation_report(counts: dict | None = None, bus_delay: dict | None = None,
                      capacities: dict | None = None) -> dict:
    """Combine the requested checks into one report with an overall pass flag.

    Each argument is a mapping of keyword arguments for the matching check -
    :func:`validate_counts`, :func:`benchmark_bus_delay`,
    :func:`capacity_ratio_check` - or None to skip it.  The capacity check
    counts as passed when no link is overloaded.

    The overall ``passed`` flag is True only when at least one check ran and
    every check that ran passed.
    """
    report: dict = {}
    flags: list[bool] = []
    if counts is not None:
        report["counts"] = validate_counts(**counts)
        flags.append(report["counts"]["passed"])
    if bus_delay is not None:
        report["bus_delay"] = benchmark_bus_delay(**bus_delay)
        flags.append(report["bus_delay"]["passed"])
    if capacities is not None:
        report["capacities"] = capacity_ratio_check(**capacities)
        flags.append(not report["capacities"]["overloaded"])
    report["passed"] = bool(flags) and all(flags)
    return report
