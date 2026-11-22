"""Four tails of the 2026-10-15 lane fixes (tier 1: no network, no live host).

1. A waiting fix round reserves a lane only when the bridge's fix loop would start it (`admission.fix_round_startable`): not when it is
   another attempt than the one the panel recommends, nor when its task is already done on the base.
2. The `fix_first` refusal (and the other place codes) is an occupancy, read from the endpoint's machine `code`: it backs no project off.
3. No reviewer is created for an abandoned room, its queued review is dropped, and the abandon action clears what was queued.
4. A task is an obsolete stage of a done parent only if it was open when the parent closed.
"""
import json
import os

import conftest
import pytest

import rigcore.common.places as places
import rigcore.common.taskfile as taskfile
from test_a_parent_merged_whole_closes_its_stages_2026_10_14 import _commit_all, _git, _project, _task
from test_one_start_gate import _conv, gate  # noqa: F401  (the gate fixture)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _round(cid, task="t-1"):
    return {"cid": cid, "task": task, "projects": ["p"]}


# ------------------------------------------------------------------------------------------ 1: a round that never starts

def test_a_round_that_is_not_the_recommended_attempt_is_not_startable(gate, monkeypatch):  # noqa: F811
    admission, _world = gate
    monkeypatch.setattr(admission._hooks, "task_done_why", lambda *a, **k: "")
    recommended = {"foundation-i18n-15": "1b878ff1-aaaa"}
    ok, why = admission.fix_round_startable(_round("89d20f2c-aaaa", "foundation-i18n-15"), recommended)
    assert not ok and "not the recommended attempt" in why and "1b878ff1" in why
    assert admission.fix_round_startable(_round("1b878ff1-aaaa", "foundation-i18n-15"), recommended) == (True, "")
    assert admission.fix_round_startable(_round("89d20f2c-aaaa", "other"), recommended) == (True, "")
    assert admission.fix_round_startable(_round("89d20f2c-aaaa", "foundation-i18n-15"), None) == (True, ""), "nothing known disqualifies nothing"


def test_a_round_on_a_task_done_on_the_base_is_not_startable(gate, monkeypatch):  # noqa: F811
    admission, _world = gate
    monkeypatch.setattr(admission._hooks, "task_done_why",
                        lambda projects, task, branch="", root="": "task %s is already done on the base branch" % task if task == "gone-1" else "")
    ok, why = admission.fix_round_startable(_round("f7144cd6", "gone-1"))
    assert not ok and why.startswith("no place") and "already done on the base branch" in why
    assert admission.fix_round_startable(_round("aa", "open-1"))[0] is True


def test_the_bridge_gate_does_not_keep_the_lane_for_a_round_that_will_not_start(gate, monkeypatch):  # noqa: F811
    admission, world = gate
    world["max"] = 2
    world["rooms"] = [_conv("r1", "elsewhere", "t1")]
    monkeypatch.setattr(admission._parked, "waiting_rounds", lambda rows, now=None: [_round("f7144cd6", "gone-1")])
    monkeypatch.setattr(admission._parked, "load_rows", lambda root: [])
    monkeypatch.setattr(admission._hooks, "task_done_why", lambda projects, task, branch="", root="": "done" if task == "gone-1" else "")
    assert admission.may_start(["q"], "new")[0] is True, "the only waiting round is on a done task: the lane is free"
    monkeypatch.setattr(admission._parked, "waiting_rounds", lambda rows, now=None: [_round("aa", "live-1")])
    ok, why = admission.may_start(["q"], "new")
    assert not ok and "aa" in why, "a round that will start still keeps it"


def test_the_bridge_gate_does_not_keep_the_lane_for_a_round_whose_project_is_full(gate, monkeypatch):  # noqa: F811
    admission, world = gate
    world["max"] = 2
    world["rooms"] = [_conv("r1", "p", "t1")]                         # p allows one place and r1 holds it
    monkeypatch.setattr(admission._parked, "waiting_rounds", lambda rows, now=None: [_round("aa", "live-1")])
    monkeypatch.setattr(admission._parked, "load_rows", lambda root: [])
    monkeypatch.setattr(admission._hooks, "task_done_why", lambda *a, **k: "")
    assert admission.may_start(["q"], "new")[0] is True, "the round has no place in p: the free lane is not kept for it"


def test_the_dispatcher_drops_rounds_the_fix_loop_would_skip(autodispatch, tmp_path):
    autodispatch.PROJECTS_ROOT = str(tmp_path)
    folder = tmp_path / "p" / "docs" / "TASKS"
    folder.mkdir(parents=True)
    for name in ("foundation-i18n-15", "other-1"):
        (folder / (name + ".md")).write_text("---\nseverity: low\nacceptance: ok\n---\n# t\n", encoding="utf-8")
    waiting = [_round("89d20f2c", "foundation-i18n-15"), _round("1b878ff1", "foundation-i18n-15"), _round("cc", "other-1")]
    got = autodispatch.rounds_that_may_start(waiting, recommended={"foundation-i18n-15": "1b878ff1"})
    assert [w["cid"] for w in got] == ["1b878ff1", "cc"]


def test_the_bridge_the_dispatcher_and_the_panel_all_ask_the_one_predicate():
    for path in ("devtools-stacks/rig-core/rigcore/review/sweeps.py", "devtools-stacks/host-scripts/rig-autodispatch",
                 "devtools-stacks/host-scripts/review-server", "devtools-stacks/rig-core/rigcore/admission.py"):
        assert "fix_round_startable(" in conftest.read_source(os.path.join(ROOT, path)), path
    with open(os.path.join(ROOT, "devtools-stacks/rig-core/rigcore/review/sweeps.py"), encoding="utf-8") as fh:
        assert "not the recommended attempt" not in fh.read(), "the wording lives in the predicate only"


# ------------------------------------------------------------------------------------------ 2: a lane refusal backs nothing off

def test_a_fix_first_refusal_is_an_occupancy_by_its_code_whatever_its_words(autodispatch):
    ad = autodispatch
    said = "the free lane is needed by the fix round(s) waiting for it (89d20f2c, f7144cd6): finishing reviewed work comes before a new task"
    assert ad.classify_dispatch_failure(409, said)[0] == "project", "by words alone it is not recognised"
    assert ad.classify_dispatch_failure(409, said, "fix_first")[0] == "occupied"
    state = {"project_backoff": {}}
    reason = ad.Refusal(said)
    reason.code = "fix_first"
    assert ad.apply_dispatch_refusal(state, "kontrl", 409, reason)[0] == "occupied"
    assert state["project_backoff"] == {}
    assert ad.apply_dispatch_refusal(state, "kontrl", 409, "no open task file x", "task_done")[0] == "project"
    assert "kontrl" in state["project_backoff"]


def test_the_panel_answers_a_place_refusal_with_its_code():
    assert '"error": refusal["error"], "code": refusal["code"]' in conftest.read_source(os.path.join(ROOT, "devtools-stacks/host-scripts/review-server"))


# ------------------------------------------------------------------------------------------ 3: no reviewer for an abandoned room

def test_an_abandoned_subject_is_over_by_its_record():
    assert "abandoned" in places.subject_over_why({"abandoned": {"at": 1}})
    assert places.subject_over_why({}) == ""
    assert places.subject_over_why({"merged": True}) != ""


def test_start_reviewer_creates_nothing_for_an_abandoned_room_and_drops_its_request(bridge, monkeypatch, tmp_path):
    import rigcore.review.start as start
    monkeypatch.setattr(start._config, "REVIEW_DIR", str(tmp_path))
    request = tmp_path / "7b328731-aaaa.reviewer.json"
    request.write_text(json.dumps({"cid": "7b328731-aaaa", "branch": "task/pie-js-39"}), encoding="utf-8")
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: {"task": "pie-js-39", "branch": "task/pie-js-39", "abandoned": {"at": 1}})
    asked = []
    monkeypatch.setattr(start, "review_refused", lambda *a, **k: asked.append("refused") or "")
    monkeypatch.setattr(start._dispatch, "start_conversation", lambda *a, **k: asked.append("created") or {"id": "r1"})
    assert start.start_reviewer("7b328731-aaaa", ["p"], "task/pie-js-39") is None
    assert asked == [], "no rule is asked and nothing is created"
    assert not request.exists(), "the queued request is dropped"


def test_a_room_whose_conversation_is_gone_but_not_abandoned_is_still_reviewable(bridge, monkeypatch):
    import rigcore.review.start as start
    monkeypatch.setattr(start._records, "recall_goal", lambda cid: {"task": "t", "branch": "task/t"})
    assert start.drop_review_if_subject_over("aa") == ""


def test_the_abandon_action_marks_the_record_and_clears_what_was_queued(tmp_path):
    import rigcore.records as records
    snap, reviews = tmp_path / "snap", tmp_path / "reviews"
    snap.mkdir()
    reviews.mkdir()
    (snap / "7b328731-aaaa.goal.json").write_text(json.dumps(
        {"task": "pie-js-39", "review_cid": "99b54456", "review_no_place": {"at": 1, "why": "x"}, "branch": "task/pie-js-39"}), encoding="utf-8")
    (reviews / "7b328731-aaaa.reviewer.json").write_text("{}", encoding="utf-8")
    (reviews / "other.reviewer.json").write_text("{}", encoding="utf-8")
    assert records.mark_abandoned("7b328731-aaaa", snap_dir=str(snap), review_dir=str(reviews)) is True
    row = json.loads((snap / "7b328731-aaaa.goal.json").read_text(encoding="utf-8"))
    assert row["abandoned"] and "review_cid" not in row and "review_no_place" not in row and row["branch"] == "task/pie-js-39"
    assert not (reviews / "7b328731-aaaa.reviewer.json").exists() and (reviews / "other.reviewer.json").exists()


def test_the_panel_abandon_action_calls_mark_abandoned():
    # the room action POST route moved out of review-server into rigcore.panel.routes_room (2026-11-21): the abandon is `_act_abandon`
    source = conftest.read_source(os.path.join(ROOT, "devtools-stacks/rig-core/rigcore/panel/routes_room.py"))
    assert source.index("_rigcore_records.mark_abandoned(") > source.index("def _act_abandon(room):")


# ------------------------------------------------------------------------------------------ 4: an orphan stage was open at the close

def _close(root, name):
    tasks = root / "docs" / "TASKS"
    (tasks / "done").mkdir(exist_ok=True)
    (tasks / (name + ".md")).rename(tasks / "done" / (name + ".md"))
    _commit_all(root)


def test_a_follow_up_made_after_the_parent_closed_is_not_an_obsolete_stage(tmp_path):
    root = _project(tmp_path)
    _task(root, "ts-16")
    _task(root, "ts-16b", parent="ts-16")                  # a stage, open when the parent closes
    _commit_all(root)
    _close(root, "ts-16")
    _task(root, "ts-16e", parent="ts-16")                  # a follow-up, made after
    _commit_all(root)
    tasks = str(root / "docs" / "TASKS")
    assert taskfile.open_at_close(tasks, "ts-16", "ts-16b") is True
    assert taskfile.open_at_close(tasks, "ts-16", "ts-16e") is False
    assert taskfile.parent_in_done(tasks, {"parent": "ts-16"}, "ts-16b") == "ts-16"
    assert taskfile.parent_in_done(tasks, {"parent": "ts-16"}, "ts-16e") == "", "the file hold no longer refuses the follow-up"


def test_a_task_not_committed_yet_counts_as_made_after_the_close(tmp_path):
    root = _project(tmp_path)
    _task(root, "ts-16")
    _commit_all(root)
    _close(root, "ts-16")
    _task(root, "ts-16f", parent="ts-16")                  # written, never committed
    assert taskfile.parent_in_done(str(root / "docs" / "TASKS"), {"parent": "ts-16"}, "ts-16f") == ""


def test_where_git_cannot_tell_the_old_reading_stands(tmp_path):
    tasks = tmp_path / "docs" / "TASKS"
    (tasks / "done").mkdir(parents=True)
    (tasks / "done" / "p.md").write_text("x", encoding="utf-8")
    (tasks / "s.md").write_text("x", encoding="utf-8")
    assert taskfile.open_at_close(str(tasks), "p", "s") is None
    assert taskfile.parent_in_done(str(tasks), {"parent": "p"}, "s") == "p"
