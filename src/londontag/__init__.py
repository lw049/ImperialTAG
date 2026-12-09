"""Backwards-compatibility shim for the former LondonTAG package.

``londontag`` is now ``imperialtag``; importing the old name re-exports the new
package and aliases its submodules so ``from londontag.config import ...`` keeps
working.
"""

import importlib as _importlib
import sys as _sys

from imperialtag import __version__  # noqa: F401

__all__ = ["__version__"]

for _name in ("cba", "cli", "config", "data_pipeline", "distribution",
              "generalised_cost", "model", "reporting", "sifting", "spatial", "web"):
    _module = _importlib.import_module(f"imperialtag.{_name}")
    _sys.modules[f"londontag.{_name}"] = _module
del _name, _module
