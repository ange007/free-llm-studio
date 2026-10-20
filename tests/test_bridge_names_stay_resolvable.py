"""Every global `bridge.py` exposes after import stays resolvable, with the same kind, while code moves out of it.

`bridge.py` is the one namespace the events loop, `goal-watch.py` (which loads the file itself) and the old-style tests
reach names through (`rigcore/_legacy.py`, the star re-exports, `moves.json` forwarding). A move that drops a name from
`__all__`, or a cleanup that deletes a "dead" one, breaks a caller that only fails at runtime in the loop. This pins the
1,307 names measured on the module `tests/conftest.load_bridge` returns (function / class / module / value) at bridge slim 1;
the 20 names that slice deleted on purpose (dead: CARD_ANSWERS, card_answered, resend_card, LEFT_WORK_JUNK, TEST_GREEN,
TEST_RED, _THINK, _SHOT_SEEN; unread imports: shlex, shutil, fnmatch, timezone, _ROOM_UNREADABLE and seven `_rigcore_*`
aliases) are not in the list. Slice 3 removed on purpose: TIER_HINTS and its loop variables, `_tier_pattern` and `maybe_sweep_parked_rooms`
(no reader), and the 22 names of the Telegram command, callback and access modules that no test, `goal-watch.py`, `conv-retire.py` or
`mcp-health.py` reads (the bridge now imports `handle`, `handle_callback`, `inbound_thread` and `allowed_users` from them by name, not `*`).
A later slice that removes a name on purpose removes it from the list in the same commit,
which is the review of that removal.
"""
import json
import os
import types

import conftest

NAMES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bridge-global-names.json")


def _kind(value):
    if isinstance(value, types.ModuleType):
        return "module"
    if isinstance(value, type):
        return "class"
    return "function" if callable(value) else "value"


def test_every_pinned_bridge_global_still_resolves_with_the_same_kind(tmp_path):
    with open(NAMES, encoding="utf-8") as handle:
        pinned = json.load(handle)
    module, _router = conftest.load_bridge(tmp_path)
    missing = sorted(name for name in pinned if not hasattr(module, name))
    assert not missing, "bridge globals that no longer resolve (a move dropped them from __all__, or a cleanup deleted them): %s" % missing
    changed = sorted("%s: %s -> %s" % (name, kind, _kind(getattr(module, name))) for name, kind in pinned.items()
                     if _kind(getattr(module, name)) != kind)
    assert not changed, "bridge globals that changed kind: %s" % changed


def test_the_names_the_events_loop_and_goal_watch_call_are_pinned():
    with open(NAMES, encoding="utf-8") as handle:
        pinned = json.load(handle)
    for name in ("events_loop", "hook_server", "telegram_loop", "main", "stall_watch", "drive_cards", "take_reviews",
                 "auto_merge_pass", "adopt_rooms", "may_start", "report_finished", "send_card", "nudge_silent_finish"):
        assert pinned.get(name) == "function", name
