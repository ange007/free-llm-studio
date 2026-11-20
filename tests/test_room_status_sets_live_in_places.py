"""Every set of room statuses is a name of `rigcore.common.places`; a host script never writes its own tuple of them.

docs/TASKS: rig-core-2026-10-07-every-flow-has-one-builder (status sets). The 2026-11-09 batch moved every set into `common.places` and left
three hand copies outside rigcore (`RESUMABLE` in canvas-lane-follow, `LANE_STATES` in rig-autodispatch, review-server's fallback `ROOM_BUSY`);
each one could disagree with the table the bridge and the panel read. This fails when an upper-case name of a host script is bound to a
literal tuple, list or set made only of canvas statuses.
"""
# slot-test: reads every host script
import ast
import os

import conftest

STATUSES = {"running", "idle", "paused", "stuck", "error", "finished", "starting", "waiting_for_confirmation", "deleting", "deleted"}
ROOTS = ("devtools-stacks/host-scripts", "devtools-stacks/studio-bridge", "devtools-stacks/litellm")


def _python(path):
    if path.endswith(".py"):
        return True
    if os.path.splitext(path)[1]:
        return False
    try:
        with open(path, "rb") as handle:
            first = handle.readline(200)
    except OSError:
        return False
    return first.startswith(b"#!") and b"python" in first


def _status_literal(node):
    if not isinstance(node, (ast.Tuple, ast.List, ast.Set)) or not node.elts:
        return False
    words = [e.value for e in node.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return len(words) == len(node.elts) and set(words) <= STATUSES


def hand_copies():
    found = []
    for root in ROOTS:
        for folder, dirs, names in os.walk(os.path.join(conftest.REPO_ROOT, root)):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules")]
            for name in names:
                path = os.path.join(folder, name)
                if not _python(path):
                    continue
                try:
                    with open(path, encoding="utf-8") as handle:
                        tree = ast.parse(handle.read())
                except (OSError, SyntaxError, ValueError):
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Assign) and _status_literal(node.value):
                        for target in node.targets:
                            if isinstance(target, ast.Name) and target.id.isupper():
                                found.append("%s:%d %s" % (os.path.relpath(path, conftest.REPO_ROOT), node.lineno, target.id))
    return found


def test_no_host_script_keeps_its_own_set_of_room_statuses():
    assert hand_copies() == [], "a set of room statuses outside rigcore.common.places (name it there and read it): %s" % hand_copies()


def test_the_three_former_copies_read_places():
    import rigcore.common.places as places
    assert places.RESUMABLE_STATES == ("error", "stuck", "paused", "idle")
    assert "running" not in places.RESUMABLE_STATES
    assert places.LANE_STATES == ("running",)
    assert places.BUSY_NOW == ("running",), "owner, 2026-11-10: working this minute is `running` only; a wait for a yes/no is not (tests/test_one_room_status_table_2026_11_10.py)"
