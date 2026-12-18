"""OpenAPI 3.1 description of the ImperialTAG workspace API.

The document describes the versioned ``/api/v1`` surface; the unversioned
``/api`` paths are aliases of the same routes (see ``http_common.api_version_path``).
"""

from __future__ import annotations

import copy

from .api import API_VERSION
from . import __version__

_JSON = {"application/json": {"schema": {"$ref": "#/components/schemas/Result"}}}
_ERRORS = {
    "400": {"$ref": "#/components/responses/BadRequest"},
    "403": {"$ref": "#/components/responses/Forbidden"},
    "404": {"$ref": "#/components/responses/NotFound"},
}
_SLUG = {"name": "slug", "in": "path", "required": True,
         "schema": {"type": "string"}, "description": "Scenario slug"}


def _get(summary: str, tag: str, *, parameters=None, errors: bool = False) -> dict:
    """One GET operation."""
    return {
        "get": {
            "summary": summary, "tags": [tag],
            "parameters": parameters or [],
            "responses": {"200": {"description": "Successful response",
                                  "content": _JSON}, **(_ERRORS if errors else {})},
        }
    }


def _post(summary: str, tag: str, *, errors: bool = True) -> dict:
    """One POST operation with a free-form JSON body."""
    return {
        "post": {
            "summary": summary, "tags": [tag],
            "requestBody": {"required": False, "content": {
                "application/json": {"schema": {"type": "object",
                                                "additionalProperties": True}}}},
            "responses": {"200": {"description": "Successful response",
                                  "content": _JSON}, **(_ERRORS if errors else {})},
        }
    }


_QUERY = {
    "lon": {"name": "lon", "in": "query", "schema": {"type": "number"}},
    "lat": {"name": "lat", "in": "query", "schema": {"type": "number"}},
    "q": {"name": "q", "in": "query", "schema": {"type": "string"}},
    "scenario": {"name": "scenario", "in": "query", "schema": {"type": "string"}},
    "origin": {"name": "origin", "in": "query", "schema": {"type": "string"}},
    "destination": {"name": "destination", "in": "query", "schema": {"type": "string"}},
    "purpose": {"name": "purpose", "in": "query", "schema": {"type": "string"},
                "description": "commute (default), business or leisure"},
    "tool": {"name": "tool", "in": "path", "required": True,
             "schema": {"type": "string"},
             "description": "sifting, switching, abm, bid-rent or flyvbjerg"},
    "job": {"name": "id", "in": "path", "required": True,
            "schema": {"type": "string"}, "description": "Background job id"},
    "run_id": {"name": "id", "in": "path", "required": True,
               "schema": {"type": "string"}, "description": "Saved run id"},
    "scenarios": {"name": "scenarios", "in": "query",
                  "schema": {"type": "string"},
                  "description": "Comma-separated scenario slugs"},
    "budget": {"name": "budget", "in": "query", "schema": {"type": "number"},
               "description": "Capital budget (GBP m) for a package"},
}

SPEC: dict = {
    "openapi": "3.1.0",
    "info": {
        "title": "ImperialTAG workspace API",
        "version": API_VERSION,
        "description": ("Local JSON API of the ImperialTAG web workspace. "
                        f"ImperialTAG {__version__}; MIT licence. The server binds "
                        "localhost by default and rejects non-local Host headers "
                        "and cross-origin writes."),
        "license": {"name": "MIT"},
    },
    "servers": [{"url": "/", "description": "The local workspace server"}],
    "tags": [
        {"name": "appraisal", "description": "Run and read appraisals"},
        {"name": "scenarios", "description": "Scenario documents"},
        {"name": "research", "description": "Research Lab tools"},
        {"name": "data", "description": "Evidence base and places"},
        {"name": "meta", "description": "Health and this document"},
    ],
    "paths": {
        "/api/v1/openapi.json": _get("This OpenAPI document", "meta"),
        "/api/v1/health": _get("Liveness and version", "meta"),
        "/api/v1/data": _get("Cached dataset manifest and status", "data"),
        "/api/v1/scenarios": {
            **_get("List scenarios with cached KPI summaries", "scenarios"),
            **_post("Validate, save, run and export a scenario", "scenarios"),
        },
        "/api/v1/scenarios/{slug}": {
            "delete": {
                "summary": "Delete a user scenario (wlo and sl11 are protected)",
                "tags": ["scenarios"], "parameters": [_SLUG],
                "responses": {"200": {"description": "Deleted", "content": _JSON},
                              **_ERRORS},
            }
        },
        "/api/v1/scenarios/{slug}/clone": {
            **_post("Clone an option to a new slug", "scenarios"),
        },
        "/api/v1/runs": {
            **_get("Saved runs, newest first, optionally for one scenario",
                  "appraisal", parameters=[_QUERY["scenario"]]),
            **_post("Run a scenario with overrides and save the result", "appraisal"),
        },
        "/api/v1/runs/{slug}/{id}": {
            **_get("One saved run with its full result", "appraisal",
                  parameters=[_SLUG, _QUERY["run_id"]], errors=True),
            "delete": {
                "summary": "Delete a saved run", "tags": ["appraisal"],
                "parameters": [_SLUG, _QUERY["run_id"]],
                "responses": {"200": {"description": "Deleted", "content": _JSON},
                              **_ERRORS},
            },
        },
        "/api/v1/portfolio": _get(
            "Compare scenarios as portfolio options (MCDA, totals, staged decision)",
            "appraisal", parameters=[_QUERY["scenarios"], _QUERY["budget"]],
            errors=True),
        "/api/v1/scenario/{slug}": _get(
            "Scenario document plus its full appraisal result", "appraisal",
            parameters=[_SLUG], errors=True),
        "/api/v1/evaluate": _post(
            "Re-run a scenario with slider overrides; "
            "\"async\": true returns a background job (202)", "appraisal"),
        "/api/v1/jobs/{id}": _get(
            "Background appraisal job status, with the result when done",
            "appraisal", parameters=[_QUERY["job"]], errors=True),
        "/api/v1/export/{slug}": _get("ZIP appraisal pack", "appraisal",
                                     parameters=[_SLUG], errors=True),
        "/api/v1/suggest": _get("UK place search, nearest stop and zone lookup", "data",
                               parameters=[_QUERY[k] for k in ("lon", "lat", "q", "scenario")]),
        "/api/v1/derive": _get("Glass-box O-D derivation trace", "appraisal",
                              parameters=[_QUERY[k] for k in
                                          ("scenario", "origin", "destination", "purpose")],
                              errors=True),
        "/api/v1/research/meta": _get("Research Lab metadata", "research"),
        "/api/v1/research/{tool}": {
            **_get("Research Lab tool output for a scenario", "research",
                  parameters=[_QUERY["tool"], _QUERY["scenario"]], errors=True),
            **_post("Run abm, bid-rent or governance on a JSON payload", "research"),
        },
    },
    "components": {
        "schemas": {
            "Result": {"type": "object", "additionalProperties": True,
                       "description": "The appraisal result or tool output; see result.json."},
            "Error": {"type": "object", "required": ["error"],
                      "properties": {"error": {"type": "string"}}},
        },
        "responses": {
            "BadRequest": {"description": "Invalid request",
                           "content": {"application/json": {
                               "schema": {"$ref": "#/components/schemas/Error"}}}},
            "Forbidden": {"description": "Non-local Host or cross-origin write",
                          "content": {"application/json": {
                              "schema": {"$ref": "#/components/schemas/Error"}}}},
            "NotFound": {"description": "Unknown route, scenario or file",
                         "content": {"application/json": {
                             "schema": {"$ref": "#/components/schemas/Error"}}}},
        },
    },
}


def spec() -> dict:
    """A deep copy of the OpenAPI document."""
    return copy.deepcopy(SPEC)
