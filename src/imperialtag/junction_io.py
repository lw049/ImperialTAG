"""Shared XML and round-trip helpers for the SUMO and VISSIM junction connectors."""

from __future__ import annotations

import re
from pathlib import Path

from .junction import Junction


def safe_name(name: str) -> str:
    """A file-name-safe stem: no separators or XML/script metacharacters."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(str(name)).name)
    return safe or "junction"


def attr(value) -> str:
    """Escape a value for use inside a double-quoted XML attribute."""
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def fmt(value: float) -> str:
    """Format a number compactly (six significant digits)."""
    return f"{float(value):.6g}"


def element(tag: str, attrs: dict) -> str:
    """One self-closing XML element; ``None`` attributes are omitted."""
    body = "".join(f' {key}="{attr(value)}"' for key, value in attrs.items()
                   if value is not None)
    return f"<{tag}{body}/>"


def document(root: str, children: list[str], attrs: dict | None = None) -> str:
    """A full XML document with indented children and an optional root head."""
    head = "".join(f' {key}="{attr(value)}"' for key, value in (attrs or {}).items())
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<{root}{head}>\n'
            + "\n".join("    " + child for child in children)
            + f"\n</{root}>\n")


def conflict_pairs(junction: Junction) -> list[tuple[str, str]]:
    """Sorted, de-duplicated conflicting approach pairs."""
    ids = {approach.id for approach in junction.approaches}
    pairs = set()
    for approach in junction.approaches:
        for other in approach.conflicting_with:
            if other in ids and other != approach.id:
                pairs.add(tuple(sorted((approach.id, other))))
    return sorted(pairs)


def roundtrip_loss(original: Junction, restored: Junction, *,
                   connector: str, cycle_target: str) -> list[str]:
    """Fields that a connector round-trip rebuilds rather than preserves."""
    losses = []
    by_id = {a.id: a for a in restored.approaches}
    for approach in original.approaches:
        other = by_id.get(approach.id)
        if other is None:
            losses.append(f"approach {approach.id}: missing")
        elif abs(other.saturation_vph - approach.saturation_vph) > 1e-6:
            losses.append(f"approach {approach.id}: saturation_vph "
                          f"{approach.saturation_vph:g} -> {other.saturation_vph:g} "
                          f"(rebuilt from the {connector} default per lane)")
    if original.cycle_s is None:
        losses.append(f"cycle_s: None -> Webster cycle written to the {cycle_target}")
    return losses
