"""Flyvbjerg forecast-inaccuracy profiling and DfT TBC governance audit.

Two independent components:

* :func:`profile_forecast` decomposes scheme forecast risk across the
  empirically ranked failure modes reported by Flyvbjerg et al. (2005),
  separately for rail and road schemes, and recommends input validation
  controls in risk order.
* :func:`governance_matrix` maps the WebTAG Transport Business Case evidence
  items (Stage 1: EAST, OAR, ASR; Stage 2: AST, TEE, PA, AMCB and the
  GHG/Noise/AQ/SDI worksheets) and the statutory frameworks (Network Rail GRIP,
  Highways Agency PCF, Gateway Review, Carbon Tool) across the Five Cases
  (strategic, economic, managerial, financial, commercial).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence


# ---------------------------------------------------------------------------
# Flyvbjerg et al. (2005) inaccuracy profiler
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FailureMode:
    key: str
    label: str
    rank: int
    direction: str
    evidence: str
    validation_controls: tuple[str, ...]


# Ranks are the empirical positions; gaps (e.g. rail #3/#5) are modes outside
# this audit's evidence set.
RAIL_FAILURE_MODES: tuple[FailureMode, ...] = (
    FailureMode(
        key="trip_distribution", label="Trip distribution", rank=1,
        direction="overestimate",
        evidence="OD pattern and interchange assumptions are the largest rail "
                 "forecast error source; station choice drives the error.",
        validation_controls=(
            "Reconcile OD matrices with gateline and ticket-sales data",
            "Independent peer review of the distribution model",
            "Stress-test distribution against alternative land-use scenarios",
        ),
    ),
    FailureMode(
        key="deliberately_slanted_forecast", label="Deliberately slanted forecast",
        rank=2, direction="overestimate",
        evidence="Optimism bias and strategic misrepresentation tilt forecasts "
                 "towards the preferred scheme.",
        validation_controls=(
            "Independent forecast audit with no scheme-promotion role",
            "Reference-class forecasting with explicit optimism-bias uplifts",
            "Publish forecast ranges and pre-commit to post-opening evaluation",
        ),
    ),
    FailureMode(
        key="trip_generation", label="Trip generation", rank=4,
        direction="overestimate",
        evidence="Total rail demand growth assumptions are optimistic when "
                 "ridership is projected from a low base.",
        validation_controls=(
            "Validate against observed station and corridor counts",
            "Use range forecasts rather than point estimates",
            "Set post-opening monitoring triggers",
        ),
    ),
    FailureMode(
        key="opening_delay", label="Opening delay", rank=6, direction="delay",
        evidence="Late opening and slow ramp-up shift benefits and costs "
                 "between appraisal years.",
        validation_controls=(
            "Milestone-based schedule risk analysis",
            "Annual ramp-up checkpoints after opening",
            "Hold benefits back until opening is independently assured",
        ),
    ),
)

ROAD_FAILURE_MODES: tuple[FailureMode, ...] = (
    FailureMode(
        key="trip_generation", label="Trip generation", rank=1,
        direction="underestimate",
        evidence="Traffic growth assumptions understate demand when schemes "
                 "release suppressed capacity.",
        validation_controls=(
            "Compare with NTEM/NTM growth and local trend data",
            "Sensitivity to fuel price, income and remote-working assumptions",
            "Post-opening traffic counts with a before/after design",
        ),
    ),
    FailureMode(
        key="land_use_development", label="Land-use development", rank=2,
        direction="underestimate",
        evidence="Development assumed in the land-use inputs arrives earlier "
                 "or larger than the plan expects.",
        validation_controls=(
            "Anchor land-use inputs to adopted local plans",
            "Run high/low development scenarios",
            "Monitor housing and employment completions against assumptions",
        ),
    ),
    FailureMode(
        key="trip_distribution", label="Trip distribution", rank=3,
        direction="underestimate",
        evidence="Route and destination choices shift traffic onto the scheme "
                 "beyond the modelled pattern.",
        validation_controls=(
            "Validate against ANPR and junction counts",
            "Independent review of network routing and assignment",
            "Sensitivity to destination-choice parameters",
        ),
    ),
)

FAILURE_MODES_BY_MODE: dict[str, tuple[FailureMode, ...]] = {
    "rail": RAIL_FAILURE_MODES,
    "road": ROAD_FAILURE_MODES,
}


@dataclass(frozen=True)
class InaccuracyProfile:
    transport_mode: str
    overall_risk: float
    risk_scores: dict[str, float]
    ranking: tuple[str, ...]
    top_failure_mode: str
    recommended_controls: tuple[str, ...]

    def summary(self) -> dict:
        return {
            "transport_mode": self.transport_mode,
            "overall_risk": round(self.overall_risk, 2),
            "risk_scores": {k: round(v, 2) for k, v in self.risk_scores.items()},
            "ranking": list(self.ranking),
            "top_failure_mode": self.top_failure_mode,
            "recommended_controls": list(self.recommended_controls),
        }


def failure_modes(transport_mode: str) -> tuple[FailureMode, ...]:
    try:
        return FAILURE_MODES_BY_MODE[transport_mode]
    except KeyError:
        raise ValueError(f"unknown transport mode {transport_mode!r}; "
                         f"expected one of {sorted(FAILURE_MODES_BY_MODE)}") from None


def profile_forecast(transport_mode: str,
                     exposure: Mapping[str, float] | None = None,
                     controls_per_mode: int = 2) -> InaccuracyProfile:
    """Decompose forecast risk across the empirically ranked failure modes.

    ``exposure`` maps failure-mode keys to a 0-1 scheme-specific exposure
    (default 1.0 for every mode). Each mode's risk contribution is
    ``100 * normalised_rank_weight * exposure``; the overall risk is their sum,
    so with uniform exposure it is 100 and the ranking follows the empirical
    rank. Recommended controls are drawn from the riskiest modes first.
    """
    modes = failure_modes(transport_mode)
    exposure = {} if exposure is None else dict(exposure)
    unknown = set(exposure) - {m.key for m in modes}
    if unknown:
        raise ValueError(f"unknown failure modes for {transport_mode}: {sorted(unknown)}")
    values = {}
    for m in modes:
        e = float(exposure.get(m.key, 1.0))
        if not 0.0 <= e <= 1.0:
            raise ValueError(f"exposure for {m.key} must be within [0, 1]")
        values[m.key] = e
    raw_weights = {m.key: 1.0 / m.rank for m in modes}
    total_weight = sum(raw_weights.values())
    risk = {k: 100.0 * raw_weights[k] / total_weight * values[k] for k in raw_weights}
    ranking = tuple(sorted(risk, key=lambda k: (-risk[k], -raw_weights[k])))
    by_key = {m.key: m for m in modes}
    controls: list[str] = []
    for key in ranking:
        for control in by_key[key].validation_controls[:controls_per_mode]:
            if control not in controls:
                controls.append(control)
    return InaccuracyProfile(
        transport_mode=transport_mode,
        overall_risk=sum(risk.values()),
        risk_scores=risk,
        ranking=ranking,
        top_failure_mode=ranking[0],
        recommended_controls=tuple(controls),
    )


# ---------------------------------------------------------------------------
# DfT Transport Business Case evidence and governance matrix
# ---------------------------------------------------------------------------
FIVE_CASES: tuple[str, ...] = (
    "strategic", "economic", "managerial", "financial", "commercial",
)

STAGES: tuple[str, ...] = ("stage_1", "stage_2", "statutory")


@dataclass(frozen=True)
class GovernanceItem:
    key: str
    label: str
    stage: str
    cases: tuple[str, ...]
    owner: str
    note: str


GOVERNANCE_ITEMS: tuple[GovernanceItem, ...] = (
    # Stage 1 - option development and appraisal specification.
    GovernanceItem("east", "EAST", "stage_1", ("strategic", "economic"), "DfT",
                   "Early Assessment and Sifting Tool screens options against objectives."),
    GovernanceItem("oar", "OAR", "stage_1", ("strategic",), "DfT",
                   "Option Assessment Report records the options long-list and short-list."),
    GovernanceItem("asr", "ASR", "stage_1", ("economic", "managerial"), "DfT",
                   "Appraisal Specification Report fixes methods, data and model scope."),
    # Stage 2 - full appraisal and business case.
    GovernanceItem("ast", "AST", "stage_2", ("economic",), "DfT",
                   "Appraisal Summary Table reports the full impact spectrum."),
    GovernanceItem("tee", "TEE", "stage_2", ("economic",), "DfT",
                   "Transport Economic Efficiency: user benefits, costs and revenues."),
    GovernanceItem("pa", "PA", "stage_2", ("financial",), "DfT",
                   "Public Accounts: cost to the public sector and its phasing."),
    GovernanceItem("amcb", "AMCB", "stage_2", ("economic",), "DfT",
                   "Analysis of Monetised Costs and Benefits supports the BCR."),
    GovernanceItem("ghg", "GHG worksheet", "stage_2", ("economic",), "DfT",
                   "Greenhouse-gas emissions in carbon-equivalent tonnes."),
    GovernanceItem("noise", "Noise worksheet", "stage_2", ("economic",), "DfT",
                   "Noise impacts monetised for the economic case."),
    GovernanceItem("aq", "AQ worksheet", "stage_2", ("economic",), "DfT",
                   "Air-quality impacts and monetised health effects."),
    GovernanceItem("sdi", "SDI worksheet", "stage_2", ("economic", "strategic"), "DfT",
                   "Social and distributional impacts across protected groups."),
    # Statutory / assurance frameworks.
    GovernanceItem("grip", "Network Rail GRIP", "statutory", ("managerial",),
                   "Network Rail",
                   "Governance for Railway Investment Projects stage gates."),
    GovernanceItem("pcf", "Highways Agency PCF", "statutory", ("managerial",),
                   "National Highways",
                   "Project Control Framework for trunk-road investment."),
    GovernanceItem("gateway", "Gateway Review", "statutory",
                   ("managerial", "commercial"), "HM Treasury / IPA",
                   "Independent gate reviews of deliverability, readiness and procurement."),
    GovernanceItem("carbon_tool", "Carbon Tool", "statutory",
                   ("economic", "strategic"), "DfT",
                   "DfT carbon tool for consistent scheme emissions appraisal."),
)


def matrix_rows(items: Iterable[GovernanceItem] = GOVERNANCE_ITEMS) -> list[dict]:
    """One row per item/case pair, convenient for tables and CSV export."""
    return [
        {"stage": item.stage, "item": item.key, "label": item.label,
         "case": case, "owner": item.owner}
        for item in items for case in item.cases
    ]


def governance_matrix(items: Sequence[GovernanceItem] = GOVERNANCE_ITEMS) -> dict:
    """Map evidence items to the Five Cases, grouped by stage."""
    out = {
        case: {"items": [], "by_stage": {stage: [] for stage in STAGES}}
        for case in FIVE_CASES
    }
    for item in items:
        if item.stage not in STAGES:
            raise ValueError(f"unknown stage {item.stage!r}")
        for case in item.cases:
            if case not in FIVE_CASES:
                raise ValueError(f"unknown case {case!r}")
            out[case]["items"].append(item.key)
            out[case]["by_stage"][item.stage].append(item.key)
    return out


def governance_gaps(available: Iterable[str],
                    items: Sequence[GovernanceItem] = GOVERNANCE_ITEMS) -> dict:
    """Per case and stage, the expected evidence items missing from ``available``."""
    present = set(available)
    out: dict[str, dict] = {}
    for case, mapping in governance_matrix(items).items():
        expected = {stage: list(keys) for stage, keys in mapping["by_stage"].items()}
        missing = {stage: [k for k in keys if k not in present]
                   for stage, keys in expected.items()}
        out[case] = {"expected": expected, "missing": missing,
                     "complete": all(not v for v in missing.values())}
    return out
