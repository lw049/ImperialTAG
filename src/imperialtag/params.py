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

import copy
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


_OFFICIAL_REGISTRY = (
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
        "appraisal.defaults.days_per_year",
        300,
        "days",
        "ImperialTAG appraisal convention",
        "2.1", "2026-12-15",
        note="Annualisation from a modelled day to a year.",
    ),
    Parameter(
        "appraisal.defaults.price_base",
        2026,
        "year",
        "ImperialTAG appraisal convention",
        "2.1", "2026-12-15",
        note="Real prices. TAG Data Book values are in 2023 prices and are uprated "
             "with the GDP deflator before use.",
    ),
    Parameter(
        "appraisal.gdp_deflator_series",
        {2023: 100.0, 2024: 103.8953, 2025: 107.7551, 2026: 110.10752684186977},
        "index (2023 = 100)",
        "DfT TAG Data Book v2.03, Annual Parameters, column D",
        "2.03", "2026-05",
        price_base=2023,
        note="Real-price conversion for every TAG value: value_to = value_from * "
             "deflator[to] / deflator[from]. 2026 from the OBR March 2026 EFO; "
             "use the GDP deflator, not CPI or RPI (TAG A1.1 s2.6).",
    ),
    Parameter(
        "values.vot_growth_per_year",
        0.015,
        "fraction per year",
        "DfT TAG A1.3 s4.5.1; TAG Data Book v2.03 A1.3.1 note F18 and "
        "Annual Parameters E30-E32",
        "2.03", "2026-05",
        note="Real-terms uprating of values of time from the appraisal year "
             "onwards: VoT(Y) = VoT x 1.015^(Y - appraisal year). Applied to the "
             "user-benefit stream when appraisal.vot_uprating is on.",
    ),
    Parameter(
        "appraisal.defaults.optimism_bias_pct",
        40.0,
        "percent",
        "ImperialTAG convention (flat default)",
        "2.1", "2026-12-15",
        note="Flat placeholder. The scheme-specific TAG A1.2 Table 7 uplifts are "
             "registered at appraisal.optimism_bias_uplift_pct and checked "
             "informationally by cba.optimism_bias_check.",
    ),
    Parameter(
        "appraisal.optimism_bias_uplift_pct",
        {"roads": {"sobc": 46, "obc": 23, "fbc": 20},
         "rail": {"sobc": 56, "obc": 33, "fbc": 30},
         "fixed_link": {"sobc": 55, "obc": 32, "fbc": 28},
         "buildings": {"sobc": 70, "obc": 48, "fbc": 44},
         "it": {"sobc": 69, "obc": 50, "fbc": 42},
         "land": {"sobc": 33, "obc": 14, "fbc": 0},
         "rolling_stock": {"sobc": 61, "obc": 38, "fbc": 35}},
        "percent uplift to capital cost",
        "DfT TAG A1.2, Cost estimation",
        "May 2025", "2025-05",
        note="Table 7 optimism-bias uplifts by scheme type and business-case "
             "stage (SOBC/OBC/FBC), applied to the capital cost estimate.",
    ),
    Parameter(
        "values.defaults.vot_business_hr",
        33.07,
        "GBP per hour",
        "DfT TAG Data Book v2.03, A1.3.1 (working-person average, market price)",
        "2.03", "2026-05",
        price_base=2026,
        note="Published 30.03 in 2023 prices, uprated x1.101075 (GDP deflator). "
             "Mode-specific 2023 values: car 27.57, rail 45.48, bus/Underground 15.62.",
    ),
    Parameter(
        "values.defaults.vot_commute_hr",
        17.08,
        "GBP per hour",
        "DfT TAG Data Book v2.03, A1.3.1 (commuting, perceived cost)",
        "2.03", "2026-05",
        price_base=2026,
        note="Published 15.51 in 2023 prices, uprated x1.101075 (GDP deflator).",
    ),
    Parameter(
        "values.defaults.vot_leisure_hr",
        7.80,
        "GBP per hour",
        "DfT TAG Data Book v2.03, A1.3.1 (other, perceived cost)",
        "2.03", "2026-05",
        price_base=2026,
        note="Published 7.08 in 2023 prices, uprated x1.101075 (GDP deflator).",
    ),
    Parameter(
        "appraisal.defaults.externality_gbp_per_vkm",
        {"ghg": 0.045, "air_quality": 0.00304, "noise": 0.00201,
         "congestion": 0.2497, "accidents": 0.0286},
        "GBP per vehicle-km",
        "DfT TAG Data Book v2.03, A5.4.2a (2025 weighted average) for all but GHG",
        "2.03", "2026-05",
        price_base=2026,
        note="Published 2023-price pence per car vkm (congestion 22.68, accidents "
             "2.60, air quality 0.276, noise 0.183) uprated x1.101075. GHG is the "
             "flat fallback used only when carbon appraisal is disabled.",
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


def _assumption(key: str, value: Any, unit: str, note: str,
                source: str = "ImperialTAG assumption", version: str = "2.6",
                effective: str = "2026-12-16",
                price_base: int | None = None) -> Parameter:
    """A registered scenario default; the source defaults to an assumption."""
    return Parameter(key, value, unit, source, version, effective,
                     price_base=price_base, note=note)


# Every remaining scenario default.  Official TAG values are labelled with their
# unit and note; anything else stays an explicit ImperialTAG assumption until a
# TAG mapping decision replaces it.  Neutral zeros (capex, land-use growth) are
# registered too, so "no appraisal default is a bare literal" is structural.
_ASSUMPTIONS = (
    # -- values of time and general valuation --------------------------------
    _assumption("values.defaults.walk_weight", 2.0, "multiplier",
                "TAG A1.3 s4.4.1: walking stages weighted 2x in-vehicle time.",
                source="DfT TAG A1.3, User and provider impacts",
                version="May 2026", effective="2026-05"),
    _assumption("values.defaults.wait_weight", 2.0, "multiplier",
                "TAG A1.3 s4.4.1: waiting weighted 2x in-vehicle time.",
                source="DfT TAG A1.3, User and provider impacts",
                version="May 2026", effective="2026-05"),
    _assumption("values.defaults.interchange_penalty_min", 8.0, "minutes",
                "Fixed penalty per interchange between services."),
    _assumption("values.defaults.logit_lambda", 0.08, "per minute",
                "Mode-choice logit scale on generalised cost."),
    _assumption("values.defaults.gravity_lambda", 0.10, "per minute",
                "Destination-choice deterrence in the gravity model."),
    _assumption("values.defaults.sue_theta", 1.0, "dimensionless",
                "Stochastic user equilibrium dispersion."),
    _assumption("values.defaults.hansen_beta", 0.08, "per minute",
                "Hansen accessibility decay."),
    _assumption("values.defaults.dial_theta", 1.0, "dimensionless",
                "Dial stochastic assignment dispersion."),
    _assumption("values.defaults.probit_sigma", 0.15, "dimensionless",
                "Probit SUE scale parameter."),
    _assumption("values.defaults.probit_draws", 8, "draws",
                "Monte Carlo draws for probit SUE."),
    _assumption("values.defaults.probit_seed", 2026, "seed",
                "Fixed draw seed for reproducible probit SUE."),
    _assumption("values.defaults.probit_method", "monte_carlo", "method",
                "Probit SUE sampling method."),
    _assumption("values.defaults.max_fare_cap", 8.0, "GBP",
                "Maximum modelled fare per trip."),
    _assumption("values.defaults.logsum_beta", 0.08, "per minute",
                "Composite logsum scale (beta, separate from lambda)."),
    _assumption("values.defaults.nest_mu", 0.5, "dimensionless",
                "Nested-logit dissimilarity, in (0, 1]."),
    _assumption("values.defaults.mixed_logit_sigma", 0.0, "dimensionless",
                "Random-parameter spread; 0 disables the mixed-logit comparison."),
    _assumption("values.defaults.mixed_logit_draws", 128, "draws",
                "Monte Carlo draws per OD comparison in mixed logit."),
    _assumption("values.defaults.walk_speed_kmh", 4.8, "km/h",
                "TAG A5.1 active-mode walk speed not yet verified."),
    _assumption("values.defaults.car_cost_per_km", 0.35, "GBP per car-km",
                "Indicative flat rate; TAG A1.3.13/A1.3.14 give speed-dependent "
                "fuel and non-fuel formulae instead.",
                source="DfT TAG Data Book v2.03 (indicative mapping)",
                version="2.03", effective="2026-05"),
    _assumption("values.defaults.car_fixed_cost", 4.0, "GBP per trip",
                "Flat per-trip car cost; no TAG equivalent found."),
    _assumption("values.defaults.car_speed_kmh", 24.0, "km/h",
                "Fallback speed when the network does not supply one."),
    _assumption("values.defaults.car_occupancy", 1.2, "persons per car",
                "TAG A1.3.3 gives 1.6145 all-week average per vkm; mapping "
                "decision pending, so the old model value is kept."),
    # -- active modes (TAG A5.1, not yet verified) ---------------------------
    _assumption("values.defaults.cycle_speed_kmh", 15.5, "km/h",
                "Average cycle speed."),
    _assumption("values.defaults.cycle_cost_per_km", 0.02, "GBP per cycle-km",
                "Cycle operating cost."),
    _assumption("values.defaults.cycle_fixed_cost", 0.0, "GBP per trip",
                "No fixed cycle cost."),
    _assumption("values.defaults.cycle_ivt_weight", 1.35, "multiplier",
                "Effort/risk multiplier on on-road cycle in-vehicle time."),
    _assumption("values.defaults.cycle_ivt_weight_segregated", 0.95, "multiplier",
                "Lower multiplier on segregated cycle infrastructure."),
    _assumption("values.defaults.cycle_junction_penalty_min", 1.5, "minutes",
                "Per-junction cycle delay penalty."),
    _assumption("values.defaults.health_gbp_per_cycle_km", 0.18, "GBP per cycle-km",
                "TAG A5.1 physical-activity value; not yet verified.",
                price_base=2026),
    _assumption("values.defaults.cycle_casualty_gbp_per_km", 0.06,
                "GBP per cycle-km", "TAG A4.1.6/A4.1.7 casualty value; not yet "
                "verified.", price_base=2026),
    _assumption("values.defaults.health_gbp_per_walk_km", 0.20,
                "GBP per walk-km", "TAG A5.1 physical-activity value for walking; "
                "not yet verified, so the cycle-style placeholder is kept.",
                price_base=2026),
    _assumption("values.defaults.walk_casualty_gbp_per_km", 0.02,
                "GBP per walk-km", "Pedestrian casualty value per walk-km; TAG "
                "A4.1.6/A4.1.7 mapping not yet verified.", price_base=2026),
    # -- demand conventions ---------------------------------------------------
    _assumption("values.defaults.trips_per_person_day", 1.8,
                "trips per person per day", "Not a TAG parameter (NTS territory)."),
    _assumption("values.defaults.purpose_shares.commute", 0.50, "share",
                "Not a TAG parameter; NTS-style split."),
    _assumption("values.defaults.purpose_shares.business", 0.12, "share",
                "Not a TAG parameter; NTS-style split."),
    _assumption("values.defaults.purpose_shares.leisure", 0.38, "share",
                "Not a TAG parameter; NTS-style split."),
    _assumption("values.defaults.mode_targets.rail", 0.20, "share",
                "Target mode shares for the demand model, not TAG values."),
    _assumption("values.defaults.mode_targets.bus", 0.25, "share",
                "Target mode shares for the demand model, not TAG values."),
    _assumption("values.defaults.mode_targets.car", 0.55, "share",
                "Target mode shares for the demand model, not TAG values."),
    _assumption("values.defaults.mode_targets.cycle", 0.0, "share",
                "0 keeps the legacy choice set without a cycle alternative."),
    _assumption("values.defaults.mode_targets.walk", 0.15, "share",
                "Only used by the opt-in nested-active choice."),
    # -- journey quality and reliability -------------------------------------
    _assumption("values.defaults.ict_ivt_discount", 0.85, "multiplier",
                "Productive in-vehicle time on Wi-Fi/USB-equipped vehicles."),
    _assumption("values.defaults.rti_wait_discount", 0.85, "multiplier",
                "Real-time-information discount on waiting time."),
    _assumption("values.defaults.rti_reliability_share", 0.2, "share",
                "Share of wait savings counted as reliability."),
    _assumption("values.defaults.path_size_beta", 0.5, "multiplier",
                "Path Size Logit overlap correction."),
    _assumption("values.defaults.schedule_early_factor", 0.6, "multiplier",
                "Early-arrival penalty as a fraction of VoT; TAG does not "
                "specify one."),
    _assumption("values.defaults.schedule_late_factor", 2.0, "multiplier",
                "Late-arrival penalty; TAG A1.3 s6.5.3 gives 2.5 as the "
                "average lateness multiple.",
                source="DfT TAG A1.3 (indicative mapping)",
                version="May 2026", effective="2026-05"),
    _assumption("values.defaults.reliability_factor", 1.2, "ratio",
                "Reliability ratio; TAG A1.3 s6.3.4 gives 0.4 for car and 1.4 "
                "for public transport, so the mapping needs a decision.",
                source="DfT TAG A1.3 (indicative mapping)",
                version="May 2026", effective="2026-05"),
    # -- appraisal block ------------------------------------------------------
    _assumption("appraisal.defaults.capex_m", 0.0, "GBP million",
                "Neutral default: the scheme declares its capital cost."),
    _assumption("appraisal.defaults.opex_m_per_year", 0.0, "GBP million per year",
                "Neutral default: the scheme declares its operating cost."),
    _assumption("appraisal.defaults.construction_years", 5, "years",
                "Construction profile when the scheme does not state one."),
    _assumption("appraisal.defaults.demand_growth_pct_per_year", 1.0,
                "percent per year", "Flat real demand growth; TAG uses NTEM and "
                "M4 scenario forecasts instead."),
    _assumption("appraisal.defaults.land_use_growth.population_pct", 0.0,
                "percent", "Neutral default: land-use response is a scenario input."),
    _assumption("appraisal.defaults.land_use_growth.employment_pct", 0.0,
                "percent", "Neutral default: land-use response is a scenario input."),
    _assumption("appraisal.defaults.vfm_framework", "2024", "label",
                "DfT Value for Money framework; legacy bands stay selectable.",
                source="DfT Value for Money framework", version="2024",
                effective="2024"),
    _assumption("appraisal.defaults.carbon_enabled", True, "boolean",
                "Value greenhouse gases with the TAG A3.4.1 carbon path."),
    _assumption("appraisal.defaults.ramp_up", [0.6, 0.85, 1.0], "factor",
                "Year 1-3 benefit ramp; TAG A2.4's ramp applies to dynamic "
                "agglomeration benefits only.",
                source="DfT TAG A2.4 (indicative)", version="May 2026",
                effective="2026-05"),
    _assumption("appraisal.defaults.vot_uprating", False, "boolean",
                "Apply the 1.5%/yr real VoT uprating to the user-benefit stream. "
                "TAG A1.3 expects it in appraisal; off by default so published "
                "benchmarks stay comparable.",
                source="DfT TAG A1.3 s4.5.1", version="May 2026",
                effective="2026-05"),
)

_REGISTRY = _OFFICIAL_REGISTRY + _ASSUMPTIONS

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


def tree(prefix: str) -> dict:
    """Nested dict of every registered parameter under ``prefix``.

    Dotted names become nested keys, so ``tree("values.defaults")`` rebuilds
    the scenario ``values`` block from the registry alone.
    """
    out: dict = {}
    for key, parameter in PARAMETERS.items():
        if not key.startswith(prefix + "."):
            continue
        node = out
        parts = key[len(prefix) + 1:].split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = copy.deepcopy(parameter.value)
    return out


def to_price_base(value: Any, from_base: int = 2023,
                  to_base: int | None = None) -> Any:
    """Convert real GBP values between price bases with the TAG GDP deflator.

    Scalars, lists and dicts of numbers are converted recursively (dicts keep
    their keys).  ``to_base`` defaults to the appraisal price base.
    """
    target = int(get("appraisal.defaults.price_base") if to_base is None else to_base)
    series = get("appraisal.gdp_deflator_series")
    try:
        factor = series[target] / series[int(from_base)]
    except KeyError:
        raise KeyError(f"no GDP deflator for {from_base}->{target}; known years: "
                       + ", ".join(str(year) for year in sorted(series))) from None
    if isinstance(value, dict):
        return {key: to_price_base(item, from_base, target)
                for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_price_base(item, from_base, target) for item in value]
    return float(value) * factor


def vot_uprating(year: int, start_year: int | None = None) -> float:
    """Real value-of-time growth factor from the appraisal year to ``year``.

    TAG A1.3 s4.5.1 uplifts values of time by 1.5% per year in real terms:
    ``1.015 ** (year - start_year)``, never below 1 for earlier years.
    """
    start = int(get("appraisal.defaults.price_base")
                if start_year is None else start_year)
    growth = float(get("values.vot_growth_per_year"))
    return (1.0 + growth) ** max(int(year) - start, 0)
