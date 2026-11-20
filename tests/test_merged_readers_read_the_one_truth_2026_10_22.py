"""F1 step 3 of docs/research/2026-10-22-decisions-without-one-owner-audit.md: the readers that ACT on "merged" ask `common.mergetruth`.

About 35 readers of a goal record tested the raw `merged` flag (`row.get("merged")`): the flag the merge step sets about itself. A merge a
person, an operator branch or a cherry-pick made sets none (`merged_git` is where git's answer is written), so a reader that acted on the flag
alone treated a merged room as open: it parked it, swept its tree, handed it over, counted it as unmerged. `mergetruth.is_merged(row)` is the one
reading (the flag, or git's answer on the record); the readers below that decide something now ask it. A record git proved merged, with no flag
set, is the case each of these pins.
"""
import time

import conftest  # noqa: F401
import rigcore.common.actionbudget as actions
import rigcore.common.mergetruth as truth
import rigcore.common.places as places
import rigcore.review.parkhold as parkhold

GIT_ONLY = {"merged_git": True, "merged_via": "git:head"}          # git says merged; the merge step set no flag
OPEN = {}


def test_the_premise_a_git_proved_record_has_no_flag_and_is_merged():
    assert not GIT_ONLY.get("merged") and truth.is_merged(GIT_ONLY) and not truth.is_merged(OPEN)
    assert truth.is_merged({"merged": "false", "merged_git": "false"}) is False, "a flag written as the word false is not a yes"


def test_a_merged_room_is_its_own_work_for_the_parked_sweep():
    assert parkhold._own_work(GIT_ONLY) is True and parkhold._own_work(OPEN) is False


def test_a_git_proved_merged_task_counts_in_the_merged_task_statistics():
    now = time.time()
    made = {"actions": 40, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))}
    assert actions.samples([("c1", dict(GIT_ONLY, **made))], now, 14) == [40]
    assert actions.samples([("c1", dict(OPEN, **made))], now, 14) == []
    assert actions.samples([("c1", dict(GIT_ONLY, review_of="x", **made))], now, 14) == [], "a reviewer's own room is not a task"


def test_an_attempt_that_git_proved_merged_does_not_release_its_siblings_places_as_open():
    """`superseded_by_merge`: the rooms of a task a MERGED room finished hold no place. The merged room is read by `is_merged`."""
    rows = [{"cid": "aaaa", "task": "t", "project": "p", "status": "finished", "created": "2026-10-02T10:00:00Z", **GIT_ONLY},
            {"cid": "bbbb", "task": "t", "project": "p", "status": "error", "created": "2026-10-01T10:00:00Z"}]
    assert places.superseded_by_merge(rows) == {"bbbb"}
    assert places.superseded_by_merge([dict(rows[0], merged_git=False), rows[1]]) == set(), "no merge, nothing released"


# ------------------------------------------------------------------------------------------------ the ratchet (2026-11-10)
# rig-records-2026-10-13-readers-of-merged-move-to-the-git-truth: every reader of a goal record's or a room row's "merged" asks
# `mergetruth.is_merged(row)` / `tags_merged(tags)`. A raw `x.get("merged")` / `x["merged"]` is allowed only where the dict is not a
# goal record or a room row (a counter, a group), where the state model reads the value `state.inputs` already took from
# mergetruth, or where a writer keeps the merge step's own True. Counts are exact: a new reader fails, a removed one asks to lower it.
MERGED_READS_ALLOWED = {
    "devtools-stacks/rig-core/rigcore/common/mergetruth.py": (2, "the owner"),
    "devtools-stacks/rig-core/rigcore/telegram/commands_room.py": (1, "a writer: never False over the merge step's own True"),
    "devtools-stacks/rig-core/rigcore/telegram/callbacks.py": (1, "a writer: never False over the merge step's own True"),
    "devtools-stacks/rig-core/rigcore/state/model.py": (1, "the state model's room, whose `merged` state.inputs took from mergetruth"),
    "devtools-stacks/rig-core/rigcore/state/roles.py": (3, "the state model's rows, whose `merged` state.inputs took from mergetruth"),
    "devtools-stacks/rig-core/rigcore/panel/improvefile.py": (2, "its own group dict"),
    "devtools-stacks/host-scripts/model-outcomes": (1, "its own counter cell"),
    "rig/room-steps": (5, "/api/dash/rooms rows (the panel's mergetruth answer) and its own summary"),
    "rig/weak-review-report": (3, "its own report items"),
    "rig/rig-split-report": (1, "a stdlib-only report run with python3 -I on CT 109 (no rigcore): mergetruth.is_merged's rule spelled out once"),
    "devtools-stacks/host-scripts/rig-remeasure": (2, "reads the `merged` COUNTS of the two reports' JSON (rig-split-report, rig-mech-report), never a record's flag"),
    "devtools-stacks/host-scripts/rig-mech-report": (4, "a stdlib-only report installed on CT 109 (no rigcore): `merged_at` spells mergetruth.is_merged's rule out once, and its own JSON counts are named `merged`"),
}


def _python_sources():
    import os
    for base in ("devtools-stacks", "rig"):
        for folder, dirs, names in os.walk(os.path.join(conftest.REPO_ROOT, base)):
            dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", "node_modules", ".git", "applied", "attic"))
            for name in sorted(names):
                path = os.path.join(folder, name)
                if ".bak" in name or (base == "rig" and name.startswith(".")):
                    continue
                if not name.endswith(".py"):
                    if os.path.splitext(name)[1]:
                        continue
                    with open(path, "rb") as handle:
                        first = handle.readline(200)
                    if not (first.startswith(b"#!") and b"python" in first):
                        continue
                yield os.path.relpath(path, conftest.REPO_ROOT).replace(os.sep, "/"), path


def key_reads(key):
    """`{file: count}` of `x.get(key)` calls and `x[key]` loads over the rig's python sources."""
    import ast
    found = {}
    for rel, path in _python_sources():
        try:
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
        except (SyntaxError, UnicodeDecodeError):
            continue
        n = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args \
                    and isinstance(node.args[0], ast.Constant) and node.args[0].value == key:
                n += 1
            elif isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load) and isinstance(node.slice, ast.Constant) \
                    and node.slice.value == key:
                n += 1
        if n:
            found[rel] = n
    return found


def test_no_reader_of_merged_but_mergetruth():
    found = key_reads("merged")
    extra = {f: n for f, n in found.items() if n > MERGED_READS_ALLOWED.get(f, (0, ""))[0]}
    assert not extra, "a raw read of `merged` - ask mergetruth.is_merged(row) / tags_merged(tags) instead: %s" % extra
    fell = {f: (n, found.get(f, 0)) for f, (n, _why) in MERGED_READS_ALLOWED.items() if found.get(f, 0) < n}
    assert not fell, "fewer raw reads than allowed - lower MERGED_READS_ALLOWED: %s" % fell
