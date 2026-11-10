"""One table of room statuses (2026-11-10): `rigcore.common.places` owns every named set of canvas `execution_status` words.

Before this, thirteen modules wrote their own tuples by hand and they disagreed. The owner decided each disagreement on 2026-11-10
(`test_the_owner_decisions_hold` pins the answers):
- `paused` holds its project place until it is stale (`SILENT_STATES`) and is live on the state pages too (`LIVE_ON_PANEL`);
- `stuck` RELEASES the project place at once (`RELEASED_STATES`: not `HOLD_STATES`, not `BUSY_FOR_DISPATCH`); it keeps its branch and record;
- `starting`, `waiting_for_confirmation` and `idle` hold the project place and are live everywhere, and none counts as working right now
  (`WORKING_STATES`, `BUSY_NOW`: `running` only).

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
    assert knobs.BUSY_STATES == ("running", "starting", "idle", "paused", "waiting_for_confirmation")
    assert knobs.TROUBLED_STATES == ("error",)
    assert states.LIVE_STATUSES == ("running", "starting", "idle", "paused", "waiting_for_confirmation")
    assert states.RUNS_STATUSES == ("running", "idle")
    assert states.ACTIVE_STATUSES == ("running", "starting", "idle", "waiting_for_confirmation")
    assert states.FAILED_STATUSES == ("error", "stuck")
    assert states.BUSY_STATUSES == ("running",)
    assert places.WORKING_STATES == ("running",)
    assert places.ALIVE_ON_PANEL == ("running", "starting", "idle", "paused", "waiting_for_confirmation")
    assert places.SETTLED_STATES == ("finished", "error", "stuck", "deleting", "paused")
    assert places.LEFT_RUNNING == ("finished", "error", "stuck", "paused")
    assert places.ENDED_STATES == ("finished", "deleted", "deleting")
    assert places.CLOSABLE_STATES == ("error", "paused")
    assert places.STALE_ENDABLE == ("paused", "idle", "finished", "error")


def _sets_of(status):
    """The names of the `places` sets a status is in."""
    names = ("HOLD_STATES", "RELEASED_STATES", "SILENT_STATES", "LANE_STATES", "WORKING_STATES", "BUSY_NOW", "BUSY_FOR_DISPATCH", "ALIVE_ON_PANEL",
             "LIVE_ON_PANEL", "AWAKE_STATES", "FAILED_STATES", "RESUMABLE_STATES", "HANDS_ON")
    return {n for n in names if status in getattr(places, n)}


def test_the_owner_decisions_hold():
    """Owner, 2026-11-10: paused is live too; stuck releases its place; starting / waiting_for_confirmation / idle hold it, are live everywhere and
    are not working right now. Each status is in exactly these sets."""
    assert _sets_of("paused") == {"SILENT_STATES", "BUSY_FOR_DISPATCH", "ALIVE_ON_PANEL", "LIVE_ON_PANEL", "RESUMABLE_STATES"}
    assert _sets_of("stuck") == {"RELEASED_STATES", "SILENT_STATES", "FAILED_STATES", "RESUMABLE_STATES"}
    assert _sets_of("starting") == {"HOLD_STATES", "BUSY_FOR_DISPATCH", "ALIVE_ON_PANEL", "LIVE_ON_PANEL", "AWAKE_STATES", "HANDS_ON"}
    assert _sets_of("waiting_for_confirmation") == {"HOLD_STATES", "BUSY_FOR_DISPATCH", "ALIVE_ON_PANEL", "LIVE_ON_PANEL", "AWAKE_STATES", "HANDS_ON"}
    assert _sets_of("idle") == {"HOLD_STATES", "SILENT_STATES", "BUSY_FOR_DISPATCH", "ALIVE_ON_PANEL", "LIVE_ON_PANEL", "AWAKE_STATES", "RESUMABLE_STATES"}
    # the readers agree: a stuck room holds no place and no project, a paused one holds until stale, the three others hold
    assert places.holds_place("stuck", {}, None) is False and places.released("stuck", {}, None) is True
    assert places.room_holds("stuck") is False
    assert places.holds_place("paused", {}, None) is True
    for status in ("starting", "waiting_for_confirmation", "idle", "running"):
        assert places.holds_place(status, {}, None) is True and places.room_holds(status) is True
    assert places.room_holds("paused") is True and places.room_holds("paused", stale=True) is False
    assert knobs.BUSY_STATES == places.BUSY_FOR_DISPATCH and "stuck" not in knobs.BUSY_STATES
    assert states.LIVE_STATUSES == places.LIVE_ON_PANEL and "paused" in states.LIVE_STATUSES
    for status in ("starting", "waiting_for_confirmation", "idle", "paused", "stuck"):
        assert status not in places.WORKING_STATES and status not in places.BUSY_NOW and status not in places.LANE_STATES
    assert places.WORKING_STATES == places.BUSY_NOW == places.LANE_STATES == ("running",)


def test_the_disagreements_are_settled():
    assert "paused" in places.BUSY_FOR_DISPATCH and "paused" in places.ALIVE_ON_PANEL and "paused" in places.LIVE_ON_PANEL
    assert "stuck" not in places.BUSY_FOR_DISPATCH and "stuck" not in places.ALIVE_ON_PANEL and "stuck" in places.FAILED_STATES
    assert "starting" in places.BUSY_FOR_DISPATCH and "starting" in places.HOLD_STATES and "starting" not in places.WORKING_STATES
