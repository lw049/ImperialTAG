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
        note="Replace with TAG Data Book marginal external costs (A5.4.x).",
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
