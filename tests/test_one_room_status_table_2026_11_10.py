"""One table of room statuses (2026-11-10): `rigcore.common.places` owns every named set of canvas `execution_status` words.

Before this, thirteen modules wrote their own tuples by hand and they disagreed. The disagreements are kept as they were (each moved name keeps
exactly its members) and named in `places` for what each answers:
- `paused` holds a project for the dispatcher (`BUSY_FOR_DISPATCH`) and is alive on the rooms page (`ALIVE_ON_PANEL`), but is not live on the
  panel's state pages (`LIVE_ON_PANEL`) and holds a place only until it is stale (`SILENT_STATES`, not `HOLD_STATES`);
- `stuck` holds a project for the dispatcher and a place (`HOLD_STATES`), but is not alive on the rooms page and is a failure on the state pages
  (`FAILED_STATES`);
- `starting` is working (`WORKING_STATES`: the panel's card actions and `places.holds_place`) but does not hold a project for the dispatcher;
- `waiting_for_confirmation` holds a project and is working, but is not live on the panel's pages and spends no lane;
- `idle` holds a project and is live on the panel, but is not working (`WORKING_STATES`) nor busy now (`BUSY_NOW`).

The ratchet: no module under rigcore/ except common/places.py assigns a tuple, list or set of canvas statuses to a name (an alias of a
`places` set is fine).
"""
import conftest  # noqa: F401

import ast
import os

import rigcore.common.places as places
import rigcore.dispatcher.knobs as knobs
import rigcore.panel.states as states

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "devtools-stacks", "rig-core", "rigcore")
STATUSES = {"running", "idle", "paused", "stuck", "waiting_for_confirmation", "starting", "finished", "error"}
COMPANIONS = {"deleting", "deleted"}           # the canvas's own words for a room on its way out: they ride along in the same sets


def _status_literal(node):
    """True for a tuple/list/set literal (or `set(...)`/`frozenset(...)`/`tuple(...)` of one) whose items are all status words, at least one a
    canvas status; a `+` of such pieces counts too."""
    if isinstance(node, ast.BinOp):
        return _status_literal(node.left) or _status_literal(node.right)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("set", "frozenset", "tuple", "list") and node.args:
        return _status_literal(node.args[0])
    if not isinstance(node, (ast.Tuple, ast.List, ast.Set)) or not node.elts:
        return False
    words = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return len(words) == len(node.elts) and set(words) <= STATUSES | COMPANIONS and bool(set(words) & STATUSES)


def _offenders():
    found = []
    for dirpath, _dirs, files in os.walk(ROOT):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            if rel == "common/places.py":
                continue
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read(), filename=path)
            for node in ast.walk(tree):
                if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None and _status_literal(node.value):
                    found.append("%s:%d" % (rel, node.lineno))
    return found


def test_no_module_but_places_writes_a_status_set():
    assert _offenders() == [], "a set of room statuses written by hand outside common/places.py - import it from there"


def test_the_ratchet_sees_a_hand_written_set():
    assert _status_literal(ast.parse('X = ("running", "idle")').body[0].value)
    assert _status_literal(ast.parse('X = LIVE + ("waiting_for_confirmation",)').body[0].value)
    assert _status_literal(ast.parse('X = frozenset(["paused"])').body[0].value)
    assert not _status_literal(ast.parse('X = ("paused", "task", "hold")').body[0].value)       # gate names, not statuses
    assert not _status_literal(ast.parse('X = status in ("error", "stuck")').body[0].value)


def test_each_moved_name_keeps_its_members():
    assert knobs.BUSY_STATES == ("running", "idle", "paused", "stuck", "waiting_for_confirmation")
    assert knobs.TROUBLED_STATES == ("error",)
    assert states.LIVE_STATUSES == ("running", "idle")
    assert states.ACTIVE_STATUSES == ("running", "idle", "waiting_for_confirmation")
    assert states.FAILED_STATUSES == ("error", "stuck")
    assert states.BUSY_STATUSES == ("running", "waiting_for_confirmation")
    assert places.WORKING_STATES == ("running", "starting", "waiting_for_confirmation")
    assert places.ALIVE_ON_PANEL == ("running", "idle", "paused", "waiting_for_confirmation")
    assert places.SETTLED_STATES == ("finished", "error", "stuck", "deleting", "paused")
    assert places.LEFT_RUNNING == ("finished", "error", "stuck", "paused")
    assert places.ENDED_STATES == ("finished", "deleted", "deleting")
    assert places.CLOSABLE_STATES == ("error", "paused")
    assert places.STALE_ENDABLE == ("paused", "idle", "finished", "error")


def test_the_disagreements_are_still_what_they_were():
    assert "paused" in places.BUSY_FOR_DISPATCH and "paused" in places.ALIVE_ON_PANEL and "paused" not in places.LIVE_ON_PANEL
    assert "stuck" in places.BUSY_FOR_DISPATCH and "stuck" not in places.ALIVE_ON_PANEL
    assert "starting" in places.WORKING_STATES and "starting" not in places.BUSY_FOR_DISPATCH
