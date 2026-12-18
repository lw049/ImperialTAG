"""Carbon appraisal: vehicle-km -> CO2e -> TAG carbon values.

Two conventions are kept deliberately separate, because TAG uses both:

* the quantitative tables report the **change in emissions** (scheme minus
  base), so a negative number is a net carbon saving;
* the monetary carbon impact is the **present value of the benefit**, so a
  positive number is a net carbon saving.

Values are the TAG Data Book A3.4.1 series in 2023 prices (factor cost); the
1.19 indirect tax correction is not applied.  Only car tailpipe emissions
(non-traded) are counted for now.
"""

from __future__ import annotations

import numpy as np

from .params import get as parameter, to_price_base

CARBON_VALUES: dict[int, tuple[float, float, float]] = parameter("carbon.values_gbp_per_tonne")
GROWTH_PER_YEAR: float = float(parameter("carbon.growth_per_year"))
CAR_EMISSIONS_KG_PER_KM: float = float(parameter("carbon.car_emissions_kg_per_km"))
DEFLATOR_2023_TO_2026: float = float(to_price_base(1.0, 2023, 2026))
PRICE_BASE: int = 2026
SCENARIOS = ("low", "central", "high")
_INDEX = {name: i for i, name in enumerate(SCENARIOS)}


def carbon_value(year: int, scenario: str = "central") -> float:
    """TAG A3.4.1 carbon value for an emission year, GBP/tCO2e in 2023 prices."""
    try:
        index = _INDEX[scenario]
    except KeyError as exc:
        raise ValueError(f"scenario must be one of {SCENARIOS}") from exc
    year = int(year)
    if year in CARBON_VALUES:
        return float(CARBON_VALUES[year][index])
    published = sorted(CARBON_VALUES)
    if year < published[0]:
        return (float(CARBON_VALUES[published[0]][index])
                / (1.0 + GROWTH_PER_YEAR) ** (published[0] - year))
    if year > published[-1]:
        return (float(CARBON_VALUES[published[-1]][index])
                * (1.0 + GROWTH_PER_YEAR) ** (year - published[-1]))
    lower = max(y for y in published if y < year)
    upper = min(y for y in published if y > year)
    ratio = CARBON_VALUES[upper][index] / CARBON_VALUES[lower][index]
    return float(CARBON_VALUES[lower][index]) * ratio ** ((year - lower) / (upper - lower))


def emissions_tonnes(vkm_change: float) -> float:
    """CO2e tonnes for a car vehicle-km change (positive = more vehicle-km)."""
    return float(vkm_change) * CAR_EMISSIONS_KG_PER_KM / 1000.0


def carbon_price(year: int, scenario: str = "central") -> float:
    """TAG carbon value in the project's 2026 price base, GBP/tCO2e."""
    return carbon_value(year, scenario) * DEFLATOR_2023_TO_2026


def carbon_summary(vkm_saved, years, df, npv_m: float | None = None) -> dict:
    """Carbon Summary Table rows from annual saved car-km, calendar years and discount factors."""
    saved = np.asarray(vkm_saved, dtype=float)
    years = [int(y) for y in years]
    df = np.asarray(df, dtype=float)
    if not (len(saved) == len(years) == len(df)):
        raise ValueError("vkm_saved, years and df must have the same length")
    if not years:
        raise ValueError("carbon_summary needs at least one year")
    saved_tonnes = saved * CAR_EMISSIONS_KG_PER_KM / 1000.0
    change = -saved_tonnes  # TAG convention: scheme minus base
    pv = {name: float(np.sum(saved_tonnes
                             * np.array([carbon_price(y, name) for y in years]) * df))
          for name in SCENARIOS}
    periods = {"2023-27": (2023, 2027), "2028-32": (2028, 2032),
               "2033-37": (2033, 2037), "2038+": (2038, 10 ** 6)}
    by_period = {label: round(float(sum(t for t, y in zip(change, years) if lo <= y <= hi)), 4)
                 for label, (lo, hi) in periods.items()}
    total_tonnes = float(sum(change))
    pv_central_m = pv["central"] / 1e6
    wacc = (abs(pv["central"]) / abs(total_tonnes)) if total_tonnes else None
    return {
        "unit": "TAG A3 carbon appraisal (Data Book A3.4.1)",
        "enabled": True,
        "price_base": PRICE_BASE,
        "emissions_kg_per_vkm": CAR_EMISSIONS_KG_PER_KM,
        "years": {"first": years[0], "last": years[-1]},
        "net_tonnes": round(total_tonnes, 4),
        "by_period_tonnes": by_period,
        "traded_tonnes": 0.0,
        "non_traded_tonnes": round(total_tonnes, 4),
        "pv_m": {name: round(value / 1e6, 4) for name, value in pv.items()},
        "wacc_gbp_per_tonne": round(wacc, 2) if wacc is not None else None,
        "non_carbon_npv_m": (round(npv_m - pv_central_m, 4)
                             if npv_m is not None else None),
        "notes": [
            "Positive tonnes = increase in emissions (TAG table convention); "
            "positive PV = net carbon saving.",
            "Data Book A3.4.1 factor-cost values rebased from 2023 to 2026 "
            "prices with the GDP deflator; multiply by ITCF 1.19 for market prices.",
            "Car tailpipe emissions only (non-traded); bus, rail and capital carbon "
            "are not yet counted.",
        ],
    }
