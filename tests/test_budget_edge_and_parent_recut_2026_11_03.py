"""A green room is not cut, the base's failures are read where they are kept, a burned stage of a stage re-cuts its parent once (lifecycle plan C).

Measured on CT 109, 2026-11-03: 3 of 9 live ladder parks had the task check measured green on the room's head AFTER the action-budget cut -
`outcome.gate_green` reads the record and measures nothing; `parked.is_base_red` read `base-red.json`, a file nothing wrote; 8 of 16 cards were a
depth-2 stage parked on its first cut. Now: at the budget edge an unmeasured head gets one run of the task check (`handover.green_at_the_edge`,
setting `lifecycle.measure_at_budget_edge`); the base's failures are `gate.basered.base_failures` (the per-head store); a burned stage of a stage
makes the dispatcher cut its PARENT once more (`parked.recut_state`, `split.run_split(recut=)`, setting `lifecycle.parent_recut`), and only a second
burn - or a re-cut that fails - is one owner card.
"""
import copy
import threading
import time
import importlib

import pytest

import conftest  # noqa: F401
from rigcore.common import parked, taskfile
from test_a_room_past_the_merged_rooms_budget_hands_its_stage_back import _room, world  # noqa: F401 - the fixture
from test_task_split import BIG, GOOD, PROJECT, _git, _model, _repo, _split, _stage


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)

HEAD = "abc1234def"


# ------------------------------------------------------------------------------------------------ C1: measured once at the budget edge

CHECK = "npx vitest run a.test.ts"


def _checks(H, store, monkeypatch, green, release=None, boom=False):
    """The task check, stubbed: it records the run, waits for `release` (a test's threading.Event) and writes its verdict as the real one does."""
    ran = []

    def run(cid):
        ran.append(cid)
        if release is not None:
            assert release.wait(10), "the test never released the check"
        if boom:
            raise RuntimeError("serverkit did not answer")
        store[cid].update(check_cmd=CHECK, check_head=HEAD, check_green=green, check_line="1 passed" if green else "1 failed")
        return green, store[cid]["check_line"]
    monkeypatch.setattr(H._check, "check_gate_run", run)
    return ran


def _edge(H, store, cid, steps=250):
    """One poll at the budget edge; the measuring thread it started (if any) is joined, so the next poll sees its verdict."""
    got = H.end_over_action_budget(cid, store[cid], steps)
    for thread in list(H._EDGE_RUNS.values()):
        thread.join(10)
    return got


def test_the_check_runs_off_the_events_loop_and_the_room_is_not_cut_while_it_is_pending(world, monkeypatch):
    H, store, notes, state = world
    release = threading.Event()
    ran = _checks(H, store, monkeypatch, True, release=release)
    _room(store, "r1", check_cmd=CHECK, check_head="0ld0ld0ld0", check_green=False)
    started = time.time()
    assert H.end_over_action_budget("r1", store["r1"], 250) is False and time.time() - started < 5, "the poll returns at once: the check runs in a thread"
    thread = H._EDGE_RUNS.get("r1")
    assert thread is not None and thread.daemon and thread is not threading.current_thread()
    assert H.end_over_action_budget("r1", store["r1"], 255) is False and "ladder_state" not in store["r1"], "pending: no cut"
    assert store["r1"][H.EDGE_MARK]["head"] == HEAD and not store["r1"][H.EDGE_MARK].get("done")
    release.set()
    thread.join(10)
    assert ran == ["r1"], "one run, however many polls came while it ran"
    assert store["r1"][H.EDGE_MARK]["done"] and store["r1"][H.EDGE_MARK]["green"] is True
    assert _edge(H, store, "r1", 260) is False and "ladder_state" not in store["r1"] and ran == ["r1"], "measured green: no cut, nothing runs again"


def test_a_red_or_failed_measurement_cuts_on_the_next_poll_and_a_measured_head_runs_nothing(world, monkeypatch):
    H, store, notes, state = world
    ran = _checks(H, store, monkeypatch, False)
    _room(store, "r1", check_cmd=CHECK)
    assert _edge(H, store, "r1") is False and ran == ["r1"], "the first poll starts the run"
    assert H.end_over_action_budget("r1", store["r1"], 251) is True and store["r1"]["ladder_state"]["by"] == "actions", "measured red: cut as before"
    _room(store, "r2", check_cmd=CHECK, check_head=HEAD, check_green=False)
    assert H.end_over_action_budget("r2", store["r2"], 250) is True and ran == ["r1"], "its head is measured red already: no run"
    ran = _checks(H, store, monkeypatch, True, boom=True)
    _room(store, "r3", check_cmd=CHECK)
    assert _edge(H, store, "r3") is False and ran == ["r3"]
    assert "did not run" in store["r3"][H.EDGE_MARK]["why"] and H.end_over_action_budget("r3", store["r3"], 251) is True, "a run that failed: cut"


def test_a_run_still_pending_after_the_deadline_is_given_up_and_the_room_is_cut(world, monkeypatch):
    H, store, notes, state = world
    ran = _checks(H, store, monkeypatch, True)
    _room(store, "r1", check_cmd=CHECK, **{H.EDGE_MARK: {"head": HEAD, "at": time.time() - H.EDGE_DEADLINE_S + 60}})
    assert H.end_over_action_budget("r1", store["r1"], 250) is False and ran == [], "inside the deadline: pending (a thread of this process, or one lost to a restart)"
    store["r1"][H.EDGE_MARK]["at"] = time.time() - H.EDGE_DEADLINE_S - 1
    assert H.end_over_action_budget("r1", store["r1"], 251) is True and ran == [], "past it: cut as before, nothing started again"
    assert H.EDGE_DEADLINE_S == 30 * 60


def test_the_run_waits_for_another_measurement_of_the_same_room(world, monkeypatch):
    H, store, notes, state = world
    ran = _checks(H, store, monkeypatch, True)
    import rigcore.handover_edge as handover_edge
    monkeypatch.setattr(handover_edge, "EDGE_WAIT_STEP_S", 0)
    _room(store, "r1", check_cmd=CHECK, rig_step={"measurement": {"at": time.time(), "until": time.time() + 600}})
    assert H.end_over_action_budget("r1", store["r1"], 250) is False
    thread = H._EDGE_RUNS.get("r1")
    threading.Event().wait(0.3)
    assert ran == [], "the merge loop's own run of this room's check is in flight: no second run beside it"
    store["r1"].pop("rig_step")
    thread.join(10)
    assert ran == ["r1"] and store["r1"][H.EDGE_MARK]["green"] is True


def test_the_switch_off_and_a_record_with_no_check_cut_on_the_record_alone(world, monkeypatch):
    H, store, notes, state = world
    ran = _checks(H, store, monkeypatch, True)
    _room(store, "r0")
    assert H.end_over_action_budget("r0", store["r0"], 250) is True and ran == [], "no check on the record: nothing to measure"
    import rigcore.common.settings as settings
    real = settings.get
    monkeypatch.setattr(settings, "get", lambda key, project=None: False if key == H.EDGE_SETTING else real(key, project))
    _room(store, "r1", check_cmd=CHECK)
    assert H.end_over_action_budget("r1", store["r1"], 250) is True and ran == []


# ------------------------------------------------------------------------------------------------ C2: the base's failures, from the per-head store

def test_the_bases_own_red_is_read_from_the_per_head_store_and_the_old_file_is_gone(monkeypatch):
    basered = importlib.import_module("rigcore.gate.basered")
    seen = []
    monkeypatch.setattr(basered._git, "branch_head", lambda cid, project: "b" * 40)
    monkeypatch.setattr(basered._onbase, "failures_on_base", lambda project, head, store, run=True, **kw: seen.append((head, store, run)) or
                        {"state": "red", "ids": {}, "broken": "x.ts:1 boom"})
    assert basered.base_failures("demo")["broken"] == "x.ts:1 boom" and seen == [("b" * 40, basered._config.BASE_FAILURES, False)], "read, never a run"
    assert basered.is_base_red("demo", {"test_green": False, "test_line": "Tests 1 passed · 2 test files failed to load"})
    assert not basered.is_base_red("demo", {"test_green": True, "test_line": "2 test files failed to load"})
    for gone in ("BASE_FILE", "BASE_RED_TTL_S", "note_base_red", "read_base_red", "is_base_red"):
        assert not hasattr(parked, gone), gone


# ------------------------------------------------------------------------------------------------ C3: a burned stage of a stage re-cuts its parent

PARENT, STAGE = "t-s2-a", "t-s2-a-s1-x"
SPLIT_PARENT = "---\nid: t-s2-a\nfiles: src/a.ts\nblocked_on: split into t-s2-a-s1-x, t-s2-a-s2-y (rig-autodispatch 2026-11-01)\n---\n# a\n\nDo a.\n"


def _tree(tmp_path, parent_text=SPLIT_PARENT):
    root, folder = tmp_path / "projects", tmp_path / "goals"
    tasks = root / "p" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    folder.mkdir()
    (tasks / (PARENT + ".md")).write_text(parent_text, encoding="utf-8")
    (tasks / (STAGE + ".md")).write_text("---\nid: %s\nparent: %s\n---\n# x\n" % (STAGE, PARENT), encoding="utf-8")
    return str(root), str(folder), tasks


@pytest.fixture(autouse=True)
def _recut_on(monkeypatch):
    monkeypatch.setattr(parked, "recut_on", lambda: True)


def test_the_parent_of_a_stage_of_a_stage_is_re_cut_once_per_brief(tmp_path):
    root, folder, tasks = _tree(tmp_path)
    assert parked.stage_parent(root, "p", STAGE) == PARENT and parked.stage_parent(root, "p", PARENT) == ""
    assert parked.recut_state(folder, root, "p", STAGE) == parked.RECUT_DUE
    assert parked.recut_state(folder, root, "p", PARENT) == "", "a stage that can still be cut is cut, not re-cut"
    parked.note_recut(folder, "p", PARENT, taskfile.brief_sig(SPLIT_PARENT), STAGE, "split", ["t-s2-a-s3-z"])
    assert parked.recut_state(folder, root, "p", STAGE) == parked.RECUT_USED
    (tasks / (PARENT + ".md")).write_text(SPLIT_PARENT.replace("t-s2-a-s2-y", "t-s2-a-s3-z"), encoding="utf-8")
    assert parked.recut_state(folder, root, "p", STAGE) == parked.RECUT_USED, "the re-cut rewrites only blocked_on: the same brief, never twice"
    (tasks / (PARENT + ".md")).write_text(SPLIT_PARENT.replace("Do a.", "Do a, and b."), encoding="utf-8")
    assert parked.recut_state(folder, root, "p", STAGE) == parked.RECUT_DUE, "the owner edited the parent's brief: one more"
    (tasks / (PARENT + ".md")).write_text(SPLIT_PARENT.replace("blocked_on: split into t-s2-a-s1-x, t-s2-a-s2-y (rig-autodispatch 2026-11-01)\n", ""),
                                          encoding="utf-8")
    assert parked.recut_state(folder, root, "p", STAGE) == "", "a parent that does not say it was split has nothing to re-cut"


def test_the_burned_stage_is_no_owner_card_until_its_parents_re_cut_is_used(tmp_path, monkeypatch):
    root, folder, _tasks = _tree(tmp_path)
    burned = {"_cid": "aaaaaaaa-1", "task": STAGE, "project": "p", "created": "2026-11-03T10:00:00Z", "ceiling_cut": True, "branch": "task/x",
              "ladder_state": {"rung": "park", "lane": "", "why": "it burned its budget", "at": 1_900_000_000.0, "by": "actions", "told": True}}
    parks = {"p/%s" % STAGE: {"kind": "ladder", "why": "it burned", "cid": "aaaaaaaa", "branch": "task/x", "at": 1_900_000_000.0}}

    def hold(p=None):
        return parked.owner_hold_detail([burned], p or {}, "p", STAGE, None, root, folder=folder, write=False)
    assert hold() == ("", ""), "the dispatcher re-cuts its parent: nobody's card"
    assert hold(parks) == ("", ""), "a ladder park written before the parent could be re-cut does not hold it either"
    parked.note_recut(folder, "p", PARENT, taskfile.brief_sig(SPLIT_PARENT), "t-s2-a-s1-w", "split")
    assert hold() == ("", ""), "2026-11-11: after the re-cut the rig's last move is one final room (`parked.final_state`), still nobody's card"
    parked.note_final(folder, "p", STAGE, "v0", "", "no free agent lane's head clears the floor")
    kind, why = hold()
    assert kind == "ladder" and "re-cut once already" in why and "no final attempt" in why, "a second burn of a re-cut parent is the owner's one card"
    import json
    import os
    os.remove(os.path.join(folder, parked.RECUT_FILE))
    assert hold() == ("", "")
    monkeypatch.setattr(parked, "recut_on", lambda: False)
    assert hold()[0] == "ladder", "the switch off: the old park"
    assert json.dumps(parked.read_recuts(folder)) == "{}"


def test_the_ladders_end_of_such_a_stage_parks_nothing_and_names_the_parent(world, tmp_path, monkeypatch):
    H, store, notes, state = world
    tasks = tmp_path / "canvas" / "demo" / "docs" / "TASKS"
    tasks.mkdir(parents=True)
    stage, deeper = "pie-js-30-s3-a-slug", "pie-js-30-s3-a-slug-s1-a-part"
    (tasks / (stage + ".md")).write_text("---\nid: %s\nblocked_on: split into %s (rig-autodispatch 2026-11-01)\n---\n# x\n" % (stage, deeper), encoding="utf-8")
    (tasks / (deeper + ".md")).write_text("---\nid: %s\nparent: %s\ncheck: npx vitest run a.test.ts\n---\n# x\n" % (deeper, stage), encoding="utf-8")
    monkeypatch.setattr(H._config, "CANVAS_PROJECT_ROOT", str(tmp_path / "canvas"))
    monkeypatch.setattr(H._check, "check_gate_run", lambda cid: (None, ""))
    _room(store, "r2", task=deeper)
    assert H.end_over_action_budget("r2", store["r2"], 120) is True
    ladder = store["r2"]["ladder_state"]
    assert ladder["rung"] == "park" and ladder["recut_parent"] == stage and not store["r2"].get("task_parked")
    assert parked.read_parks(str(tmp_path)) == {}, "no owner park"
    assert any(n[0] == "card" and n[2] == H._i18n.t("lanes.recut_parent", why=ladder["why"], parent=stage) for n in notes)


def test_the_splitter_re_cuts_a_split_parent_from_what_is_left(tmp_path):
    sp = _split()
    root = _repo(tmp_path, {"big-1": BIG})
    first = sp.run_split(str(root), PROJECT, "big-1", _model(GOOD), str(tmp_path / "projects"), write=True, date="2026-11-01")
    assert first["status"] == "split", first
    s1, s2, s3 = first["stages"]
    (root / "docs" / "TASKS" / "done").mkdir()
    _git(root, "mv", "docs/TASKS/%s.md" % s1, "docs/TASKS/done/%s.md" % s1)
    _git(root, "commit", "-q", "-m", "s1 merged")
    before = (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8")
    burned = s2 + "-s1-a-part"
    again = {"stages": [_stage("c-alone", ["src/c.ts"], ["src/__tests__/c.test.ts"], "npx vitest run src/__tests__/c.test.ts"),
                        copy.deepcopy(GOOD["stages"][2])]}
    again["stages"][1]["slug"] = "e-again"
    model = _model(again)
    told = sp.recut_note(str(root / "docs" / "TASKS"), "big-1", burned, "FINDINGS: d.ts is too big")
    res = sp.run_split(str(root), PROJECT, "big-1", model, str(tmp_path / "projects"), write=True, date="2026-11-03", force=True, ended=True,
                       extra=told, recut={"stage": burned})
    assert res["status"] == "split", res
    assert res["stages"] == ["big-1-s4-c-alone", "big-1-s5-e-again"], "numbered on after every stage the parent ever had"
    assert res["retired"] == ["docs/TASKS/%s.md" % s2, "docs/TASKS/%s.md" % s3]
    listed = set(_git(root, "ls-tree", "-r", "--name-only", "HEAD", "docs/TASKS").split())
    assert "docs/TASKS/rejected/%s.md" % s2 in listed and "docs/TASKS/%s.md" % s2 not in listed and "docs/TASKS/done/%s.md" % s1 in listed
    assert "Retired: its parent big-1 was cut again after %s" % burned in _git(root, "show", "HEAD:docs/TASKS/rejected/%s.md" % s3)
    after = _git(root, "show", "HEAD:docs/TASKS/big-1.md")
    assert "big-1-s4-c-alone, big-1-s5-e-again" in after and taskfile.brief_sig(after) == taskfile.brief_sig(before), "only blocked_on moved"
    asked = model.calls[0][1]
    assert "THIS IS A RE-CUT" in asked and s1 in asked and "d.ts is too big" in asked
    assert sp.run_split(str(root), PROJECT, "big-1", _model(again), str(tmp_path / "projects"), write=False, force=True)["status"] == "has-stages", \
        "a plain split of a split parent still refuses"
