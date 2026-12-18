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
  capability/coupling constraints and VKM substitution;
* household synthesis (:func:`synthetic_population`,
  :func:`allocate_household_tours`, :func:`abm_od_matrix`,
  :func:`validate_population`) builds agents from zone controls, resolves car
  access inside each household and validates the totals against the controls.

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


# ---------------------------------------------------------------------------
# Synthetic population, household allocation and OD validation
# ---------------------------------------------------------------------------
# Illustrative demographic shares (rounded ONS-style household composition):
# a research demonstrator, not a census microdata simulator.
HOUSEHOLD_SIZE_SHARES: dict[int, float] = {1: 0.30, 2: 0.34, 3: 0.15, 4: 0.15, 5: 0.06}
TWO_CAR_SHARE = 0.2          # of car-owning households
INCOME_BANDS: dict[str, range] = {"low": range(1, 4), "mid": range(4, 8), "high": range(8, 11)}
WORK_DEPART_MIN, WORK_RETURN_MIN = 8 * 60.0, 17 * 60.0 + 30
SCHOOL_DEPART_MIN, SCHOOL_RETURN_MIN = 8 * 60.0 + 30, 15 * 60.0 + 30


def _largest_remainder(total: int, shares: Mapping) -> dict:
    """Integer allocation of ``total`` by shares, largest remainder first."""
    raw = {key: total * float(share) for key, share in shares.items()}
    out = {key: int(value) for key, value in raw.items()}
    remaining = total - sum(out.values())
    for key in sorted(raw, key=lambda k: (-(raw[k] - out[k]), k))[:remaining]:
        out[key] += 1
    return out


def income_stratum(imd_decile: float) -> str:
    """Income stratum from an IMD decile (10 = least deprived)."""
    decile = int(round(float(imd_decile)))
    return next((name for name, band in INCOME_BANDS.items() if decile in band), "mid")


def synthetic_population(zones: Sequence[Mapping], include_people: bool = True) -> dict:
    """Household and person agents from zone controls, deterministically.

    Each zone gets ``population / mean household size`` households split by
    HOUSEHOLD_SIZE_SHARES, car bands from its car-ownership share and an
    income stratum from its IMD decile. The first two members are adults
    (workers); any further members are children. No random draw, so a run is
    reproducible. Pass ``include_people=False`` when only the household
    records are needed (the tours are derived from them): a million-person
    scenario then allocates half a million households instead of a million
    person dicts.
    """
    households: list[dict] = []
    people: list[dict] = []
    mean_size = sum(size * share for size, share in HOUSEHOLD_SIZE_SHARES.items())
    for zone in zones:
        zid = str(zone["id"])
        population = int(round(float(zone.get("population", 0) or 0)))
        if population <= 0:
            continue
        n_households = max(1, int(round(population / mean_size)))
        sizes = _largest_remainder(n_households, HOUSEHOLD_SIZE_SHARES)
        ownership = min(max(float(zone.get("car_ownership", 0) or 0), 0.0), 1.0)
        with_car = int(round(ownership * n_households))
        second_car = int(round(with_car * TWO_CAR_SHARE))
        income = income_stratum(zone.get("imd_decile", 5))
        index = 0
        for size in sorted(sizes):
            for _ in range(sizes[size]):
                hid = f"{zid}-H{index}"
                cars = 2 if index < second_car else 1 if index < with_car else 0
                adults = min(size, 2)
                households.append({"id": hid, "zone": zid, "size": size, "cars": cars,
                                   "income": income, "adults": adults,
                                   "children": size - adults})
                if include_people:
                    for member in range(size):
                        people.append({"id": f"{hid}-P{member}", "household": hid,
                                       "zone": zid,
                                       "role": "worker" if member < adults else "child",
                                       "income": income, "car_access": cars > 0})
                index += 1
    return {"households": households, "people": people}


def allocate_household_tours(population: Mapping) -> list[dict]:
    """Tours per person, with car access resolved inside each household.

    Workers commute; the car goes to the first worker when the household owns
    one, and to the second worker only with a second car. Children go to
    school, by car when a car is free after the workers (escorted), else walk.
    """
    tours: list[dict] = []
    for household in population["households"]:
        hid, zone = household["id"], household["zone"]
        cars = int(household["cars"])
        adults, children_n = int(household["adults"]), int(household["children"])
        workers = [f"{hid}-P{i}" for i in range(adults)]
        children = [f"{hid}-P{i}" for i in range(adults, adults + children_n)]
        allocated = 0
        worker_tours = []
        for worker in workers:
            by_car = allocated < cars
            allocated += by_car
            tour = {"agent": worker, "household": hid, "zone": zone,
                    "purpose": "commute", "mode": "car" if by_car else "transit",
                    "depart_min": WORK_DEPART_MIN, "return_min": WORK_RETURN_MIN,
                    "escort": False}
            worker_tours.append(tour)
            tours.append(tour)
        escort_car = bool(children) and cars > allocated
        child_tours = []
        for child in children:
            tour = {"agent": child, "household": hid, "zone": zone,
                    "purpose": "school", "mode": "car" if escort_car else "walk",
                    "depart_min": SCHOOL_DEPART_MIN, "return_min": SCHOOL_RETURN_MIN,
                    "escort": escort_car}
            child_tours.append(tour)
            tours.append(tour)
            escort_car = False
        # Exactly the worker who actually drives the children is flagged.
        if any(tour["escort"] for tour in child_tours):
            driver = next((tour for tour in worker_tours if tour["mode"] == "car"), None)
            if driver is not None:
                driver["escort"] = True
    return tours


def abm_od_matrix(zones: Sequence[Mapping], tours: Sequence[Mapping],
                  purpose: str = "commute") -> dict:
    """Origin-destination person-tours for one purpose from the ABM tours.

    Destinations are distributed by attractiveness - employment for commute,
    population for school - as a singly constrained model, because the ABM
    gives reliable origins while destinations need a choice rule.
    """
    ids = [str(zone["id"]) for zone in zones]
    index = {zid: i for i, zid in enumerate(ids)}
    weight_key = "employment" if purpose == "commute" else "population"
    weights = [max(float(zone.get(weight_key, 0) or 0), 0.0) for zone in zones]
    total_weight = sum(weights)
    matrix = [[0.0] * len(ids) for _ in ids]
    count = 0
    for tour in tours:
        if tour.get("purpose") != purpose or tour.get("zone") not in index:
            continue
        origin = index[tour["zone"]]
        count += 1
        if total_weight <= 0:
            matrix[origin][origin] += 1.0
            continue
        for destination, weight in enumerate(weights):
            matrix[origin][destination] += weight / total_weight
    return {"zones": ids, "matrix": matrix, "tours": count,
            "row_totals": [round(sum(row), 6) for row in matrix],
            "col_totals": [round(sum(matrix[i][j] for i in range(len(ids))), 6)
                           for j in range(len(ids))]}


def validate_population(population: Mapping, zones: Sequence[Mapping],
                        tolerance: float = 0.02) -> dict:
    """Check the synthetic totals against the zone controls.

    Population must match each zone within ``tolerance`` (households are whole
    units) and the car-owning household share within 0.05 of the zone input.
    """
    check_rows: list[dict] = []
    by_zone: dict[str, list] = {}
    for household in population["households"]:
        by_zone.setdefault(household["zone"], []).append(household)
    for zone in zones:
        zid = str(zone["id"])
        target = float(zone.get("population", 0) or 0)
        if target <= 0:
            continue
        households = by_zone.get(zid, [])
        total = sum(int(h["size"]) for h in households)
        check_rows.append({"name": f"{zid} population",
                           "ok": abs(total - target) <= tolerance * target,
                           "detail": f"{total} synthetic vs {target:g} control"})
        ownership = (sum(1 for h in households if h["cars"] > 0) / len(households)
                     if households else 0.0)
        expected = float(zone.get("car_ownership", 0) or 0)
        check_rows.append({"name": f"{zid} car ownership",
                           "ok": abs(ownership - expected) <= 0.05,
                           "detail": f"{ownership:.3f} synthetic vs {expected:.3f} control"})
    return {"ok": all(row["ok"] for row in check_rows), "checks": check_rows}
