"""Endogenous bid-rent land market (Alonso/MEPLAN paradigm) for CIVE70120.

Households, firms and developers bid for zonal plots. A bidder's willingness
to pay rises with zonal accessibility, and its bid is

    Bid_{g,i} = WTP_g(A_i) - c_i

where ``c_i`` is the non-land cost of locating in zone ``i``. Zonal rents are
cleared endogenously by a logit demand / excess-demand tatonnement: demand for
each zone responds to the surplus ``Bid - rent`` and rents rise where demand
exceeds supply. The cleared market is then compared with an exogenous
discrete-choice land-use assumption (fixed planning rents).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .distribution import _logsumexp


@dataclass(frozen=True)
class Zone:
    id: str
    accessibility: float
    supply: float
    cost: float = 0.0
    base_rent: float = 0.0

    def __post_init__(self):
        if not math.isfinite(self.supply) or self.supply < 0:
            raise ValueError("zone supply must be finite and non-negative")
        if not math.isfinite(self.accessibility):
            raise ValueError("zone accessibility must be finite")
        if not math.isfinite(self.cost) or not math.isfinite(self.base_rent):
            raise ValueError("zone cost and base_rent must be finite")


@dataclass(frozen=True)
class Bidder:
    id: str
    wtp_base: float
    wtp_access: float
    demand: float

    def __post_init__(self):
        if not math.isfinite(self.demand) or self.demand <= 0:
            raise ValueError("bidder demand must be finite and positive")
        if not math.isfinite(self.wtp_base) or not math.isfinite(self.wtp_access):
            raise ValueError("bidder WTP parameters must be finite")


def willingness_to_pay(bidder: Bidder, accessibility: float) -> float:
    """WTP_g(A_i): linear in accessibility."""
    return bidder.wtp_base + bidder.wtp_access * accessibility


def bid(bidder: Bidder, zone: Zone) -> float:
    """Bid_{g,i} = WTP_g(A_i) - c_i."""
    return willingness_to_pay(bidder, zone.accessibility) - zone.cost


def _softmax_rows(utility: np.ndarray) -> np.ndarray:
    mx = np.max(utility, axis=1, keepdims=True)
    exps = np.exp(utility - mx)
    totals = exps.sum(axis=1, keepdims=True)
    return np.divide(exps, totals, out=np.zeros_like(exps), where=totals > 0)


@dataclass(frozen=True)
class BidRentResult:
    rents: dict[str, float]
    allocation: dict[str, dict[str, float]]
    bids: dict[str, dict[str, float]]
    zone_demand: dict[str, float]
    excess_demand: dict[str, float]
    iterations: int
    converged: bool
    consumer_surplus: float
    rent_revenue: float
    exogenous: dict

    def summary(self) -> dict:
        return {
            "rents": {k: round(v, 3) for k, v in self.rents.items()},
            "zone_demand": {k: round(v, 3) for k, v in self.zone_demand.items()},
            "excess_demand": {k: round(v, 6) for k, v in self.excess_demand.items()},
            "iterations": self.iterations,
            "converged": self.converged,
            "consumer_surplus": round(self.consumer_surplus, 3),
            "rent_revenue": round(self.rent_revenue, 3),
            "exogenous": self.exogenous,
        }


@dataclass
class LandMarket:
    zones: Sequence[Zone]
    bidders: Sequence[Bidder]
    beta: float = 0.6
    reserve_rent: float = 0.0
    outside_utility: float = 0.0

    def __post_init__(self):
        self.zones = tuple(self.zones)
        self.bidders = tuple(self.bidders)
        if not self.zones:
            raise ValueError("at least one zone is required")
        if not self.bidders:
            raise ValueError("at least one bidder is required")
        if not 0 < self.beta < math.inf:
            raise ValueError("beta must be finite and positive")
        if not 0 <= self.reserve_rent < math.inf:
            raise ValueError("reserve_rent must be finite and non-negative")
        if not math.isfinite(self.outside_utility):
            raise ValueError("outside_utility must be finite")
        if len({z.id for z in self.zones}) != len(self.zones):
            raise ValueError("zone ids must be unique")
        if len({b.id for b in self.bidders}) != len(self.bidders):
            raise ValueError("bidder ids must be unique")

    @property
    def zone_ids(self) -> list[str]:
        return [z.id for z in self.zones]

    @property
    def bidder_ids(self) -> list[str]:
        return [b.id for b in self.bidders]

    def bid_matrix(self) -> np.ndarray:
        """(n_bidders, n_zones) bids."""
        return np.array([[bid(b, z) for z in self.zones] for b in self.bidders],
                        dtype=float)

    def shares(self, rents: Sequence[float]) -> np.ndarray:
        """Logit location shares (n_bidders, n_zones) at the given rents.

        An outside option (utility ``outside_utility``) absorbs demand priced
        out of the zonal market, so rents can clear even when total demand
        exceeds total supply.
        """
        rents = np.asarray(rents, dtype=float)
        if rents.shape != (len(self.zones),):
            raise ValueError("rents must have one value per zone")
        util = self.beta * (self.bid_matrix() - rents[None, :])
        outside = np.full((util.shape[0], 1), self.outside_utility)
        return _softmax_rows(np.hstack([util, outside]))[:, :-1]

    def _allocate(self, demand: np.ndarray) -> np.ndarray:
        supply = np.array([z.supply for z in self.zones], dtype=float)
        zone_demand = demand.sum(axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            scale = np.where(zone_demand > supply, supply / zone_demand, 1.0)
        return demand * scale[None, :]

    def _consumer_surplus(self, rents: np.ndarray) -> float:
        util = self.beta * (self.bid_matrix() - rents[None, :])
        outside = np.full((util.shape[0], 1), self.outside_utility)
        demand = np.array([b.demand for b in self.bidders], dtype=float)
        return float(np.sum(demand * _logsumexp(np.hstack([util, outside]), axis=1)
                            / self.beta))

    def discrete_choice(self, rents: Sequence[float] | None = None) -> np.ndarray:
        """Capacity-limited allocation at fixed (exogenous) rents."""
        if rents is None:
            rents = [z.base_rent for z in self.zones]
        shares = self.shares(rents)
        demand = np.array([b.demand for b in self.bidders], dtype=float)[:, None] * shares
        return self._allocate(demand)

    def clear(self, step: float = 1.0, max_iter: int = 1000,
              tol: float = 1e-6) -> BidRentResult:
        """Tatonnement on zonal rents until excess demand is negligible."""
        if not 0 < step <= 1e6:
            raise ValueError("step must lie in (0, 1e6]")
        supply = np.array([z.supply for z in self.zones], dtype=float)
        demand_total = np.array([b.demand for b in self.bidders], dtype=float)
        rents = np.full(len(self.zones), self.reserve_rent, dtype=float)
        excess = np.zeros_like(rents)
        converged = False
        it = 0
        for it in range(1, max_iter + 1):
            shares = self.shares(rents)
            demand = demand_total[:, None] * shares
            zone_demand = demand.sum(axis=0)
            with np.errstate(divide="ignore", invalid="ignore"):
                excess = np.where(supply > 0, (zone_demand - supply) / supply, 0.0)
            # A rent at the reserve cannot fall further: that is a boundary
            # equilibrium, not a failure to converge.
            at_floor = (rents <= self.reserve_rent + 1e-12) & (excess < 0)
            check = np.where(at_floor, 0.0, excess)
            if np.max(np.abs(check)) < tol:
                converged = True
                break
            rents = np.maximum(self.reserve_rent, rents + step * excess)

        shares = self.shares(rents)
        demand = demand_total[:, None] * shares
        zone_demand = demand.sum(axis=0)
        with np.errstate(divide="ignore", invalid="ignore"):
            excess = np.where(supply > 0, (zone_demand - supply) / supply, 0.0)
        allocated = self._allocate(demand)
        allocated_zone = allocated.sum(axis=0)

        exo_rents = np.array([z.base_rent for z in self.zones], dtype=float)
        exo_alloc = self.discrete_choice(exo_rents)
        exo_cs = self._consumer_surplus(exo_rents)
        endo_cs = self._consumer_surplus(rents)
        rent_gap = rents - exo_rents
        exogenous = {
            "rents": {z.id: float(r) for z, r in zip(self.zones, exo_rents, strict=True)},
            "allocation": {
                b.id: {z.id: float(exo_alloc[g, i])
                       for i, z in enumerate(self.zones)}
                for g, b in enumerate(self.bidders)
            },
            "rent_gap": {z.id: float(rent_gap[i]) for i, z in enumerate(self.zones)},
            "allocation_shift_plots": float(np.abs(allocated - exo_alloc).sum() / 2.0),
            "consumer_surplus_endogenous": endo_cs,
            "consumer_surplus_exogenous": exo_cs,
            "consumer_surplus_delta": endo_cs - exo_cs,
            "zones_revalued": [z.id for i, z in enumerate(self.zones)
                               if rent_gap[i] > 0],
            "zones_devalued": [z.id for i, z in enumerate(self.zones)
                               if rent_gap[i] < 0],
        }
        return BidRentResult(
            rents={z.id: float(rents[i]) for i, z in enumerate(self.zones)},
            allocation={
                b.id: {z.id: float(allocated[g, i])
                       for i, z in enumerate(self.zones)}
                for g, b in enumerate(self.bidders)
            },
            bids={
                b.id: {z.id: float(bid(b, z)) for z in self.zones}
                for b in self.bidders
            },
            zone_demand={z.id: float(zone_demand[i]) for i, z in enumerate(self.zones)},
            excess_demand={z.id: float(excess[i]) for i, z in enumerate(self.zones)},
            iterations=it,
            converged=converged,
            consumer_surplus=endo_cs,
            rent_revenue=float(np.sum(rents * allocated_zone)),
            exogenous=exogenous,
        )


def clear_market(zones: Sequence[Zone], bidders: Sequence[Bidder],
                 beta: float = 0.6, reserve_rent: float = 0.0,
                 outside_utility: float = 0.0,
                 step: float = 1.0, max_iter: int = 1000,
                 tol: float = 1e-6) -> BidRentResult:
    """Convenience wrapper around :meth:`LandMarket.clear`."""
    return LandMarket(zones=zones, bidders=bidders, beta=beta,
                      reserve_rent=reserve_rent,
                      outside_utility=outside_utility).clear(
        step=step, max_iter=max_iter, tol=tol)
