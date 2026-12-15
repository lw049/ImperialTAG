"""Appraisal parameters with their provenance.

Every value that comes from DfT TAG or HM Treasury guidance is registered here
once, with its source, version, effective date and price base.  Scenario
defaults in :mod:`imperialtag.config` are built from this registry, so a number
in an appraisal can always be traced back to the guidance that set it.

Values whose source says "ImperialTAG assumption" are not official: they are
the current model defaults, kept until the TAG Data Book import replaces them
(roadmap TAG-02).  Do not relabel one as official without a source.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Parameter:
    """One appraisal parameter and where its value came from."""

    key: str
    value: Any
    unit: str
    source: str
    version: str
    effective: str
    price_base: int | None = None
    note: str = ""


_REGISTRY = (
    Parameter(
        "discount.2026.schedule",
        ((30.0, 0.030), (75.0, 0.025), (125.0, 0.0225)),
        "fraction per year",
        "HM Treasury, Green Book supplementary guidance: discounting",
        "2026 revision", "2026-10-28",
        note="3.00% years 1-30, 2.50% 31-75, 2.25% 76-125; elasticity of "
             "marginal utility 1.25.",
    ),
    Parameter(
        "discount.legacy.schedule",
        ((30.0, 0.035), (math.inf, 0.030)),
        "fraction per year",
        "HM Treasury, The Green Book (2022)",
        "2022", "2022-11-01",
        note="Pre-October-2026 defaults, kept to reproduce v2.0 results.",
    ),
    Parameter(
        "discount.horizon_years",
        60,
        "years",
        "ImperialTAG appraisal convention",
        "2.1", "2026-12-15",
        note="60-year Green Book appraisal horizon.",
    ),
    Parameter(
        "appraisal.days_per_year",
        300,
        "days",
        "ImperialTAG appraisal convention",
        "2.1", "2026-12-15",
        note="Annualisation from a modelled day to a year.",
    ),
    Parameter(
        "appraisal.price_base",
        2026,
        "year",
        "ImperialTAG appraisal convention",
        "2.1", "2026-12-15",
        note="Real prices. TAG Data Book values are in 2023 prices and must be "
             "uprated before use.",
    ),
    Parameter(
        "values.vot_business_hr",
        35.0,
        "GBP per hour",
        "ImperialTAG assumption (TAG-style value of time)",
        "2.1", "2026-12-15",
        price_base=2026,
        note="Replace with TAG Data Book v2.03 (A1.3.1); uprated 1.5%/yr real.",
    ),
    Parameter(
        "values.vot_commute_hr",
        7.0,
        "GBP per hour",
        "ImperialTAG assumption (TAG-style value of time)",
        "2.1", "2026-12-15",
        price_base=2026,
        note="Replace with TAG Data Book v2.03 (A1.3.1); uprated 1.5%/yr real.",
    ),
    Parameter(
        "values.vot_leisure_hr",
        7.0,
        "GBP per hour",
        "ImperialTAG assumption (TAG-style value of time)",
        "2.1", "2026-12-15",
        price_base=2026,
        note="Replace with TAG Data Book v2.03 (A1.3.1); uprated 1.5%/yr real.",
    ),
    Parameter(
        "appraisal.externality_gbp_per_vkm",
        {"ghg": 0.045, "air_quality": 0.048, "noise": 0.014,
         "congestion": 0.30, "accidents": 0.06},
        "GBP per vehicle-km",
        "ImperialTAG assumption (indicative marginal external costs)",
        "2.1", "2026-12-15",
        price_base=2026,
        note="Replace with TAG Data Book marginal external costs (A5.4.x). The "
             "GHG entry is the fallback when carbon appraisal is disabled.",
    ),
    Parameter(
        "carbon.values_gbp_per_tonne",
        {2025: (146.77, 293.53, 440.30), 2026: (149.00, 298.00, 447.00),
         2027: (151.27, 302.54, 453.81), 2028: (153.57, 307.15, 460.72),
         2029: (155.91, 311.82, 467.74), 2030: (158.29, 316.57, 474.86),
         2031: (160.70, 321.39, 482.09), 2032: (163.14, 326.29, 489.43),
         2033: (165.63, 331.26, 496.89), 2034: (168.15, 336.30, 504.45),
         2035: (170.71, 341.42, 512.14)},
        "GBP per tonne CO2e (low, central, high)",
        "DfT TAG Data Book v2.03, Table A3.4.1",
        "2.03", "2026-05",
        price_base=2023,
        note="Factor cost. Market price = x1.19 (ITCF). Extend outside the "
             "published window at 1.5%/yr (A3.4 notes).",
    ),
    Parameter(
        "carbon.growth_per_year",
        0.015,
        "fraction per year",
        "DfT TAG Data Book v2.03, A3.4 notes",
        "2.03", "2026-05",
        note="Real growth used to extend carbon values beyond the published window.",
    ),
    Parameter(
        "carbon.car_emissions_kg_per_km",
        0.137,
        "kg CO2e per vehicle-km",
        "ImperialTAG derivation from TAG Data Book A1.3.8/A1.3.9/A3.3 "
        "(2026 fleet average at 40 km/h)",
        "2.1", "2026-12-15",
        note="Tank-to-wheel. Replace with the speed-dependent A1.3.8 curve once "
             "assignment speeds feed the appraisal.",
    ),
)

PARAMETERS: dict[str, Parameter] = {p.key: p for p in _REGISTRY}

# Named discount vintages: ordered (until_year, annual rate) segments.
DISCOUNT_VINTAGES: dict[str, tuple[tuple[float, float], ...]] = {
    "2026": PARAMETERS["discount.2026.schedule"].value,
    "legacy": PARAMETERS["discount.legacy.schedule"].value,
}


def get(key: str) -> Any:
    """Current value of a registered parameter."""
    try:
        return PARAMETERS[key].value
    except KeyError as exc:
        raise KeyError(f"unknown parameter '{key}'") from exc


def describe(key: str) -> dict:
    """Provenance record for one parameter (JSON-serialisable values)."""
    p = PARAMETERS[key]
    return {"key": p.key, "value": p.value, "unit": p.unit, "source": p.source,
            "version": p.version, "effective": p.effective,
            "price_base": p.price_base, "note": p.note}


def provenance(prefix: str = "") -> list[dict]:
    """Provenance records for every registered parameter, optionally by prefix."""
    return [describe(key) for key in PARAMETERS if key.startswith(prefix)]
