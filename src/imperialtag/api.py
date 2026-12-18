"""Stable public API for ImperialTAG.

This module is the supported import surface.  It follows semantic versioning
with the package: a name is deprecated for at least one minor release before it
is removed at the next major, and deprecations emit a ``DeprecationWarning``
(see ``docs/API.md``).  Everything not re-exported here is internal and may
change between minor releases.
"""

from __future__ import annotations

from . import __version__, plugins
from .carbon import carbon_summary
from .config import (apply_overrides, load_scenario, normalise_scenario,
                     save_scenario, validate_scenario)
from .exports import (csv_bundle, docx_export, export_formats, html_export,
                      json_export, pdf_export, pptx_export, zip_bundle)
from .model import run_model
from .params import provenance
from .portfolio import compare_options, efficient_frontier, option_record
from .reporting import assemble_result, write_outputs
from .uncertainty import (bespoke_scenarios, proportionality_assessment,
                          scenario_set)
from .vfm import vfm_rating, vfm_summary

API_VERSION = "1.0"

__all__ = [
    "API_VERSION", "__version__", "describe", "plugins",
    # scenario documents
    "load_scenario", "save_scenario", "normalise_scenario", "validate_scenario",
    "apply_overrides",
    # the appraisal pipeline
    "run_model", "assemble_result", "write_outputs",
    # exports
    "csv_bundle", "json_export", "html_export", "zip_bundle", "pptx_export",
    "docx_export", "pdf_export", "export_formats",
    # analysis blocks
    "carbon_summary", "vfm_rating", "vfm_summary", "provenance",
    "proportionality_assessment", "bespoke_scenarios", "scenario_set",
    "option_record", "compare_options", "efficient_frontier",
]


def describe() -> dict:
    """API version, package version and the exported names."""
    return {"api_version": API_VERSION, "package_version": __version__,
            "exports": sorted(name for name in __all__ if name != "describe")}
