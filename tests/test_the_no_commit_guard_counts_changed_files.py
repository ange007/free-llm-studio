"""The no-commit guard counted a commit as progress, but only the bridge can commit (2026-10-03).

`commit_progress_recover` fired while `branch_is_empty` held. A room cannot commit (deny-git-writes refuses
commit/add, git-guard refuses ref updates; the bridge commits only at an ending or a hand-over), so a room that
was working - dirty tree, no ending yet - always had an empty branch. The guard told it to "commit what you have
now" (a hook refuses that), condensed, repeated, and stopped it at 150 calls: 10 rooms at rung 3 (151-602 calls).

Now: progress is a commit on the branch OR a changed file in the room's own tree (`room_progress`); the nudge text
never asks for a commit; and the bridge checkpoint-commits a dirty running room (`checkpoint_commit`, `wip:`),
at most once per interval, so the branch is not empty once a file changed.
"""
import time

import conftest  # noqa: F401


def _calls(n):
    return [{"kind": "ActionEvent", "tool_name": "execute_bash"} for _ in range(n)]


def _wire(m, *, calls_before, empty, dirty):
    m.save_state = lambda s: None
    sent, said, controls = [], [], []
    m.send_message = lambda cid, text: sent.append(text)
    m.say2 = lambda chat, thread, text: said.append(text)
    m.agent_control = lambda cid, action: controls.append(action)
    m.conversation_cost = lambda cid: []
    m.turn_seconds = lambda key: 0
    m.branch_is_empty = lambda cid, projects=None, branch=None, **k: empty
    m.tree_dirty = lambda cid, projects: dirty
    m.STATE["commit_guard"] = {"c1": {"calls": calls_before, "rung": 0}}
    return sent, said, controls


def test_a_working_room_with_a_dirty_tree_past_the_stop_rung_is_not_stopped(bridge):
    m = bridge.module
    sent, said, controls = _wire(m, calls_before=0, empty=True, dirty={"kontrl": 4})
    acted = m.commit_progress_recover("k", "c1", 1, None, _calls(m.NO_COMMIT_RUNG3 + 10), ["kontrl"])
    assert acted is False
    assert controls == [] and sent == [] and said == []
    assert "c1" not in (m.STATE.get("commit_guard") or {}), "progress starts the count over"


def test_a_room_with_an_empty_branch_and_a_clean_tree_past_the_stop_rung_is_stopped(bridge):
    m = bridge.module
    sent, said, controls = _wire(m, calls_before=0, empty=True, dirty={"kontrl": 0})
    acted = m.commit_progress_recover("k", "c1", 1, None, _calls(m.NO_COMMIT_RUNG3 + 10), ["kontrl"])
    assert acted is True
    assert controls == ["stop"]
    assert m.STATE["commit_guard"]["c1"]["rung"] == 3


def test_an_unreadable_tree_is_not_read_as_no_progress(bridge):
    m = bridge.module
    sent, said, controls = _wire(m, calls_before=0, empty=True, dirty=None)
    assert m.commit_progress_recover("k", "c1", 1, None, _calls(m.NO_COMMIT_RUNG3 + 10), ["kontrl"]) is False
    assert controls == []


def test_commits_on_the_branch_still_clear_the_guard(bridge):
    m = bridge.module
    sent, said, controls = _wire(m, calls_before=0, empty=False, dirty={"kontrl": 0})
    assert m.commit_progress_recover("k", "c1", 1, None, _calls(m.NO_COMMIT_RUNG3 + 10), ["kontrl"]) is False
    assert controls == []


def test_the_nudge_never_asks_the_room_to_commit(bridge):
    m = bridge.module
    sent, said, controls = _wire(m, calls_before=0, empty=True, dirty={"kontrl": 0})
    assert m.commit_progress_recover("k", "c1", 1, None, _calls(m.NO_COMMIT_RUNG1), ["kontrl"]) is True
    assert sent, "rung 1 nudges the room"
    text = sent[0].lower()
    assert "commit what you have" not in text and "закомить те" not in text
    for key in ("commit_guard_rung1", "commit_guard_rung2"):
        for table in (m.MSG_EN, m.MSG_UK):
            if key not in table:
                continue                      # model-facing: English only (rig-prompts-2026-10-04)
            low = table[key].lower()
            assert "commit what you have" not in low and "закомить те" not in low


# ---------------------------------------------------------------------------------- checkpoints

def _checkpoint_wire(m, cid, *, dirty, row_extra=None):
    row = {"objective": "make the export faster", "projects": ["kontrl"], "branch": "task/export-abcd1234",
           "title": "export"}
    row.update(row_extra or {})
    m.save_goal(cid, row)
    made = []
    m.tree_dirty = lambda c, projects: dirty

    def commit(projects, title, cid=None, extra=None):
        made.append(title)
        return [("kontrl", "abc1234", None)]
    m.git_commit_task = commit
    return made


def test_a_dirty_running_room_gets_a_wip_checkpoint_once_per_interval(bridge):
    m = bridge.module
    made = _checkpoint_wire(m, "cp-1", dirty={"kontrl": 3})
    assert m.checkpoint_commit("cp-1") == ["abc1234"]
    assert made and made[0].startswith("wip: ")
    assert m.checkpoint_commit("cp-1") == []                      # the second pass in the same interval
    assert len(made) == 1
    assert m.recall_goal("cp-1")["checkpoint_heads"] == ["abc1234"]
    # an old checkpoint is renewed
    m.update_goal("cp-1", lambda row: row.update(checkpoint_at=time.time() - m.CHECKPOINT_SECONDS - 5) or row)
    assert m.checkpoint_commit("cp-1") == ["abc1234"] and len(made) == 2


def test_a_clean_tree_a_reviewer_and_a_non_task_branch_are_not_checkpointed(bridge):
    m = bridge.module
    made = _checkpoint_wire(m, "cp-2", dirty={"kontrl": 0})
    assert m.checkpoint_commit("cp-2") == []
    made3 = _checkpoint_wire(m, "cp-3", dirty={"kontrl": 5}, row_extra={"review_of": "cp-1"})
    assert m.checkpoint_commit("cp-3") == []
    made4 = _checkpoint_wire(m, "cp-4", dirty={"kontrl": 5}, row_extra={"branch": "master"})
    assert m.checkpoint_commit("cp-4") == []
    assert not made and not made3 and not made4


def test_a_refused_checkpoint_is_not_retried_every_pass(bridge):
    m = bridge.module
    made = _checkpoint_wire(m, "cp-5", dirty={"kontrl": 2})
    m.git_commit_task = lambda projects, title, cid=None, extra=None: []      # tree not on the branch: refused
    assert m.checkpoint_commit("cp-5") == []
    calls = []
    m.git_commit_task = lambda projects, title, cid=None, extra=None: calls.append(1) or []
    assert m.checkpoint_commit("cp-5") == []
    assert calls == [], "the refused attempt was stamped"
    assert not made


def test_goal_watch_checkpoints_a_running_room():
    import os
    src = open(os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py"),
               encoding="utf-8").read()
    assert "b.checkpoint_commit(cid)" in src
