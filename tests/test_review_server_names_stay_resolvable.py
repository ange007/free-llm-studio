"""Every global `review-server` exposes after import stays resolvable, with the same kind, while code moves out of it.

`review-server` is one namespace the panel's tests (`monkeypatch.setattr(rs, ...)`), `rigcore/panel/*` (through `_legacy_panel.<name>`)
and the hosts' tools reach names through; its moved code comes back in through `from rigcore.panel.<x> import *` and `moves.json`
forwarding. A move that drops a name from a module's `__all__`, or a cleanup that deletes a "dead" one, breaks a caller that only fails
at runtime on the one page that uses it. This pins the 546 names measured on the module `tests/conftest.load_review_server` returns
(function / class / module / value) at review-server slim 1 (9,268 -> 3,100 lines), measured against the same module before the slice
(548 names: the two it deleted on purpose, `BASE_CACHE` and `CHIPS`, had no reader in review-server, rigcore or a test). A later slice
that removes a name on purpose removes it from `review-server-global-names.json` in the same commit, which is the review of that removal.
"""
import json
import os
import types

import conftest

NAMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "review-server-global-names.json")


def _kind(value):
    if isinstance(value, types.ModuleType):
        return "module"
    if isinstance(value, type):
        return "class"
    return "function" if callable(value) else "value"


def test_every_pinned_review_server_global_still_resolves_with_the_same_kind(tmp_path):
    with open(NAMES, encoding="utf-8") as handle:
        pinned = json.load(handle)
    module = conftest.load_review_server(tmp_path)
    missing = sorted(name for name in pinned if not hasattr(module, name))
    assert not missing, "review-server globals that no longer resolve (a move dropped them from __all__, or a cleanup deleted them): %s" % missing
    changed = sorted("%s: %s -> %s" % (name, kind, _kind(getattr(module, name))) for name, kind in pinned.items()
                     if _kind(getattr(module, name)) != kind)
    assert not changed, "review-server globals that changed kind: %s" % changed


def test_the_names_the_handler_and_the_loops_call_are_pinned():
    with open(NAMES, encoding="utf-8") as handle:
        pinned = json.load(handle)
    for name in ("Handler", "serve_tls", "dispatch_task", "dash_rooms", "dash_tasks", "dash_throughput", "task_detail", "tasks",
                 "room_key_action", "room_switch_action", "close_task_by_hand", "add_task_write", "outofsteps_watch_loop",
                 "profile_sweep_loop", "carried_close_loop", "worker_brief", "page", "write_refused", "note_action"):
        assert pinned.get(name) in ("function", "class"), name
