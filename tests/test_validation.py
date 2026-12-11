import math

import numpy as np
import pytest

from imperialtag.validation import (BUS_DELAY_TOLERANCE_MIN, TFL_BUS_DELAY_FORECAST_MIN,
                                    benchmark_bus_delay, calibrate_scale_factor,
                                    capacity_ratio_check, geh, validate_counts,
                                    validation_report)


def test_geh_formula_known_pairs():
    # GEH = sqrt(2 * (m - o)^2 / (m + o)).
    assert geh(100, 110) == pytest.approx(math.sqrt(2 * 100 / 210))
    assert float(geh(100, 110)) < 5.0          # ~0.98: a good match
    assert float(geh(100, 300)) == pytest.approx(math.sqrt(200))
    assert float(geh(100, 300)) > 5.0          # clearly a bad match


def test_geh_is_vectorised_and_handles_zero_pairs():
    stats = geh([100, 100, 0], [110, 300, 0])
    assert stats.shape == (3,)
    assert stats[0] == pytest.approx(math.sqrt(2 * 100 / 210))
    assert stats[1] == pytest.approx(math.sqrt(200))
    assert stats[2] == 0.0                     # 0 vs 0 is an exact match


def test_validate_counts_perfect_match():
    observed = [100.0, 200.0, 300.0]
    result = validate_counts(observed, observed)
    assert result["passed"] is True
    assert result["share_passing"] == 1.0
    assert result["rmse"] == pytest.approx(0.0)
    assert result["slope"] == pytest.approx(1.0)
    assert result["intercept"] == pytest.approx(0.0)
    assert result["r2"] == pytest.approx(1.0)
    assert all(row["geh"] == pytest.approx(0.0) for row in result["rows"])


def test_validate_counts_failing_and_labelled():
    result = validate_counts([300, 300], [100, 100], labels=["A", "B"])
    assert result["passed"] is False
    assert result["count"] == 2
    assert result["count_passing"] == 0
    assert result["share_passing"] == 0.0
    assert result["rows"][0]["label"] == "A"
    assert all(not row["passed"] for row in result["rows"])
    assert result["mean_bias"] == pytest.approx(200.0)


def test_validate_counts_pct_rmse_scales_with_mean():
    observed = np.array([100.0, 200.0, 300.0])
    modelled = observed + 10.0
    base = validate_counts(modelled, observed)
    doubled = validate_counts(2 * observed + 10.0, 2 * observed)
    assert base["rmse"] == pytest.approx(10.0)
    assert doubled["rmse"] == pytest.approx(10.0)
    # Same absolute error, twice the mean observed -> half the %RMSE.
    assert base["pct_rmse"] == pytest.approx(5.0)
    assert doubled["pct_rmse"] == pytest.approx(2.5)


def test_calibrate_scale_factor_recovers_multiplier():
    modelled = np.array([10.0, 20.0, 40.0, 80.0])
    assert calibrate_scale_factor(modelled, 3.0 * modelled) == pytest.approx(3.0)
    assert calibrate_scale_factor([0.0, 0.0], [1.0, 2.0]) == 0.0  # guarded


def test_bus_delay_benchmark_constants():
    assert TFL_BUS_DELAY_FORECAST_MIN == {"peak": 3.0, "off_peak": 2.0}
    assert BUS_DELAY_TOLERANCE_MIN == 0.5


def test_bus_delay_peak_point_forecast():
    assert benchmark_bus_delay({"peak": 3.0})["passed"] is True
    assert benchmark_bus_delay({"peak": 2.5})["passed"] is True
    assert benchmark_bus_delay({"peak": 4.0})["passed"] is False
    entry = benchmark_bus_delay({"peak": 4.0})["periods"]["peak"]
    assert entry["forecast"] == pytest.approx(3.0)
    assert entry["difference"] == pytest.approx(1.0)


def test_bus_delay_off_peak_upper_bound():
    passing = benchmark_bus_delay({"off_peak": 2.5}, tolerance_min=0.5)
    assert passing["passed"] is True
    entry = passing["periods"]["off_peak"]
    assert entry["lower"] == 0.0
    assert entry["upper"] == pytest.approx(2.5)
    assert benchmark_bus_delay({"off_peak": 3.5}, tolerance_min=0.5)["passed"] is False
    assert benchmark_bus_delay({"off_peak": -0.1})["passed"] is False


def test_capacity_ratio_check_flags_overload():
    result = capacity_ratio_check([120, 80], [100, 100])
    assert [row["vc"] for row in result["rows"]] == pytest.approx([1.2, 0.8])
    assert result["overloaded"] == [0]
    assert result["share_overloaded"] == pytest.approx(0.5)
    assert capacity_ratio_check([0, 50], [0, 100])["rows"][0]["vc"] == 0.0


def test_validation_report_overall_flag():
    good = validation_report(
        counts={"modelled": [100, 200], "observed": [101, 198]},
        bus_delay={"modelled_min": {"peak": 3.0, "off_peak": 2.0}},
        capacities={"flows": [50, 60], "capacities": [100, 100]},
    )
    assert good["passed"] is True
    assert set(good) == {"counts", "bus_delay", "capacities", "passed"}

    bad = validation_report(
        counts={"modelled": [100, 200], "observed": [101, 198]},
        capacities={"flows": [150], "capacities": [100]},
    )
    assert bad["passed"] is False

    assert validation_report()["passed"] is False
