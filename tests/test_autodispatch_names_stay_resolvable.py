"""Every global `rig-autodispatch` exposes after import stays resolvable, with the same kind, while code moves out of it.

`rig-autodispatch` is one namespace the dispatcher's tests (`monkeypatch.setattr(ad, ...)`, `ad.judge_task(...)`), `rigcore/dispatcher/*`
(through `_legacy_dispatcher.<name>`) and the timer's `--dry-run` reach names through; its moved code comes back in through
`from rigcore.dispatcher.<x> import *` and `moves.json` forwarding. A move that drops a name from a module's `__all__`, or a cleanup that
deletes a "dead" one, breaks a caller that only fails at runtime on the one branch that uses it. This pins the names measured on the module
`tests/conftest.load_autodispatch` returns (function / class / module / value) before the first slice moved anything. A slice that removes a name
on purpose removes it from `autodispatch-global-names.json` in the same commit, which is the review of that removal.
"""
import json
import os
import types

import conftest

NAMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "autodispatch-global-names.json")


def _kind(value):
    if isinstance(value, types.ModuleType):
        return "module"
    if isinstance(value, type):
        return "class"
    return "function" if callable(value) else "value"


def test_every_pinned_autodispatch_global_still_resolves_with_the_same_kind(tmp_path):
    with open(NAMES, encoding="utf-8") as handle:
        pinned = json.load(handle)
    module = conftest.load_autodispatch(tmp_path)
    missing = sorted(name for name in pinned if not hasattr(module, name))
    assert not missing, "rig-autodispatch globals that no longer resolve (a move dropped them from __all__, or a cleanup deleted them): %s" % missing
    changed = sorted("%s: %s -> %s" % (name, kind, _kind(getattr(module, name))) for name, kind in pinned.items()
                     if _kind(getattr(module, name)) != kind)
    assert not changed, "rig-autodispatch globals that changed kind: %s" % changed


def test_the_names_the_tick_and_its_tests_call_are_pinned():
    with open(NAMES, encoding="utf-8") as handle:
        pinned = json.load(handle)
    for name in ("main", "run", "judge_task", "project_usable", "pick_after_split", "pick_with_lane_gate", "budget_ok", "lane_chain",
                 "dispatch_lane", "dispatch", "panel_get", "panel_token", "say_line", "tell", "hold_code", "rank", "project_locks",
                 "scheduler_failure_streak", "same_task_cooloff", "scout_complete_for", "split_complete_for", "read_state",
                 "write_state", "write_last"):
        assert pinned.get(name) == "function", name
