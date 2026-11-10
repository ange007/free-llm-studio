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
    part = src[src.index("_FILES_MEMO = {}"):src.index("def active_rooms_by_project")]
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


def test_a_branch_whose_base_and_head_are_unchanged_is_not_diffed_again():
    first = _Bridge(lambda cmd: "@@BASE b1\n@@H task/a s1\n@@H task/b s2\n@@0\na.txt\n@@1\nb.txt\n")
    ns = _ns(first)
    assert ns["branches_files"]("p", ["task/a", "task/b"]) == {"task/a": {"a.txt"}, "task/b": {"b.txt"}}
    second = _Bridge(lambda cmd: "@@BASE b1\n@@H task/a s1\n@@H task/b s3\n@@0\n@@SAME\n@@1\nnew.txt\n")
    ns["b"] = second
    assert ns["branches_files"]("p", ["task/a", "task/b"]) == {"task/a": {"a.txt"}, "task/b": {"new.txt"}}
    assert '"$BH" = "b1"' in second.calls[0] and "@@H task/a s1" in second.calls[0] and "@@H task/b s2" in second.calls[0]


def test_the_probe_runs_in_a_real_shell_and_skips_the_diff_of_an_unchanged_branch(tmp_path):
    import subprocess
    repo = tmp_path / "proj"
    repo.mkdir()

    def git(*args):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True, text=True).stdout
    git("init", "-q", "-b", "master")
    (repo / "base.txt").write_text("x")
    git("add", ".")
    git("commit", "-q", "-m", "base")
    git("checkout", "-q", "-b", "task/a")
    (repo / "a.txt").write_text("a")
    git("add", ".")
    git("commit", "-q", "-m", "a")
    git("checkout", "-q", "master")

    class Real(_Bridge):
        CANVAS_PROJECT_ROOT = str(tmp_path)

        def base_branch_cmd(self, root):
            return "BASE=master; "

        def oh_post(self, path, body):
            self.calls.append(body["command"])
            return {"stdout": subprocess.run(["bash", "-c", body["command"]], capture_output=True, text=True).stdout}
    b = Real(None)
    ns = _ns(b)
    assert ns["branches_files"]("proj", ["task/a"]) == {"task/a": {"a.txt"}}
    assert ns["branches_files"]("proj", ["task/a"]) == {"task/a": {"a.txt"}}
    assert "@@SAME" in b.calls[1]
    (repo / "c.txt").write_text("c")
    git("checkout", "-q", "task/a")
    git("add", ".")
    git("commit", "-q", "-m", "c")
    git("checkout", "-q", "master")
    assert ns["branches_files"]("proj", ["task/a"]) == {"task/a": {"a.txt", "c.txt"}}
