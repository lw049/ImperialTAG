import math

import pytest

from imperialtag import cba, vfm

VALUES = [0, 0.99, 1.0, 1.49, 1.5, 1.99, 2.0, 2.49, 2.5, 4.0, 4.01,
          math.inf, None, math.nan]

LEGACY_EXPECTED = {
    0: "Poor", 0.99: "Poor", 1.0: "Low", 1.49: "Low", 1.5: "Medium",
    1.99: "Medium", 2.0: "High", 2.49: "High", 2.5: "Very High",
    4.0: "Very High", 4.01: "Very High", math.inf: "Very High",
    None: "Poor", math.nan: "Poor",
}

# Lower-inclusive at 1, 1.5 and 2 (matching legacy); Very Poor <= 0 and
# High <= 4, per DfT's "Very High: greater than 4".
BANDS_2024_EXPECTED = {
    0: "Very Poor", 0.99: "Poor", 1.0: "Low", 1.49: "Low", 1.5: "Medium",
    1.99: "Medium", 2.0: "High", 2.49: "High", 2.5: "High",
    4.0: "High", 4.01: "Very High", math.inf: "Very High",
    None: "Very Poor", math.nan: "Very Poor",
}


@pytest.mark.parametrize("value", VALUES, ids=repr)
def test_legacy_bands(value):
    assert vfm.vfm_rating(value) == LEGACY_EXPECTED[value]


@pytest.mark.parametrize("value", VALUES, ids=repr)
def test_2024_bands(value):
    assert vfm.vfm_rating(value, framework="2024") == BANDS_2024_EXPECTED[value]


@pytest.mark.parametrize("value", VALUES, ids=repr)
def test_legacy_parity_with_cba(value):
    assert vfm.vfm_rating(value) == cba.vfm_rating(value)


def test_unknown_framework_raises():
    with pytest.raises(ValueError):
        vfm.vfm_rating(1.2, framework="bogus")


def test_summary_prefers_indicative():
    out = vfm.vfm_summary(1.2, adjusted_bcr=2.2, indicative_bcr=3.0)
    assert out["level_used"] == "indicative"
    assert out["presentation"]["single_bcr"] == 3.0
    assert out["category"] == vfm.vfm_rating(3.0, framework="2024")


def test_summary_falls_back_to_adjusted():
    out = vfm.vfm_summary(1.2, adjusted_bcr=2.2)
    assert out["level_used"] == "adjusted"
    assert out["presentation"]["single_bcr"] == 2.2
    assert out["category"] == vfm.vfm_rating(2.2, framework="2024")


def test_summary_falls_back_to_initial():
    out = vfm.vfm_summary(0.8)
    assert out["level_used"] == "initial"
    assert out["presentation"]["single_bcr"] == 0.8
    assert out["category"] == vfm.vfm_rating(0.8, framework="2024")


def test_summary_shape_and_note():
    out = vfm.vfm_summary(1.0, indicative_bcr=2.0)
    assert set(out) == {"framework", "initial_bcr", "adjusted_bcr",
                        "indicative_bcr", "level_used", "category", "presentation"}
    note = out["presentation"]["note"]
    assert "indicative" in note
    assert "non-monetised" in note
