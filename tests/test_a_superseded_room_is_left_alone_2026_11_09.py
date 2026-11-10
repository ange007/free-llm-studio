"""A superseded room gets no review, autofix or merge card; the autofix stops flapping a file; review rounds are capped (2026-11-09).

Room 8597df74 (vbb-editor-save s2) was replaced by 9adc673d on 2026-11-06 17:15, yet went on to 32 review rounds and 130 commits by 11-09, 113 of
them "lint: autofix" that put one unused constant out and the room's fix round put back, each voiding the last approval. The record had lost
`branch` when it was superseded (`superseded.close`, `merge.finish.supersede_sibling_attempts`), and goal-watch took it back from the
conversation's tags and drove the ending again. Room 9ac107fb (superseded 2026-10-28) got a reviewer patch and a merge card on 11-05.
`places.superseded_why` is the one reading; goal-watch, the review door, the merge card and the autofix ask it. The autofix stops when each of its
last `AUTOFIX_SAME_FILE_MAX` commits on the branch changed the file it is about to change again; a record with `REVIEW_ROUNDS_MAX` rounds and no
approval that held gets no reviewer and is parked for the owner once.
"""
import importlib
import os
import re
import sys

import pytest

import conftest

GOAL_WATCH = os.path.join(conftest.REPO_ROOT, "devtools-stacks", "studio-bridge", "goal-watch.py")
CID = "8597df74-77d5-424a-9372-510db7d2b097"
BRANCH = "task/components-vue-block-bui-vbb-editor-save-depends-on-h-8597df74"


def _superseded(**extra):
    row = {"objective": "TASK vbb-editor-save s2", "projects": ["components/vue-block-builder"], "branch": BRANCH, "parked": BRANCH,
           "superseded_by": "9adc673d", "task": "vbb-editor-save-s2", "title": "vbb-editor-save-s2", "worktree": "/workspace/.worktrees/" + CID,
           "review_rounds": 3, "review_ok": False, "left_work_at": 9e12, "created": "2026-11-06T03:01:52Z"}
    row.update(extra)
    return row


# ------------------------------------------------------------------------------------------ the one reading

def test_superseded_why_is_the_one_reading_and_the_review_door_asks_it(bridge, monkeypatch):
    from rigcore.common import places
    start = importlib.import_module("rigcore.review.start")
    assert places.superseded_why({"superseded_by": "9adc673d-0000"}) == "superseded by 9adc673d"
    assert places.superseded_why({}) == "" and places.superseded_why(None) == ""
    assert "superseded by 9adc673d" in places.subject_over_why({"superseded_by": "9adc673d"})
    bridge.module.save_goal(CID, _superseded())
    assert "superseded by 9adc673d" in start.drop_review_if_subject_over(CID)
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda *a, **k: pytest.fail("no reviewer for a superseded room"))
    assert start.start_reviewer(CID, ["components/vue-block-builder"], BRANCH) is None


def test_no_merge_card_is_asked_for_a_superseded_room(bridge, monkeypatch):
    decide = importlib.import_module("rigcore.decide")
    bridge.module.save_goal(CID, _superseded())
    monkeypatch.setattr(decide._cards, "send_card", lambda *a, **k: pytest.fail("no merge card for a superseded room"))
    assert not decide.ask_merge(CID, ["components/vue-block-builder"], BRANCH, "vbb-editor-save-s2")


def test_the_autofix_never_runs_on_a_superseded_room(bridge):
    bridge.module.save_goal(CID, _superseded())
    bridge.module.sk_call = lambda *a, **k: pytest.fail("no fixer on a superseded room")
    bridge.module.oh_post = lambda *a, **k: pytest.fail("no git on a superseded room")
    assert bridge.module.autofix_gate_run(CID) == ("", False)


# ------------------------------------------------------------------------------------------ goal-watch leaves it alone

def _run_goal_watch(module):
    src = open(GOAL_WATCH, encoding="utf-8").read()
    src = re.sub(r"loader = .*?loader\.exec_module\(b\)\n", "", src, flags=re.S)
    ns = {"b": module, "__name__": "goal_watch_under_test"}
    try:
        exec(compile(src, GOAL_WATCH, "exec"), ns)
    except SystemExit:
        pass
    if ns.get("_lock") is not None:
        ns["_lock"].close()
    return ns


@pytest.mark.parametrize("status", ["idle", "finished"])
def test_goal_watch_measures_reviews_and_asks_nothing_of_a_superseded_room(bridge, monkeypatch, capsys, status):
    m = bridge.module
    m.save_goal(CID, _superseded())
    bridge.router.routes["oh_get:/conversations/%s" % CID] = {"execution_status": status, "updated_at": "2026-11-09T10:00:00Z",
                                                             "tags": {"branch": BRANCH}}
    acted = []

    def record(name, value=None):
        return lambda *a, **k: acted.append(name) or value
    import rigcore.merge.seen as seen
    monkeypatch.setattr(seen, "note_git_merge", lambda cid, row, root="", now=None: "")
    m.tags_recall = lambda cid: {"branch": BRANCH}
    m.plan_names = lambda objective: []
    m.open_plan_items = lambda projects, names: 0
    m.branch_head = lambda cid, project=None, **kw: "41dd86c08c9fbaa6f32145601f738118ae9bccbe"
    m.branch_is_empty = lambda *a, **k: False
    m.room_tree_retired = lambda cid, row: ""
    m.tree_dirty = lambda *a, **k: {}
    for name, value in (("git_commit_task", []), ("drop_stale_approval", False), ("gate_run", (True, "green")), ("round_regression_check", False),
                        ("hygiene_check", ([], "")), ("hygiene_auto_fix", None), ("autofix_gate_run", ("", False)), ("validate_gate_run", (True, "")),
                        ("lint_gate_run", ("", [])), ("check_gate_run", (None, "")), ("republish_remeasurable_refusal", False),
                        ("reviewer_alive", None), ("pre_review_gate", False), ("red_at_head", ""), ("start_reviewer", None),
                        ("merge_ask_key", "k"), ("ask_merge", True), ("say_conv", None), ("stop_conversation", None), ("commit_left_work", None),
                        ("checkpoint_commit", [])):
        setattr(m, name, record(name, value))
    monkeypatch.setenv("GOAL_WATCH_ONLY", CID)
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    _run_goal_watch(m)
    out = capsys.readouterr().out
    assert acted == [], "a superseded room is not driven: %s" % acted
    assert "superseded by 9adc673d" in out
    assert m.recall_goal(CID).get("branch") == BRANCH and not m.recall_goal(CID).get("merge_asked")


def test_goal_watch_stops_a_superseded_room_that_still_runs(bridge, monkeypatch, capsys):
    m = bridge.module
    m.save_goal(CID, _superseded())
    bridge.router.routes["oh_get:/conversations/%s" % CID] = {"execution_status": "running", "updated_at": "2026-11-09T10:00:00Z"}
    import rigcore.merge.seen as seen
    monkeypatch.setattr(seen, "note_git_merge", lambda cid, row, root="", now=None: "")
    stopped, checkpoints = [], []
    m.stop_conversation = lambda cid, text: stopped.append(cid)
    m.checkpoint_commit = lambda cid: checkpoints.append(cid) or []
    m.home_exists = lambda cid, row: True
    monkeypatch.setenv("GOAL_WATCH_ONLY", CID)
    monkeypatch.setattr(sys, "argv", ["goal-watch.py"])
    _run_goal_watch(m)
    assert stopped == [CID] and checkpoints == []


# ------------------------------------------------------------------------------------------ the autofix stops flapping a file

def _autofix_room(bridge, earlier_blocks):
    """A room whose fixer is about to change src/a.ts again; `earlier_blocks` are the files of the branch's earlier autofix commits, newest first."""
    m = bridge.module
    cid = "flap0001-0000-0000-0000-000000000001"
    m.save_goal(cid, {"branch": "task/demo", "projects": ["demo-project"], "worktree": "/workspace/.worktrees/flap0001"})
    m.branch_head = lambda cid, project, fresh=False: "head-%d" % len(earlier_blocks)
    m.changed_code_file_paths = lambda project, branch: ["src/a.ts", "src/b.ts"]
    m.task_root = lambda cid, project: "/tree/demo-project"
    m.sk_call = lambda tool, args, timeout=1000: {"exit_code": 0, "output": "TIMING eslint --fix: 1 file(s) 0.10s\nSUMMARY"}
    m.autofix_card_publish = lambda *a, **k: None
    calls = []

    def oh_post(path, body):
        cmd = body["command"]
        calls.append(cmd)
        if "diff --numstat" in cmd:
            return {"stdout": "0\t1\tsrc/a.ts\n"}
        if "--grep='^lint: autofix'" in cmd:
            assert "-n 2 " in cmd and "rig@free-llm.local" in cmd and '"$BASE..HEAD"' in cmd
            return {"stdout": "".join("\x1e\n%s\n" % "\n".join(block) for block in earlier_blocks) + "RIG_RC:0\n"}
        if "checkout --" in cmd or "commit -q" in cmd:
            return {"stdout": "abc1234"}
        pytest.fail("unexpected command: %s" % cmd)
    m.oh_post = oh_post
    line, committed = m.autofix_gate_run(cid)
    return line, committed, calls


def test_a_third_autofix_change_of_the_same_file_is_reverted_and_said(bridge):
    line, committed, calls = _autofix_room(bridge, [["src/a.ts"], ["src/a.ts", "src/b.ts"]])
    assert committed is False and "src/a.ts" in line
    assert any("checkout --" in c for c in calls) and not any("commit -q" in c for c in calls)


def test_the_fixer_still_commits_when_the_file_changed_only_once_or_not_in_a_row(bridge):
    for blocks in ([["src/a.ts"]], [["src/a.ts"], ["src/b.ts"]], []):
        line, committed, calls = _autofix_room(bridge, blocks)
        assert committed is True and any("commit -q" in c for c in calls), blocks


# ------------------------------------------------------------------------------------------ a cap on review rounds

def test_a_record_with_review_rounds_max_rounds_gets_no_reviewer_and_one_owner_park(bridge, monkeypatch):
    from rigcore.common import budgets, cause, config, parked
    start = importlib.import_module("rigcore.review.start")
    cid = "c0ffee01-0000-0000-0000-000000000001"
    row = {"objective": "x", "projects": ["kontrl"], "branch": "task/k", "task": "kontrl-7", "review_ok": False,
           "review_rounds": config.REVIEW_ROUNDS_MAX, "created": "2026-11-06T03:01:52Z"}
    bridge.module.save_goal(cid, row)
    assert config.REVIEW_ROUNDS_MAX == budgets.REVIEW_ROUNDS_MAX == 10
    notes = []
    monkeypatch.setattr(start._notify, "card_note", lambda cid, text, keyboard=None: notes.append(text))
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda *a, **k: pytest.fail("no reviewer past the cap"))
    assert start.start_reviewer(cid, ["kontrl"], "task/k") is None
    assert start.start_reviewer(cid, ["kontrl"], "task/k") is None
    park = parked.read_parks(config.SNAP_DIR)["kontrl/kontrl-7"]
    assert park["kind"] == cause.PARK_REVIEW_ROUNDS and park["cid"] == cid[:8]
    assert bridge.module.recall_goal(cid)["task_parked"] == cause.PARK_REVIEW_ROUNDS
    assert len(notes) == 1, "one card for the owner, not one per pass"
    assert start.rounds_cap_why(dict(row, review_rounds=config.REVIEW_ROUNDS_MAX - 1)) == ""
    assert start.rounds_cap_why(dict(row, review_ok=True)) == "", "an approval that holds is not capped: the merge question goes on"


# The ratchet (2026-11-10): "this attempt was replaced" is read in ONE place, `places.superseded_why`. A raw `x.get("superseded_by")` is
# allowed only in the owner, where goal-watch keeps its own "told" marker, and where a reader names the replacing id after asking the owner.
SUPERSEDED_READS_ALLOWED = {
    "devtools-stacks/rig-core/rigcore/common/places.py": 1,         # the owner
    "devtools-stacks/studio-bridge/goal-watch.py": 2,               # the `superseded_told` marker, after superseded_why said yes
    "devtools-stacks/rig-core/rigcore/superseded.py": 1,            # names the replacing id, after superseded_why said yes
}


def test_no_reader_of_superseded_by_but_places():
    from test_merged_readers_read_the_one_truth_2026_10_22 import key_reads
    found = key_reads("superseded_by")
    extra = {f: n for f, n in found.items() if n > SUPERSEDED_READS_ALLOWED.get(f, 0)}
    assert not extra, "a raw read of `superseded_by` - ask places.superseded_why(row) instead: %s" % extra
    fell = {f: (n, found.get(f, 0)) for f, n in SUPERSEDED_READS_ALLOWED.items() if found.get(f, 0) < n}
    assert not fell, "fewer raw reads than allowed - lower SUPERSEDED_READS_ALLOWED: %s" % fell
