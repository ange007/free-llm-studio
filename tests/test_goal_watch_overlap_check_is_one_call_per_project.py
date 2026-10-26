"""The pass's overlap check read every branch with its own canvas bash call (2026-10-17, CT 109).

Measured live: six calls of 2.8-4.3 s each = 23 s of the `pass` job's 29 s median (the other ~6 s: panel adoption, the queue).
The pass job is the one `goal-watch-quiesce` waits for, so every install paid it. Now one call per project, made once per pass.

Tests:
  (1) `branches_files` asks the canvas ONCE for any number of branches and splits the answer per branch; a branch whose diff
      failed (NEMAE) is None without hiding its neighbours, a branch missing from the answer is None, a failed call is all None;
  (2) `check_overlaps` makes one call per project that has a pair to compare, none for a project with no pair, and tells both
      rooms of an overlapping pair exactly as before.
"""
import os
import re

import conftest

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")


class _Bridge:
    CANVAS_PROJECT_ROOT = "/workspace"

    def __init__(self, answer):
        self.calls = []
        self.answer = answer                      # callable(command) -> stdout, or raises
        self.said = []

    def base_branch_cmd(self, root):
        return "BASE=main; "

    def diff_range(self, branch):
        return '"$BASE"..."%s"' % branch

    def oh_post(self, path, body):
        self.calls.append(body["command"])
        return {"stdout": self.answer(body["command"])}

    def say_conv(self, cid, text):
        self.said.append((cid, text))


def _ns(bridge, rooms=None):
    src = open(GOAL_WATCH, encoding="utf-8").read()
    part = src[src.index("def branches_files"):src.index("def active_rooms_by_project")]
    part += src[src.index("def check_overlaps"):src.index("# a-finished-room-commits-what-it-left")]
    ns = {"b": bridge, "put": lambda *a: None, "active_rooms_by_project": lambda: rooms or {}}
    exec(compile(part, GOAL_WATCH, "exec"), ns)
    return ns


def test_branches_are_read_in_one_call_and_split_per_branch():
    b = _Bridge(lambda cmd: "@@0\na.txt\nb.txt\n@@1\nNEMAE\n@@2\n")
    got = _ns(b)["branches_files"]("kontrl", {"task/c", "task/a", "task/b"})
    assert len(b.calls) == 1
    assert [m for m in re.findall(r'echo "@@(\d+)"', b.calls[0])] == ["0", "1", "2"]
    assert got == {"task/a": {"a.txt", "b.txt"}, "task/b": None, "task/c": set()}     # sorted order: a, b, c


def test_a_branch_the_answer_never_reached_and_a_failed_call_are_unknown():
    b = _Bridge(lambda cmd: "@@0\na.txt\n")
    assert _ns(b)["branches_files"]("p", ["x", "y"]) == {"x": {"a.txt"}, "y": None}

    def boom(cmd):
        raise RuntimeError("canvas down")
    assert _ns(_Bridge(boom))["branches_files"]("p", ["x", "y"]) == {"x": None, "y": None}


def test_the_overlap_check_asks_once_per_project_and_tells_both_rooms():
    def answer(cmd):                              # branches sorted: task/a, task/b, task/c
        return "@@0\nshared.ts\nonly-a.ts\n@@1\nshared.ts\n@@2\nelse.ts\n"
    b = _Bridge(answer)
    room = lambda cid, br, task: (cid, br, "/p/" + cid, {"task": task})
    rooms = {"kontrl": [room("c-a", "task/a", "t1"), room("c-b", "task/b", "t2"), room("c-c", "task/c", "t3")],
             "vicus": [room("c-v", "task/v", "t4")],                       # one room: nothing to compare, no call
             "same": [room("c-1", "task/1", "t9"), room("c-2", "task/2", "t9")]}   # one task: not compared, no call
    _ns(b, rooms)["check_overlaps"]()
    assert len(b.calls) == 1, b.calls
    assert sorted(cid for cid, _t in b.said) == ["c-a", "c-b"]
    assert all("shared.ts" in t for _c, t in b.said)
