"""Tests for the plugin registry and entry-point loading."""

import pytest

from imperialtag import plugins
from imperialtag.plugins import HOOKS, Plugin


@pytest.fixture(autouse=True)
def clean_registry():
    plugins.reset()
    yield
    plugins.reset()


def _fn(value=1):
    return value


class _FakeEntryPoint:
    """Stand-in for importlib.metadata.EntryPoint with just name and load()."""

    def __init__(self, name, target):
        self.name = name
        self._target = target

    def load(self):
        if isinstance(self._target, Exception):
            raise self._target
        return self._target


def test_hooks_include_core_points():
    assert {"demand", "assignment", "appraisal", "export"} <= set(HOOKS)


def test_register_returns_plugin_and_get_finds_it():
    plugin = plugins.register("fare", "demand", _fn, version="1.2",
                              description="fare model", priority=5)
    assert isinstance(plugin, Plugin)
    assert plugin.version == "1.2" and plugin.description == "fare model"
    assert plugins.get("demand", "fare") is plugin
    assert plugins.get("demand") is plugin
    assert plugins.get("demand", "missing") is None


def test_available_orders_by_hook_then_priority_then_name():
    plugins.register("low", "demand", _fn, priority=0)
    plugins.register("high", "demand", _fn, priority=10)
    plugins.register("tie-b", "demand", _fn, priority=10)
    plugins.register("exporter", "export", _fn)
    assert [p.name for p in plugins.available()] == ["high", "tie-b", "low", "exporter"]
    assert [p.name for p in plugins.available("demand")] == ["high", "tie-b", "low"]


def test_duplicate_rejected_unless_replace():
    plugins.register("fare", "demand", _fn)
    with pytest.raises(ValueError):
        plugins.register("fare", "demand", _fn)
    replaced = plugins.register("fare", "demand", _fn, priority=3, replace=True)
    assert plugins.get("demand", "fare") is replaced
    assert plugins.get("demand", "fare").priority == 3


def test_unknown_hook_rejected():
    with pytest.raises(ValueError):
        plugins.register("x", "not-a-hook", _fn)


def test_empty_name_rejected():
    with pytest.raises(ValueError):
        plugins.register("", "demand", _fn)
    with pytest.raises(ValueError):
        plugins.register("   ", "demand", _fn)


def test_unregister_counts_removed():
    plugins.register("a", "demand", _fn)
    plugins.register("a", "export", _fn)
    plugins.register("b", "export", _fn)
    assert plugins.unregister("a", "demand") == 1
    assert plugins.unregister("a", "demand") == 0
    assert plugins.unregister("a") == 1
    assert plugins.unregister("b") == 1
    assert plugins.available() == []


def test_load_entry_points_registers_plugin_and_factory(monkeypatch):
    direct = Plugin("direct", "export", _fn)
    factory = Plugin("factory", "demand", _fn, priority=2)
    groups = []

    def fake_entry_points(*, group):
        groups.append(group)
        return [_FakeEntryPoint("direct", direct),
                _FakeEntryPoint("factory", lambda: factory)]

    monkeypatch.setattr(plugins.metadata, "entry_points", fake_entry_points)
    loaded = plugins.load_entry_points()
    assert groups == ["imperialtag.plugins"]
    assert [p.name for p in loaded] == ["direct", "factory"]
    assert plugins.get("export", "direct") is direct
    assert plugins.get("demand", "factory") is factory


def test_load_entry_points_custom_group(monkeypatch):
    groups = []
    monkeypatch.setattr(plugins.metadata, "entry_points",
                        lambda *, group: groups.append(group) or [])
    assert plugins.load_entry_points("my.plugins") == []
    assert groups == ["my.plugins"]


def test_broken_entry_points_skipped(monkeypatch):
    good = Plugin("good", "appraisal", _fn)
    entries = [
        _FakeEntryPoint("raises", RuntimeError("boom")),
        _FakeEntryPoint("not-a-plugin", lambda: object()),
        _FakeEntryPoint("bad-hook", Plugin("bad-hook", "nope", _fn)),
        _FakeEntryPoint("good", good),
    ]
    monkeypatch.setattr(plugins.metadata, "entry_points", lambda *, group: entries)
    loaded = plugins.load_entry_points()
    assert [p.name for p in loaded] == ["good"]
    assert plugins.get("appraisal") is good


def test_reset_clears_registry():
    plugins.register("a", "demand", _fn)
    plugins.register("b", "export", _fn)
    plugins.reset()
    assert plugins.available() == []


def test_get_returns_none_for_empty_hook():
    assert plugins.get("assignment") is None


def test_appraisal_hook_is_consulted(toy_scenario):
    from imperialtag.model import run_model

    plugins.reset()
    try:
        plugins.register("test-hook", "appraisal",
                         lambda scenario, appraisal: {"bcr": appraisal["npv"]["bcr"]})
        plugins.register("broken-hook", "appraisal", lambda scenario, appraisal: 1 / 0)
        run = run_model(toy_scenario, use_osm=False)
        out = run["appraisal"]["plugins"]
        assert out["test-hook"]["bcr"] == run["appraisal"]["npv"]["bcr"]
        assert "ZeroDivisionError" in out["broken-hook"]["error"]
    finally:
        plugins.reset()
