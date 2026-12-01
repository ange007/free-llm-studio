"""A handover whose heir does not stand on the branch gives the predecessor back its tree, claims and lane.

2026-11-05, 674352be (pie-js filter s5): the heir answered "not a git repository", the handover was cancelled, and the predecessor -
already stopped and with its tree released - stayed paused. It held one of pie-js's two places for the whole silent window (6 h)
while its task waited; the release-failed path already put its predecessor back, the switch-failed path did not.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import conftest  # noqa: E402,F401  - puts this checkout's rigcore first on sys.path

import rigcore.handover as handover  # noqa: E402


def _wire(monkeypatch, tree_ok):
    done = []
    monkeypatch.setattr(handover._git, "task_home", lambda cid, row=None: "/w/%s" % cid)
    monkeypatch.setattr(handover._git, "ensure_task_tree",
                        lambda home, projects, branch, lock="", task="": (done.append(("tree", home, tuple(projects), branch, task)) or (tree_ok, "" if tree_ok else "refused")))
    monkeypatch.setattr(handover, "_resume_quietly", lambda cid: done.append(("resume", cid)))
    monkeypatch.setattr(handover, "_restore_claims", lambda cid, projects: done.append(("claims", cid, tuple(projects))))
    return done


def test_the_predecessor_gets_its_tree_lane_and_claims_back(monkeypatch):
    done = _wire(monkeypatch, tree_ok=True)
    assert handover._put_back("pred", {"task": "demo-1"}, ["components/x"], "task/x") is True
    assert done == [("tree", "/w/pred", ("components/x",), "task/x", "demo-1"), ("resume", "pred"), ("claims", "pred", ("components/x",))]


def test_a_tree_that_cannot_come_back_is_never_resumed(monkeypatch):
    done = _wire(monkeypatch, tree_ok=False)
    assert handover._put_back("pred", {}, ["components/x"], "task/x") is False
    assert [d[0] for d in done] == ["tree"], "a room is never resumed over a tree it does not have"


def test_the_switch_failure_path_calls_put_back():
    import inspect
    src = inspect.getsource(handover)
    at = src.index('"handover_switch_failed"')
    assert "_put_back(cid, row, projects, branch)" in src[max(0, at - 400):at]
