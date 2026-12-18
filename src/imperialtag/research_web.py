"""Standalone research web UI for the CIVE70120 modules.

Serves an Imperial-branded page from ``static/research`` and a small JSON API:

* ``GET  /api/health``
* ``GET  /api/research/meta``
* ``POST /api/research/abm``          -- six-dimension matrix + tour emissions
* ``POST /api/research/bid-rent``     -- endogenous land-market clearing
* ``POST /api/research/governance``   -- Flyvbjerg profile + Five Case matrix
* ``POST /api/research/validation``   -- GEH counts, TfL bus-delay benchmark, capacity
* ``POST /api/research/junction``     -- signal timing, queues, bus, crossing, conflicts
* ``POST /api/research/safety``       -- EB before-after, near misses, casualty risk
* ``POST /api/research/observations`` -- observed-data schema normalisation
* ``POST /api/research/cycling``     -- latent cycling demand

The main ImperialTAG web app is untouched: this server only adds new files.
Run it with ``python -m imperialtag.research_cli serve`` or
``python -m imperialtag.research_web``.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from .bid_rent import Bidder, Zone, clear_market
from .cycling import latent_cycling_demand
from .flyvbjerg_audit import (FAILURE_MODES_BY_MODE, FIVE_CASES,
                             GOVERNANCE_ITEMS, STAGES, governance_gaps,
                             governance_matrix, profile_forecast)
from .http_common import JsonHandlerMixin, discard_body, is_local_host, writes_allowed
from .junction import analyse_junction, junction_from_dict
from .observations import normalise_observations
from .safety import safety_report
from .tour_abm import (DIMENSION_INDICATORS, FOUR_STAGE_BASELINE, POLLUTANTS,
                       SIX_DIMENSIONS, TourLeg, abm_od_matrix,
                       allocate_household_tours, compare_tour_vs_trips,
                       evaluate_policy, synthetic_population,
                       validate_population)
from .validation import TFL_BUS_DELAY_FORECAST_MIN, validation_report

STATIC_DIR = Path(__file__).resolve().parent / "static"
RESEARCH_DIR = STATIC_DIR / "research"


# ---------------------------------------------------------------------------
# API implementations (plain functions, imported directly by the tests)
# ---------------------------------------------------------------------------
def meta() -> dict:
    return {
        "dimensions": [
            {
                "key": dim,
                "four_stage_baseline": FOUR_STAGE_BASELINE[dim],
                "indicators": [{"key": k, "label": v}
                               for k, v in DIMENSION_INDICATORS[dim].items()],
            }
            for dim in SIX_DIMENSIONS
        ],
        "pollutants": list(POLLUTANTS),
        "failure_modes": {
            mode: [
                {"key": m.key, "label": m.label, "rank": m.rank,
                 "direction": m.direction, "evidence": m.evidence,
                 "validation_controls": list(m.validation_controls)}
                for m in sorted(modes, key=lambda m: m.rank)
            ]
            for mode, modes in FAILURE_MODES_BY_MODE.items()
        },
        "five_cases": list(FIVE_CASES),
        "stages": list(STAGES),
        "governance_items": [
            {"key": i.key, "label": i.label, "stage": i.stage,
             "cases": list(i.cases), "owner": i.owner, "note": i.note}
            for i in GOVERNANCE_ITEMS
        ],
    }


def _legs(payload: list[dict]) -> list[TourLeg]:
    return [
        TourLeg(purpose=str(leg["purpose"]),
                start_min=float(leg["start_min"]),
                end_min=float(leg["end_min"]),
                distance_km=float(leg["distance_km"]))
        for leg in payload
    ]


def api_abm(payload: dict) -> dict:
    matrix = evaluate_policy(payload.get("policy") or {},
                             payload.get("weights"))
    out: dict = {"matrix": matrix.summary(), "tour": None, "legs": []}
    legs_payload = payload.get("legs") or []
    if legs_payload:
        cmp = compare_tour_vs_trips(_legs(legs_payload))
        out.update({
            "tour": {
                "chained": cmp["chained"].summary(),
                "independent": cmp["independent"].summary(),
                "saved_g": cmp["saved_g"],
                "saved_pct": cmp["saved_pct"],
            },
            "legs": list(cmp["chained"].per_leg),
        })
    zones_payload = payload.get("zones") or []
    if zones_payload:
        if len(zones_payload) > 500:
            raise ValueError("at most 500 zones are accepted")
        population = synthetic_population(zones_payload)
        tours = allocate_household_tours(population)
        od = abm_od_matrix(zones_payload, tours)
        out["population"] = {
            "households": len(population["households"]),
            "people": len(population["people"]),
            "validation": validate_population(population, zones_payload),
        }
        out["tours"] = {purpose: sum(1 for tour in tours if tour["purpose"] == purpose)
                        for purpose in ("commute", "school")}
        out["od"] = {"zones": od["zones"], "tours": od["tours"],
                     "row_totals": od["row_totals"], "col_totals": od["col_totals"]}
    return out


def api_bid_rent(payload: dict) -> dict:
    zones_payload = payload.get("zones") or []
    bidders_payload = payload.get("bidders") or []
    if not zones_payload or not bidders_payload:
        raise ValueError("zones and bidders must both be non-empty")
    # The market is O(zones x bidders x iterations): cap it at the HTTP boundary.
    limit = 200
    if len(zones_payload) > limit or len(bidders_payload) > limit:
        raise ValueError(f"at most {limit} zones and {limit} bidders are accepted")
    zones = [
        Zone(id=str(z.get("id", f"zone-{i}")),
             accessibility=float(z["accessibility"]),
             supply=float(z["supply"]),
             cost=float(z.get("cost", 0.0)),
             base_rent=float(z.get("base_rent", 0.0)))
        for i, z in enumerate(zones_payload)
    ]
    bidders = [
        Bidder(id=str(b.get("id", f"bidder-{i}")),
               wtp_base=float(b["wtp_base"]),
               wtp_access=float(b["wtp_access"]),
               demand=float(b["demand"]))
        for i, b in enumerate(bidders_payload)
    ]
    result = clear_market(
        zones, bidders,
        beta=float(payload.get("beta", 0.6)),
        reserve_rent=float(payload.get("reserve_rent", 0.0)),
        outside_utility=float(payload.get("outside_utility", 0.0)),
        step=float(payload.get("step", 1.0)),
        max_iter=min(max(int(payload.get("max_iter", 1000)), 1), 1_000),
    )
    summary = result.summary()
    summary["allocation"] = result.allocation
    summary["bids"] = result.bids
    return summary


def api_governance(payload: dict) -> dict:
    mode = str(payload.get("transport_mode", "rail"))
    exposure = payload.get("exposure") or None
    profile = profile_forecast(mode, exposure)
    available = payload.get("available")
    return {
        "profile": profile.summary(),
        "matrix": governance_matrix(),
        "gaps": governance_gaps(available) if available is not None else None,
    }


def api_validation(payload: dict) -> dict:
    """Count/GEH validation, TfL bus-delay benchmarking and a capacity screen."""
    report = validation_report(counts=payload.get("counts"),
                               bus_delay=payload.get("bus_delay"),
                               capacities=payload.get("capacities"))
    report["tfl_bus_delay_forecast_min"] = dict(TFL_BUS_DELAY_FORECAST_MIN)
    return report


def api_junction(payload: dict) -> dict:
    """Signal timing, queues, bus, pedestrian and conflict analysis for one junction."""
    data = payload.get("junction", payload)
    return analyse_junction(junction_from_dict(data),
                            bus_share=payload.get("bus_share"),
                            window_h=float(payload.get("window_h", 1.0)))


def api_safety(payload: dict) -> dict:
    """EB before-after, near-miss, casualty-risk and STATS19 analysis."""
    return safety_report(payload)


def api_observations(payload: dict) -> dict:
    """Validate and normalise one observed-data record set."""
    kind = str(payload.get("kind", ""))
    records = payload.get("records") or []
    if not isinstance(records, list):
        raise ValueError("records must be a list of objects")
    return normalise_observations(kind, records)


def api_cycling(payload: dict) -> dict:
    """Latent cycling demand from zone pairs, costs and trip totals."""
    cycle_costs, alternative_costs, trips = {}, {}, {}
    for pair in payload.get("pairs") or []:
        key = (str(pair["origin"]), str(pair["destination"]))
        cycle_costs[key] = float(pair.get("cycle_cost", float("inf")))
        alternative_costs[key] = float(pair.get("alternative_cost", float("inf")))
        trips[key] = float(pair.get("trips", 0.0))
    return latent_cycling_demand(
        payload.get("zones") or [], cycle_costs, alternative_costs, trips,
        lam=float(payload.get("lam", 0.08)),
        quality=float(payload.get("quality", 0.5)))


POST_ROUTES = {
    "/api/research/abm": api_abm,
    "/api/research/bid-rent": api_bid_rent,
    "/api/research/governance": api_governance,
    "/api/research/validation": api_validation,
    "/api/research/junction": api_junction,
    "/api/research/safety": api_safety,
    "/api/research/observations": api_observations,
    "/api/research/cycling": api_cycling,
}


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------
class Handler(JsonHandlerMixin, BaseHTTPRequestHandler):
    server_version = "ImperialTAGResearch/1.0"
    protocol_version = "HTTP/1.1"

    def _error(self, code: int, message: str) -> None:
        self._json(code, {"error": message})

    def _static(self, rel: str) -> None:
        target = (STATIC_DIR / rel).resolve()
        if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
            return self._error(404, f"Static file not found: {rel}")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",
                                                 "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def _discard_chunked(self, limit: int = 2_000_000) -> None:
        """Read and discard a chunked request body (the stdlib does not decode it)."""
        total = 0
        while True:
            line = self.rfile.readline(65536).strip()
            try:
                size = int(line.split(b";")[0], 16)
            except ValueError:
                self.close_connection = True
                return
            if size == 0:
                self.rfile.readline(65536)  # trailer section
                return
            total += size
            if total > limit:
                self.close_connection = True
                return
            self.rfile.read(size)
            self.rfile.read(2)  # CRLF after each chunk

    def _read_json(self, limit: int = 2_000_000) -> dict:
        if self.headers.get("Transfer-Encoding"):
            # Drain the body so the connection stays in sync, then reject it.
            self._discard_chunked(limit)
            raise ValueError("chunked request bodies are not supported")
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            self.close_connection = True
            raise
        if length < 0 or length > limit:
            self.close_connection = True
            raise ValueError("request body too large")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON body: {exc.msg}") from None
        if not isinstance(payload, dict):
            raise ValueError("JSON body must be an object")
        return payload

    def _local_request(self) -> bool:
        """Reject cross-site and non-local Host requests (the API has no login)."""
        host = self.headers.get("Host") or ""
        if not is_local_host(host):
            return False
        origin = self.headers.get("Origin")
        return not origin or origin == f"http://{host}"

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = urlparse(self.path).path
        if not self._local_request():
            return self._error(403, "Non-local request rejected")
        try:
            if path == "/api/health":
                return self._json(200, {"status": "ok"})
            if path == "/api/research/meta":
                return self._json(200, meta())
            if path in ("/", "/index.html"):
                return self._static("research/index.html")
            if path.startswith("/static/"):
                return self._static(path[len("/static/"):])
            return self._error(404, f"Not found: {path}")
        except Exception as exc:  # noqa: BLE001
            return self._error(500, f"{type(exc).__name__}: {exc}")

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        path = urlparse(self.path).path
        if not self._local_request():
            discard_body(self)
            return self._error(403, "Non-local request rejected")
        if not writes_allowed(self.client_address[0],
                              getattr(self.server, "allow_remote_writes", False)):
            discard_body(self)
            return self._error(403, "Remote writes are disabled")
        route = POST_ROUTES.get(path)
        if route is None:
            discard_body(self)  # nothing reads it, and keep-alive would misparse it
            return self._error(404, f"Not found: {path}")
        try:
            payload = self._read_json()
            return self._json(200, route(payload))
        except ValueError as exc:
            return self._error(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            return self._error(500, f"{type(exc).__name__}: {exc}")


def serve(host: str = "127.0.0.1", port: int = 8601,
          open_browser: bool = False, verbose: bool = False,
          allow_remote_writes: bool = False) -> None:
    server = ThreadingHTTPServer((host, port), Handler)
    server.verbose = verbose  # type: ignore[attr-defined]
    server.allow_remote_writes = allow_remote_writes  # type: ignore[attr-defined]
    url = f"http://{host}:{port}/"
    print(f"ImperialTAG research UI running at {url}")
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("Warning: the research UI has no authentication; anyone who can reach "
              "it can run the research tools.")
    print("Press Ctrl+C to stop.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping research UI server.")
    finally:
        server.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="imperialtag.research_web",
                                     description="Serve the research UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8601)
    parser.add_argument("--open", action="store_true", help="open the browser")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    serve(host=args.host, port=args.port, open_browser=args.open,
          verbose=args.verbose)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
