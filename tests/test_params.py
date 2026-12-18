"""The parameter registry: provenance completeness and the price/uprating rules."""

import pytest

from imperialtag import config, params


def _leaves(node, block, prefix=""):
    # A registered parameter may itself hold a dict (e.g. the externality
    # bundle): that whole node is the default, so do not descend into it.
    if prefix and f"{block}.defaults.{prefix[:-1]}" in params.PARAMETERS:
        yield prefix[:-1], node
        return
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaves(value, block, f"{prefix}{key}.")
    else:
        yield prefix[:-1], node


@pytest.mark.parametrize("block", ["values", "appraisal"])
def test_every_default_is_registered(block):
    for path, value in _leaves(config.DEFAULT_ASSUMPTIONS[block], block):
        key = f"{block}.defaults.{path}"
        assert key in params.PARAMETERS, f"{key} is a bare literal"
        entry = params.PARAMETERS[key]
        assert entry.value == value
        assert entry.unit and entry.source and entry.version and entry.effective


def test_provenance_records_are_complete():
    records = params.provenance()
    assert len(records) == len(params.PARAMETERS)
    for record in records:
        assert record["source"] and record["version"] and record["effective"]
        assert record["unit"]


def test_price_base_conversion():
    deflator = 110.10752684186977 / 100.0
    assert params.to_price_base(1.0, 2023, 2026) == pytest.approx(deflator)
    assert params.to_price_base(100.0, 2023, 2023) == pytest.approx(100.0)
    assert params.to_price_base(deflator, 2026, 2023) == pytest.approx(1.0)
    assert params.to_price_base({"ghg": 2.0}, 2023, 2026)["ghg"] == pytest.approx(
        2.0 * deflator)
    assert params.to_price_base([1.0], 2023, 2026)[0] == pytest.approx(deflator)
    with pytest.raises(KeyError, match="known years"):
        params.to_price_base(1.0, 1999, 2026)


def test_vot_uprating():
    assert params.vot_uprating(2026) == pytest.approx(1.0)
    assert params.vot_uprating(2031) == pytest.approx(1.015 ** 5)
    assert params.vot_uprating(2020) == pytest.approx(1.0)  # no negative growth
    assert params.vot_uprating(2031, start_year=2023) == pytest.approx(1.015 ** 8)


def test_deflator_series_is_monotonic():
    series = params.get("appraisal.gdp_deflator_series")
    years = sorted(series)
    assert years == list(range(min(years), max(years) + 1))
    assert all(b > a for a, b in zip(series.values(), list(series.values())[1:]))
