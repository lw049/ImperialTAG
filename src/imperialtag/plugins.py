"""Plugin registry: named extension points for ImperialTAG hooks.

Third-party packages expose plugins through the ``imperialtag.plugins``
entry-point group; the built-in hooks are demand, assignment, appraisal and
export.
"""

from __future__ import annotations

from dataclasses import dataclass
from importlib import metadata
from typing import Any, Callable

HOOKS: tuple[str, ...] = ("demand", "assignment", "appraisal", "export")


@dataclass(frozen=True)
class Plugin:
    """One registered extension: a named callable bound to a hook."""

    name: str
    hook: str
    func: Callable[..., Any]
    version: str = "0"
    description: str = ""
    priority: int = 0


_REGISTRY: dict[tuple[str, str], Plugin] = {}


def _put(plugin: Plugin, replace: bool) -> Plugin:
    """Validate and store a plugin, rejecting a duplicate hook/name unless replace."""
    if not plugin.name or not plugin.name.strip():
        raise ValueError("plugin name must be non-empty")
    if plugin.hook not in HOOKS:
        raise ValueError(f"unknown hook {plugin.hook!r}, expected one of {HOOKS}")
    if not callable(plugin.func):
        raise TypeError("plugin func must be callable")
    key = (plugin.hook, plugin.name)
    if key in _REGISTRY and not replace:
        raise ValueError(f"plugin {plugin.name!r} already registered for hook {plugin.hook!r}")
    _REGISTRY[key] = plugin
    return plugin


def register(name: str, hook: str, func: Callable[..., Any], *, version: str = "0",
             description: str = "", priority: int = 0,
             replace: bool = False) -> Plugin:
    """Register a plugin, rejecting a duplicate hook/name unless replace is set."""
    return _put(Plugin(name, hook, func, version, description, priority), replace)


def unregister(name: str, hook: str | None = None) -> int:
    """Remove plugins matching name (and hook), returning how many were removed."""
    keys = [key for key in _REGISTRY if key[1] == name and (hook is None or key[0] == hook)]
    for key in keys:
        del _REGISTRY[key]
    return len(keys)


def available(hook: str | None = None) -> list[Plugin]:
    """Registered plugins sorted by hook, then priority (high first) and name."""
    return sorted(
        (p for p in _REGISTRY.values() if hook is None or p.hook == hook),
        key=lambda p: (p.hook, -p.priority, p.name),
    )


def get(hook: str, name: str | None = None) -> Plugin | None:
    """The named plugin, or the highest-priority plugin registered on hook."""
    if name is not None:
        return _REGISTRY.get((hook, name))
    plugins = available(hook)
    return plugins[0] if plugins else None


def load_entry_points(group: str = "imperialtag.plugins") -> list[Plugin]:
    """Load and register plugins from entry points, skipping broken ones."""
    loaded: list[Plugin] = []
    for entry in metadata.entry_points(group=group):
        try:
            plugin = entry.load()
            if not isinstance(plugin, Plugin):
                plugin = plugin()
            if not isinstance(plugin, Plugin):
                continue
            _put(plugin, replace=True)
        except Exception:
            continue
        loaded.append(plugin)
    return loaded


def reset() -> None:
    """Clear the registry (tests only)."""
    _REGISTRY.clear()
