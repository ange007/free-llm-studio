"""The test shim of the model planner's split (design 4.3 of docs/research/2026-10-12-model-plan-split-design.md) and the ratchet on its exit.

`conftest.load_model_plan` returns the launcher module as a forwarding module (`conftest._PlannerModule`, the way `bridge.py` forwards to
rigcore). Code that has moved into `modelplan/` is re-exported into the launcher, and the code still there calls a moved name by that
re-exported binding while the moved code calls it through its owner module, so a patch has to reach both. What is held here:

  * `setattr` writes the launcher global and the owner module; an import binding of the package (`plan_limits`, ...) is written into every
    package module that holds it; a name in neither raises (a stub nothing reads); `getattr` falls back to the package;
  * a planner is loaded fresh: no run singleton of one test is seen by the next;
  * the two directories the launcher puts on `sys.path` before it can import the package are the ones `modelplan.settings` names;
  * the shim-exit ratchet: the number of places in the tests that assign to or monkeypatch a name of the planner module. Each is a patch the
    shim has to forward; S13 rewrites them to patch the owner module and the number reaches zero, so it may only fall
    (tests/modelplan-shim-ratchet.json; lower it in the commit that removes a site, never raise it).
"""
import ast
import json
import os
import re
import sys
import types

import pytest

import conftest

TESTS = os.path.dirname(os.path.abspath(__file__))
RATCHET = os.path.join(TESTS, "modelplan-shim-ratchet.json")
LITELLM = conftest.GATEWAY_DIR


def _scratch(monkeypatch, moves, **modules):
    monkeypatch.setattr(conftest, "_modelplan_moves", lambda: dict(moves))
    for key in [k for k in sys.modules if k.startswith("modelplan.")]:
        monkeypatch.delitem(sys.modules, key)
    launcher = types.ModuleType("launcher")
    launcher.__class__ = conftest._PlannerModule
    for key, mod in modules.items():
        monkeypatch.setitem(sys.modules, "modelplan." + key, mod)
    return launcher


def _module(**names):
    mod = types.ModuleType("owner")
    mod.__dict__.update(names)
    return mod


def test_a_patch_of_a_moved_name_reaches_the_launcher_and_the_owner(monkeypatch):
    quota = _module(spent_quotas="real")
    launcher = _scratch(monkeypatch, {"spent_quotas": "quota"}, quota=quota)
    launcher.spent_quotas = "re-exported"                             # what `from modelplan.quota import *` leaves
    launcher.spent_quotas = "stub"
    assert launcher.__dict__["spent_quotas"] == "stub" and quota.spent_quotas == "stub"
    monkeypatch.setattr(launcher, "spent_quotas", "second")           # monkeypatch reads the old value, then sets through the shim
    assert quota.spent_quotas == "second"


def test_an_import_binding_of_the_package_is_patched_in_every_module_that_holds_it(monkeypatch):
    first, second, other = _module(plan_limits="real"), _module(plan_limits="real"), _module(unrelated=1)
    launcher = _scratch(monkeypatch, {}, quota=first, scoring=second, rows=other)
    launcher.plan_limits = "real"
    launcher.plan_limits = None
    assert first.plan_limits is None and second.plan_limits is None and not hasattr(other, "plan_limits")
    launcher.plan_limits = "real"                                     # putting it back reaches them again
    assert first.plan_limits == "real" and second.plan_limits == "real"


def test_a_name_that_nothing_defines_is_refused(monkeypatch):
    launcher = _scratch(monkeypatch, {"known": "quota"}, quota=_module(known=1))
    launcher.__dict__["here"] = 1                                      # a name the launcher has
    with pytest.raises(AttributeError):
        launcher.nowhere = 1                                           # in neither the launcher nor the package: a stub nothing reads
    with pytest.raises(AttributeError):
        monkeypatch.setattr(launcher, "nowhere", 1)
    launcher.here = 2                                                  # a name the launcher has may be assigned
    assert launcher.here == 2
    launcher.known = 5                                                 # a moved name the launcher has not been given is owned by the package
    assert sys.modules["modelplan.quota"].known == 5
    monkeypatch.setitem(conftest.REMOVED_FROM_THE_PLANNER, "gone", "somewhere else")
    with pytest.raises(AttributeError, match="somewhere else"):
        launcher.gone = 1


def test_getattr_falls_back_to_the_package(monkeypatch):
    launcher = _scratch(monkeypatch, {"only_there": "quota"}, quota=_module(only_there="value"))
    assert launcher.only_there == "value"
    with pytest.raises(AttributeError):
        launcher.nothing


def test_a_planner_is_loaded_fresh_each_time(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    first = conftest.load_model_plan(tmp_path / "a")
    package = os.path.join(LITELLM, "modelplan")
    if not os.path.isfile(os.path.join(package, "state.py")):
        pytest.skip("modelplan.state does not exist yet (design S3: settings, state and stores move)")
    state = sys.modules["modelplan.state"]
    state.BOOKED["leak"] = 1
    state.reset()
    assert state.BOOKED == {}
    state.BOOKED["leak"] = 1
    second = conftest.load_model_plan(tmp_path / "b")
    assert sys.modules["modelplan.state"] is not state, "the package is imported again for a new planner"
    assert sys.modules["modelplan.state"].BOOKED == {} and first is not second


def test_every_moved_name_is_reached_through_the_shim(tmp_path):
    """For each name in moves.json: assigning it on the loaded planner lands in its owner module (and is undone with the module)."""
    moves = conftest._modelplan_moves()
    if not moves:
        pytest.skip("nothing has moved yet")
    module = conftest.load_model_plan(tmp_path)
    for name in sorted(moves)[:60]:
        owner = sys.modules.get("modelplan." + moves[name])
        assert owner is not None and name in vars(owner), "%s is not in modelplan.%s" % (name, moves[name])
        before = getattr(module, name)
        assert before is vars(owner)[name], "the launcher's %s is not the owner's: the re-export is missing" % name
        sentinel = object()
        setattr(module, name, sentinel)
        assert vars(owner)[name] is sentinel and module.__dict__[name] is sentinel
        setattr(module, name, before)


def _directories_named_by(path, names):
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    found = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names:
            found[node.targets[0].id] = ast.literal_eval(node.value)
    return found


def test_the_launchers_bootstrap_directories_are_those_of_settings():
    """The launcher writes `/etc/litellm` and `/usr/local/lib/free-llm` into its `sys.path` line because `modelplan.settings` cannot be
    imported before they are on the path; the two must stay the same strings."""
    with open(os.path.join(LITELLM, "model-plan"), encoding="utf-8") as fh:
        text = fh.read()
    line = next(row for row in text.splitlines() if row.startswith("sys.path[0:0]"))
    quoted = re.findall(r'"(/[^"]+)"', line)
    settings = os.path.join(LITELLM, "modelplan", "settings.py")
    if not os.path.isfile(settings):
        assert quoted == ["/etc/litellm", "/usr/local/lib/free-llm"]
        return
    named = _directories_named_by(settings, {"LITELLM_DIR", "LIB_DIR"})
    assert quoted == [named["LITELLM_DIR"], named["LIB_DIR"]]


# ---------------------------------------------------------------------------------------------------- the ratchet

def _files_that_load_the_planner():
    for name in sorted(os.listdir(TESTS)):
        if name.endswith(".py") and name not in ("conftest.py", os.path.basename(__file__)):
            path = os.path.join(TESTS, name)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            if "load_model_plan" in text:
                yield name, text


def patch_sites(text):
    """The places in one test file's text that assign to, or monkeypatch, a name of the planner module: `module.X = ...`,
    `monkeypatch.setattr(module, "X", ...)`, `setattr(module, "X", ...)`. The receiver is a name the file binds from `load_model_plan`
    (or `module`, `planner`, `plan`, `mp`, the names the helpers return it under)."""
    receivers = {"module", "planner", "plan", "mp"}
    for found in re.finditer(r"^\s*(\w+)\s*=\s*(?:conftest\.)?load_model_plan\(", text, re.M):
        receivers.add(found.group(1))
    names = "|".join(sorted(receivers))
    assign = re.compile(r"(?<![\w.])(?:%s)\.[A-Za-z_]\w*\s*=(?!=)" % names)
    setter = re.compile(r"setattr\(\s*(?:%s)\s*,\s*[\"'][A-Za-z_]\w*[\"']" % names)
    return sum(len(assign.findall(row)) + len(setter.findall(row)) for row in text.splitlines()
               if not row.lstrip().startswith("#"))


def test_the_patch_site_scan_bites():
    text = ("module = conftest.load_model_plan(tmp_path)\n"
            "module.eligible = lambda *a: 1\n"
            "monkeypatch.setattr(module, \"notify_warn\", stub)\n"
            "module.gateway_store.CONFIG = 'x'\n"            # a sub-object's attribute: not the planner's name
            "assert module.x == 1\n"
            "# module.commented = 1\n"
            "setattr(module, 'late', 2)\n")
    assert patch_sites(text) == 3


def test_the_shim_exit_count_only_falls():
    total = sum(patch_sites(text) for _name, text in _files_that_load_the_planner())
    with open(RATCHET, encoding="utf-8") as fh:
        ratchet = json.load(fh)
    assert total <= ratchet["max"], (
        "%d places in the tests patch a name of the planner module, over the ratchet (%d): patch the module that owns the name "
        "(`modelplan.<owner>`) in a new test, and never raise tests/modelplan-shim-ratchet.json" % (total, ratchet["max"]))
    assert total >= ratchet["max"], (
        "the count fell to %d: lower \"max\" in tests/modelplan-shim-ratchet.json to %d, so it cannot rise again" % (total, total))
