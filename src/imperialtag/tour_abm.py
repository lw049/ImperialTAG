"""Tour/activity-based microsimulation for CIVE70120 research.

Three self-contained components, each usable on its own:

* the six-dimensional ABM matrix evaluator (:func:`evaluate_policy`) scores a
  policy on the Imperial Urban Systems Lab dimensions -- Agent, Activities,
  Facilities, Location, Time, Resources -- on a 1-10 scale and locates where an
  aggregate four-stage model breaks down;
* tour chaining and cold-start emissions (:func:`simulate_tour`,
  :func:`compare_tour_vs_trips`) apply soak-time dependent NOx/CO/HC factors to
  multi-leg tours instead of independent trips;
* Hagerstrand space-time prisms (:class:`SpaceTimePrism`, :func:`couple_agents`,
  :func:`substitute_virtual_activity`) and household ridesharing/AV escort
  accounting (:func:`rideshare_tour`, :func:`av_escort_tour`) test
  capability/coupling constraints and VKM substitution.

Distances are km, times minutes and emissions grams. Emission factors are
illustrative research values for comparing tour structures, not a certified
inventory.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence


# ---------------------------------------------------------------------------
# 6-dimensional ABM matrix evaluator
# ---------------------------------------------------------------------------
SIX_DIMENSIONS: tuple[str, ...] = (
    "agent", "activities", "facilities", "location", "time", "resources",
)

DIMENSION_INDICATORS: dict[str, dict[str, str]] = {
    "agent": {
        "heterogeneous_agents": "Household, person and firm agents differ demographically",
        "household_interaction": "Joint activities, escorting and ridesharing couple agents",
        "state_memory": "Agent state (location, history, constraints) persists across legs",
    },
    "activities": {
        "purpose_chain": "Purposes are chained into tours rather than flat trips",
        "substitution": "Activities can be rescheduled or substituted (including virtually)",
        "joint_scheduling": "Multiple agents negotiate a shared activity schedule",
    },
    "facilities": {
        "capacity": "Facilities have finite capacity and congestion",
        "opening_hours": "Opening hours constrain when activities can happen",
        "quality_heterogeneity": "Facilities differ in quality, price and service",
    },
    "location": {
        "endogenous_location_choice": "Agents choose where to live and work within the model",
        "micro_geography": "Sub-zone, street-level or plot-level geography is represented",
        "space_time_accessibility": "Accessibility is measured in space-time, not only distance",
    },
    "time": {
        "time_of_day": "Behaviour varies by time of day (peaks, early release, lateness)",
        "time_budget": "Each agent has a finite daily time budget",
        "dynamic_scheduling": "Schedules update dynamically in response to events",
    },
    "resources": {
        "vehicle_ownership": "Household vehicle availability constrains mode choice",
        "income_budget": "Income and monetary budgets constrain choices",
        "energy_and_capacity": "Energy, charging and physical capacity are tracked",
    },
}

# Typical coverage of a standard aggregate four-stage model on the same scale.
FOUR_STAGE_BASELINE: dict[str, float] = {
    "agent": 2.0, "activities": 2.0, "facilities": 3.5,
    "location": 5.0, "time": 3.0, "resources": 3.0,
}


@dataclass(frozen=True)
class AbmMatrixResult:
    scores: dict[str, float]
    aggregate: float
    four_stage_gap: dict[str, float]
    breaking_points: tuple[str, ...]

    def summary(self) -> dict:
        return {
            "scores": {k: round(v, 3) for k, v in self.scores.items()},
            "aggregate": round(self.aggregate, 3),
            "four_stage_gap": {k: round(v, 3) for k, v in self.four_stage_gap.items()},
            "breaking_points": list(self.breaking_points),
        }


def evaluate_policy(policy: Mapping[str, Iterable[str]] | None = None,
                    weights: Mapping[str, float] | None = None,
                    breaking_gap: float = 1.5) -> AbmMatrixResult:
    """Score a policy's ABM requirements on the six dimensions (1-10 each).

    ``policy`` maps a dimension to the indicator keys it needs (use ``"*"`` for
    every indicator of that dimension). A dimension scores ``1 + 9 * satisfied
    / available``. ``four_stage_gap`` is the score minus the aggregate
    four-stage baseline, and ``breaking_points`` lists the dimensions where an
    aggregate model is expected to break down (gap >= ``breaking_gap``).
    """
    policy = {} if policy is None else dict(policy)
    unknown = set(policy) - set(SIX_DIMENSIONS)
    if unknown:
        raise ValueError(f"unknown dimensions: {sorted(unknown)}")
    if weights is not None:
        unknown_w = set(weights) - set(SIX_DIMENSIONS)
        if unknown_w:
            raise ValueError(f"unknown weight dimensions: {sorted(unknown_w)}")
        if any(float(weights[d]) < 0 for d in weights):
            raise ValueError("weights must be non-negative")

    scores: dict[str, float] = {}
    for dim in SIX_DIMENSIONS:
        indicators = DIMENSION_INDICATORS[dim]
        satisfied = set(policy.get(dim, ()))
        if "*" in satisfied:
            satisfied = set(indicators)
        unknown_ind = satisfied - set(indicators)
        if unknown_ind:
            raise ValueError(f"unknown indicators for {dim}: {sorted(unknown_ind)}")
        scores[dim] = 1.0 + 9.0 * len(satisfied) / len(indicators)

    w = {d: float(weights[d]) if weights and d in weights else 1.0 for d in SIX_DIMENSIONS}
    total_w = sum(w.values())
    if total_w <= 0:
        raise ValueError("at least one dimension weight must be positive")
    aggregate = sum(scores[d] * w[d] for d in SIX_DIMENSIONS) / total_w
    gap = {d: scores[d] - FOUR_STAGE_BASELINE[d] for d in SIX_DIMENSIONS}
    breaking = tuple(sorted((d for d in SIX_DIMENSIONS if gap[d] >= breaking_gap),
                            key=lambda d: gap[d], reverse=True))
    return AbmMatrixResult(scores=scores, aggregate=aggregate,
                           four_stage_gap=gap, breaking_points=breaking)


# ---------------------------------------------------------------------------
# Tour chaining and cold-start emissions
# ---------------------------------------------------------------------------
POLLUTANTS: tuple[str, ...] = ("nox", "co", "hc")

RUNNING_G_PER_KM: dict[str, float] = {"nox": 0.36, "co": 1.10, "hc": 0.12}
COLD_START_G: dict[str, float] = {"nox": 1.80, "co": 8.50, "hc": 0.95}
WARM_START_G: dict[str, float] = {"nox": 0.18, "co": 0.70, "hc": 0.09}
COLD_SOAK_MIN = 60.0
WARM_SOAK_MAX = 30.0


def cold_start_fraction(soak_min: float) -> float:
    """0 for a warm start (<=30 min soak), 1 for a cold start (>=60 min)."""
    if soak_min <= WARM_SOAK_MAX:
        return 0.0
    if soak_min >= COLD_SOAK_MIN:
        return 1.0
    return (soak_min - WARM_SOAK_MAX) / (COLD_SOAK_MIN - WARM_SOAK_MAX)


def start_class(soak_min: float) -> str:
    if soak_min >= COLD_SOAK_MIN:
        return "cold"
    if soak_min <= WARM_SOAK_MAX:
        return "warm"
    return "semi-cold"


def leg_emissions(distance_km: float, soak_min: float) -> dict[str, float]:
    """NOx/CO/HC grams for one leg of ``distance_km`` after a vehicle soak."""
    if distance_km < 0:
        raise ValueError("distance_km must be non-negative")
    if soak_min < 0:
        raise ValueError("soak_min must be non-negative")
    f = cold_start_fraction(soak_min)
    return {
        p: distance_km * RUNNING_G_PER_KM[p]
        + WARM_START_G[p] + f * (COLD_START_G[p] - WARM_START_G[p])
        for p in POLLUTANTS
    }


@dataclass(frozen=True)
class TourLeg:
    purpose: str
    start_min: float
    end_min: float
    distance_km: float

    def __post_init__(self):
        if self.end_min < self.start_min:
            raise ValueError("leg end_min must not precede start_min")
        if self.distance_km < 0:
            raise ValueError("leg distance_km must be non-negative")


@dataclass(frozen=True)
class TourEmissions:
    per_leg: tuple[dict, ...]
    totals_g: dict[str, float]
    start_counts: dict[str, int]
    total_km: float
    g_per_km: dict[str, float]

    @property
    def cold_starts(self) -> int:
        return self.start_counts.get("cold", 0)

    @property
    def warm_starts(self) -> int:
        return self.start_counts.get("warm", 0)

    def summary(self) -> dict:
        return {
            "totals_g": {k: round(v, 3) for k, v in self.totals_g.items()},
            "start_counts": dict(self.start_counts),
            "total_km": round(self.total_km, 3),
            "g_per_km": {k: round(v, 4) for k, v in self.g_per_km.items()},
        }


def simulate_tour(legs: Sequence[TourLeg], chained: bool = True,
                  overnight_soak_min: float = 600.0) -> TourEmissions:
    """Simulate a multi-leg tour and attribute start emissions by soak time.

    When ``chained`` the soak before leg ``i`` is the dwell at the previous
    activity (``start_i - end_{i-1}``), so a short shopping stop is a warm start
    while a long dwell -- e.g. an early work release followed by a late
    shopping trip -- is a cold start. When not chained every leg is an
    independent trip that begins after the overnight soak.
    """
    legs = list(legs)
    if not legs:
        raise ValueError("at least one leg is required")
    if overnight_soak_min < 0:
        raise ValueError("overnight_soak_min must be non-negative")

    totals = {p: 0.0 for p in POLLUTANTS}
    counts = {"cold": 0, "semi-cold": 0, "warm": 0}
    per_leg: list[dict] = []
    total_km = 0.0
    prev_end: float | None = None
    for leg in legs:
        if chained and prev_end is not None:
            soak = leg.start_min - prev_end
            if soak < 0:
                raise ValueError("chained legs must not overlap in time")
        else:
            soak = overnight_soak_min
        emissions = leg_emissions(leg.distance_km, soak)
        cls = start_class(soak)
        counts[cls] += 1
        total_km += leg.distance_km
        for p in POLLUTANTS:
            totals[p] += emissions[p]
        per_leg.append({
            "purpose": leg.purpose,
            "soak_min": float(soak),
            "start": cls,
            "distance_km": leg.distance_km,
            "emissions_g": emissions,
        })
        prev_end = leg.end_min

    g_per_km = ({p: totals[p] / total_km for p in POLLUTANTS}
                if total_km > 0 else {p: 0.0 for p in POLLUTANTS})
    return TourEmissions(per_leg=tuple(per_leg), totals_g=totals,
                         start_counts=counts, total_km=total_km,
                         g_per_km=g_per_km)


def compare_tour_vs_trips(legs: Sequence[TourLeg],
                          overnight_soak_min: float = 600.0) -> dict:
    """Chained-tour emissions against the same legs modelled as separate trips."""
    chained = simulate_tour(legs, chained=True, overnight_soak_min=overnight_soak_min)
    independent = simulate_tour(legs, chained=False, overnight_soak_min=overnight_soak_min)
    saved = {p: independent.totals_g[p] - chained.totals_g[p] for p in POLLUTANTS}
    saved_pct = {
        p: (saved[p] / independent.totals_g[p] * 100.0
            if independent.totals_g[p] > 0 else 0.0)
        for p in POLLUTANTS
    }
    return {"chained": chained, "independent": independent,
            "saved_g": saved, "saved_pct": saved_pct}


# ---------------------------------------------------------------------------
# Hagerstrand space-time prisms, coupling and virtual substitution
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SpaceTimePrism:
    """A round-trip day prism: leave ``origin_x`` no earlier than
    ``window_start``, visit ``activity_x`` and return by ``window_end``.

    ``speed`` is distance units per minute (1-D corridor).
    """
    origin_x: float
    activity_x: float
    window_start: float
    window_end: float
    speed: float

    def __post_init__(self):
        if self.speed <= 0:
            raise ValueError("speed must be positive")
        if self.window_end < self.window_start:
            raise ValueError("window_end must not precede window_start")

    @property
    def travel_time_min(self) -> float:
        return abs(self.activity_x - self.origin_x) / self.speed

    @property
    def max_dwell_min(self) -> float:
        """Activity dwell available after travelling there and back."""
        return (self.window_end - self.window_start) - 2.0 * self.travel_time_min

    def feasible(self, min_dwell: float = 0.0) -> bool:
        return self.max_dwell_min >= min_dwell

    def time_at(self, x: float) -> tuple[float, float]:
        """Earliest arrival and latest departure at ``x`` (round trip)."""
        tau = abs(x - self.origin_x) / self.speed
        return (self.window_start + tau, self.window_end - tau)

    def reachable_interval(self, t: float) -> tuple[float, float] | None:
        """Space interval reachable at time ``t`` and still returnable."""
        if t < self.window_start or t > self.window_end:
            return None
        half = self.speed * min(t - self.window_start, self.window_end - t)
        return (self.origin_x - half, self.origin_x + half)


@dataclass(frozen=True)
class CouplingResult:
    feasible: bool
    window: tuple[float, float] | None
    available_min: float
    meeting_x: float


def couple_agents(prisms: Sequence[SpaceTimePrism], meeting_x: float | None = None,
                  min_duration: float = 0.0) -> CouplingResult:
    """Capability/coupling check: common time at a joint activity location."""
    prisms = list(prisms)
    if not prisms:
        raise ValueError("at least one prism is required")
    if meeting_x is None:
        meeting_x = sum(p.activity_x for p in prisms) / len(prisms)
    windows = [p.time_at(meeting_x) for p in prisms]
    start = max(w[0] for w in windows)
    end = min(w[1] for w in windows)
    available = max(0.0, end - start)
    feasible = end - start >= min_duration
    return CouplingResult(feasible=feasible,
                          window=(start, end) if end >= start else None,
                          available_min=available, meeting_x=meeting_x)


@dataclass(frozen=True)
class VirtualSubstitution:
    physical: CouplingResult
    virtual_window: tuple[float, float] | None
    virtual_feasible: bool
    enabled_by_ict: bool
    extra_available_min: float


def substitute_virtual_activity(prisms: Sequence[SpaceTimePrism],
                                meeting_x: float | None = None,
                                duration_min: float = 30.0) -> VirtualSubstitution:
    """Test whether a synchronous virtual activity rescues an infeasible meeting.

    ICT removes the travel-to-meeting component, so only the raw time windows
    must overlap. ``enabled_by_ict`` is true when the virtual activity works but
    the physical one does not.
    """
    prisms = list(prisms)
    if not prisms:
        raise ValueError("at least one prism is required")
    physical = couple_agents(prisms, meeting_x, min_duration=duration_min)
    start = max(p.window_start for p in prisms)
    end = min(p.window_end for p in prisms)
    virtual_window = (start, end) if end >= start else None
    virtual_available = max(0.0, end - start)
    virtual_feasible = virtual_available >= duration_min
    return VirtualSubstitution(
        physical=physical,
        virtual_window=virtual_window,
        virtual_feasible=virtual_feasible,
        enabled_by_ict=bool(virtual_feasible and not physical.feasible),
        extra_available_min=max(0.0, virtual_available - physical.available_min),
    )


# ---------------------------------------------------------------------------
# Ridesharing / AV escort VKM accounting
# ---------------------------------------------------------------------------
CAR_CO2_G_PER_KM = 170.0


def pickup_detour_km(origin_km: float, pickup_km: float,
                     destination_km: float) -> float:
    """Extra km from collecting a passenger on a 1-D corridor (never negative)."""
    return max(0.0, abs(origin_km - pickup_km) + abs(pickup_km - destination_km)
               - abs(origin_km - destination_km))


@dataclass(frozen=True)
class VkmAccounting:
    shared_vkm: float
    detour_vkm: float
    removed_vkm: float
    net_vkm: float
    vkm_saved: float
    co2_shared_g: float
    co2_removed_g: float
    co2_saved_g: float

    def summary(self) -> dict:
        return {
            "shared_vkm": round(self.shared_vkm, 3),
            "detour_vkm": round(self.detour_vkm, 3),
            "removed_vkm": round(self.removed_vkm, 3),
            "net_vkm": round(self.net_vkm, 3),
            "vkm_saved": round(self.vkm_saved, 3),
            "co2_saved_g": round(self.co2_saved_g, 1),
        }


def _vkm_accounting(shared: float, detour: float, removed: float,
                    co2_g_per_km: float) -> VkmAccounting:
    net = shared - removed
    return VkmAccounting(
        shared_vkm=shared,
        detour_vkm=detour,
        removed_vkm=removed,
        net_vkm=net,
        vkm_saved=-net,
        co2_shared_g=shared * co2_g_per_km,
        co2_removed_g=removed * co2_g_per_km,
        co2_saved_g=(removed - shared) * co2_g_per_km,
    )


def rideshare_tour(driver_km: float, passenger_km: Sequence[float],
                   pickup_detours_km: Sequence[float],
                   co2_g_per_km: float = CAR_CO2_G_PER_KM) -> VkmAccounting:
    """Household ridesharing: shared car VKM (driver + pick-up detours) against
    the single-occupant car trips the passengers would otherwise make."""
    passenger_km = list(passenger_km)
    detours = list(pickup_detours_km)
    if len(passenger_km) != len(detours):
        raise ValueError("passenger_km and pickup_detours_km must have equal length")
    if driver_km < 0 or any(v < 0 for v in passenger_km) or any(v < 0 for v in detours):
        raise ValueError("VKM inputs must be non-negative")
    shared = driver_km + sum(detours)
    return _vkm_accounting(shared, sum(detours), sum(passenger_km), co2_g_per_km)


def av_escort_tour(home_km: float, dropoffs_km: Sequence[float],
                   return_to_depot: bool = True,
                   co2_g_per_km: float = CAR_CO2_G_PER_KM) -> VkmAccounting:
    """AV escorting: one shared AV serves household drop-offs in order.

    ``detour_vkm`` is the empty repositioning distance (the return leg when
    ``return_to_depot``); ``removed_vkm`` is the sum of the single-occupant car
    trips that the escorted members no longer make.
    """
    dropoffs = list(dropoffs_km)
    if not dropoffs:
        raise ValueError("at least one drop-off is required")
    direct_route = [home_km, *dropoffs]
    direct_km = sum(abs(b - a) for a, b in zip(direct_route, direct_route[1:], strict=False))
    av_km = direct_km + (abs(dropoffs[-1] - home_km) if return_to_depot else 0.0)
    solo_km = sum(abs(d - home_km) for d in dropoffs)
    return _vkm_accounting(av_km, av_km - direct_km, solo_km, co2_g_per_km)
