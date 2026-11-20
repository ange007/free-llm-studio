"""Who fixes a hold: the rig fixes its own task files (task lifecycle plan D1, D2, 2026-11-04).

Measured on CT 109 (read-only, 2026-11-04; the replay fixture `fixtures/lifecycle_d_2026_11_04.json`): every `check_green_on_base` park was a file the rig
wrote (a split stage or a review improvement), 2,336 "its check ran on the base and proved nothing" lines in 7 days went to 34 stages re-measured every
`RETRY_S`, 18 splits sat on the owner for the form of a plan. D1: one reading of who acts next on a hold (`cause.who_fixes`, gathered by
`parked.hold_fix`) - shadow only: a journal line (`eligibility.fix_shadow`) and the inbox's `fixes` count. D2 (`lifecycle.who_fixes`, default on):
a rig-written file green on the base is closed as done; a check that proved nothing is measured once per base head and its stage re-cut (an owner's
file: one card); a split refused for its form waits for the next rig version, never a person. Off restores the parks and the cards.
"""
import json
import os
import sys
import time

import pytest

import conftest  # noqa: F401
from rigcore.common import cause, parked, taskfile
from test_check_measurable_before_dispatch import COMPONENT, NO_FILES, _component, _mods, _Sk
from test_check_measurable_before_dispatch import _repo as _onbase_repo
from test_check_measurable_before_dispatch import _task as _onbase_task
from test_rigcore_dispatcher import _load
from test_task_split import BIG, GOOD, PROJECT, _model, _mut, _repo, _split


@pytest.fixture(autouse=True)
def _whole_first_off():
    """These tests hold the splitter's own path for a task large by the count of its named files (BIG names five). Since 2026-11-20 such a task gets
    one whole room first (`tasks.whole_first`, tests/test_split_rules_2026_11_20.py): the rule is off here."""
    conftest.pin_setting("tasks.whole_first", False)

FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "lifecycle_d_2026_11_04.json")
STAGE_TEXT = "---\nid: {id}\nparent: {parent}\ncheck: npx vitest run a.test.ts\nacceptance: x\ngenerated_by: {by}\n---\n# s\n"
PARENT_TEXT = "---\nid: {id}\nacceptance: x\nblocked_on: split into {stages} (rig-autodispatch 2026-11-01)\n---\n# p\n\nDo p.\n"


def _write(root, project, task, text, place=""):
    folder = os.path.join(str(root), project, "docs", "TASKS", place) if place else os.path.join(str(root), project, "docs", "TASKS")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, task + ".md"), "w", encoding="utf-8") as fh:
        fh.write(text)


def _mkdir(path):
    path.mkdir(parents=True, exist_ok=True)
    return path


def _fixes(monkeypatch, on=True, fn=None):
    """`lifecycle.who_fixes` on (the default) or off, in the `parked` module the code under test reads (`fn`: a function of that code; a dispatcher
    load and the splitter's own load purge and re-import rigcore, so the module is found through the function's globals)."""
    monkeypatch.setattr(fn.__globals__["_parked"] if fn else sys.modules["rigcore.common.parked"], "fixes_on", lambda: on)


# ------------------------------------------------------------------------------------------------ D1: one reading of who fixes a hold

def test_the_who_fixes_table_never_gives_the_owner_a_rig_cause():
    rig_stage = {"rig": True, "stage": True, "sig": "f" * 16, "base": "b" * 40, "version": "v1"}
    assert cause.who_fixes("check_green_on_base", rig_stage)["actor"] == cause.FIX_DONE
    assert cause.who_fixes("check_green_on_base", {"rig": False})["actor"] == cause.FIX_OWNER, "the owner's file: one card"
    got = cause.who_fixes("check_base_unmeasured", rig_stage)
    assert got["actor"] == cause.FIX_RECUT and got["key"] == "proof:%s@%s" % ("f" * 16, "b" * 12)
    assert cause.who_fixes("check_base_unmeasured", {"rig": True, "base": "b" * 12})["actor"] == cause.FIX_WAIT, "an improvement: once per base head"
    assert cause.who_fixes("not_ready", {"rig": False})["actor"] == cause.FIX_OWNER
    assert cause.who_fixes("split_person", {"rig": False})["actor"] == cause.FIX_RECUT, "form: mended and re-cut, never a person"
    assert cause.who_fixes("split_person", {"unreadable": True, "version": "v1"}) == {
        "actor": cause.FIX_WAIT, "key": "planner:v1", "why": "no lane gave a readable plan: the planner is the rig's"}
    assert cause.who_fixes("check_no_runner", {"rig": False})["actor"] == cause.FIX_WAIT, "the runner is the rig's or the host's"
    assert cause.who_fixes("red_gate_same", {"conflict": True})["actor"] == cause.FIX_WAIT
    assert cause.who_fixes("red_gate_same", {})["actor"] == cause.FIX_OWNER
    assert cause.who_fixes("ladder", {"recut": "due"})["actor"] == cause.FIX_RECUT
    assert cause.who_fixes("ladder", {"recut": "used"})["actor"] == cause.FIX_OWNER, "owner policy: a failed re-cut is one card"
    assert cause.who_fixes("unread", {"cid": "abc"})["actor"] == cause.FIX_WAIT
    assert cause.who_fixes("held")["actor"] == "" and cause.who_fixes("")["actor"] == ""
    assert {cause.who_fixes(k)["actor"] for k in ("rejected", "base_moves", "ready_unmerged")} == {cause.FIX_OWNER}
    assert cause.who_fixes("empty", {"rig": False})["actor"] == cause.FIX_WAIT, "rooms that left nothing are the lanes', never the owner's card"


def test_who_wrote_the_file_is_read_from_its_generated_by_alone():
    assert taskfile.is_rig_written("---\nid: a\ngenerated_by: split\n---\n") and taskfile.is_rig_written({"generated_by": "review-improvements"})
    for owner in ("review", "operator", "owner", "agent", ""):
        assert not taskfile.is_rig_written("---\nid: a\ngenerated_by: %s\n---\n" % owner), owner


def test_the_facts_are_gathered_from_the_tree(tmp_path):
    root, folder = tmp_path / "projects", tmp_path / "goals"
    folder.mkdir()
    _write(root, "p", "t", PARENT_TEXT.format(id="t", stages="t-s1-a"))
    _write(root, "p", "t-s1-a", STAGE_TEXT.format(id="t-s1-a", parent="t", by="split"))
    _write(root, "p", "imp", STAGE_TEXT.format(id="imp", parent="t-s1-a", by="review-improvements"))
    _write(root, "p", "own", "---\nid: own\ncheck: npx vitest run a.test.ts\nacceptance: x\n---\n")
    fix = parked.hold_fix("check_base_unmeasured", "proved nothing", "p", "t-s1-a", str(root), str(folder), base="c" * 40)
    assert fix["actor"] == cause.FIX_RECUT and parked.proof_parent(str(root), "p", "t-s1-a") == "t"
    assert parked.hold_fix("check_base_unmeasured", "x", "p", "imp", str(root), str(folder))["actor"] == cause.FIX_WAIT, "no split parent"
    assert parked.hold_fix("check_base_unmeasured", "x", "p", "own", str(root), str(folder))["actor"] == cause.FIX_OWNER
    assert parked.hold_fix(parked.SPLIT_PERSON, "no usable plan after 3 attempts (1: ...)", "p", "own", str(root), str(folder))["actor"] == cause.FIX_WAIT
    assert parked.hold_fix("red_gate_same", "p: the branch does not merge into the base 9, it conflicts in: a", "p", "own", str(root),
                           str(folder))["actor"] == cause.FIX_WAIT


def test_the_inbox_counts_who_fixes_each_hold_and_acts_on_nothing():
    import rigcore.panel.inbox as inbox
    hold = {"kind": parked.CHECK_GREEN, "reason": "its check is green on the base before any work", "fix": {"actor": "done", "key": "base:x"}}
    row = {"id": "s1", "boxes": 0, "todo": 0, "room": {}, "owner_hold": hold, "cause": {}, "depends_on": ""}
    out = inbox.inbox_answer({"p": {"open": [row]}}, now=time.time())
    assert [c["task"] for c in out["cards"]] == ["s1"], "shadow: the card stays"
    assert out["fixes"] == {"by_actor": {"done": 1}, "cards_off": 1}


def test_the_dispatcher_says_who_fixes_a_hold_once_per_change(tmp_path):
    ad, mods = _load(tmp_path)
    eligibility = mods["eligibility"]
    ad.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(ad.GOAL_DIR)
    lines = []
    monkey = eligibility._explain
    said = monkey.say_line
    monkey.say_line = lines.append
    try:
        state = {}
        eligibility.fix_shadow(state, "p", "t", "check_no_runner", "its check cannot be measured (no_runner): x", "---\nid: t\n---\n")
        eligibility.fix_shadow(state, "p", "t", "check_no_runner", "its check cannot be measured (no_runner): x", "---\nid: t\n---\n")
    finally:
        monkey.say_line = said
    assert len(lines) == 1 and "shadow - who fixes it: wait (check_no_runner" in lines[0]
    assert eligibility._explain._LAST["fix_shadow"]["wait"] == 2


# ------------------------------------------------------------------------------------------------ D2 (a): green on the base, the rig's file -> done

def _green_world(tmp_path, monkeypatch, by):
    ad, mods = _load(tmp_path)
    eligibility = mods["eligibility"]
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    ad.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(ad.GOAL_DIR)
    _write(ad.PROJECTS_ROOT, "components/pie-js", "s1", STAGE_TEXT.format(id="s1", parent="p", by=by))
    green = "its check is green on the base before any work - done already, or it tests nothing (тест уже проходить)"
    monkeypatch.setattr(eligibility, "check_verdict", lambda project, text, state, run, task="?": ("check_green_on_base", green, ""))
    closed = []
    ad.rig_split = type("S", (), {"CLOSED_GREEN": ("g", "g"), "close_measured": staticmethod(
        lambda root, scratch, task, text, line, date, said=None: closed.append((task, line, said)) or ("abcdef123456", ""))})
    return ad, eligibility, closed


def test_a_file_the_rig_wrote_green_on_the_base_is_closed_as_done_and_parks_nothing(tmp_path, monkeypatch, capsys):
    ad, eligibility, closed = _green_world(tmp_path, monkeypatch, "split")
    _fixes(monkeypatch, fn=eligibility.check_on_base)
    ad._LAST.clear()
    assert ad.check_on_base((0, "components/pie-js", {"id": "s1"}), {}, True) is False
    assert closed == [("s1", "тест уже проходить", ("g", "g"))] and parked.read_parks(ad.GOAL_DIR) == {}
    assert "closed as done (commit abcdef12)" in capsys.readouterr().out
    closed.clear()
    text = open(os.path.join(ad.PROJECTS_ROOT, "components/pie-js", "docs", "TASKS", "s1.md"), encoding="utf-8").read()
    why = eligibility.door_fix("components/pie-js", "s1", text, "check_green_on_base", "green (x)", {}, True)
    assert closed and closed[0][0] == "s1" and "closed as done" in why, "a kept base answer on a later pass (`judge_task`) closes it too"
    assert eligibility.door_fix("components/pie-js", "s1", text, "check_green_on_base", "green (x)", {}, False) == "green (x)", "a dry run acts on nothing"
    assert "door_fix(project, task, text, code, why, state" in open(eligibility.__file__, encoding="utf-8").read().split("def judge_task", 1)[1].split(
        "def not_ready_hold", 1)[0], "judge_task asks it for every kept base answer"


def test_an_owners_file_green_on_the_base_and_the_switch_off_still_park_for_the_owner(tmp_path, monkeypatch):
    ad, _eligibility, closed = _green_world(tmp_path, monkeypatch, "review")
    _fixes(monkeypatch, fn=_eligibility.check_on_base)
    assert ad.check_on_base((0, "components/pie-js", {"id": "s1"}), {}, True) is False
    assert closed == [] and parked.read_parks(ad.GOAL_DIR)["components/pie-js/s1"]["kind"] == parked.CHECK_GREEN
    ad2, _e2, closed2 = _green_world(_mkdir(tmp_path / "off"), monkeypatch, "split")
    _fixes(monkeypatch, on=False, fn=_e2.check_on_base)
    assert ad2.check_on_base((0, "components/pie-js", {"id": "s1"}), {}, True) is False
    assert closed2 == [] and parked.read_parks(ad2.GOAL_DIR)["components/pie-js/s1"]["kind"] == parked.CHECK_GREEN, "off: as before"


def test_a_stored_green_park_of_the_rigs_file_and_a_split_person_park_hold_nothing(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    _write(root, "p", "s1", STAGE_TEXT.format(id="s1", parent="t", by="split"))
    _write(root, "p", "own", "---\nid: own\nacceptance: x\n---\n")
    parks = {"p/s1": {"kind": parked.CHECK_GREEN, "why": "green", "cid": "", "at": 1.0, "sig": parked.task_sig(str(root), "p", "s1")},
             "p/own": {"kind": parked.SPLIT_PERSON, "why": "stage 1: steps must be 1-6 short lines", "cid": "", "at": 1.0,
                       "sig": parked.task_sig(str(root), "p", "own")}}

    def hold(task):
        return parked.owner_hold_detail([], parks, "p", task, None, str(root))[0]
    monkeypatch.setattr(parked, "fixes_on", lambda: True)
    assert hold("s1") == "" and hold("own") == "", "the dispatcher closes the one and re-cuts the other: nobody's card"
    monkeypatch.setattr(parked, "fixes_on", lambda: False)
    assert hold("s1") == parked.CHECK_GREEN and hold("own") == parked.SPLIT_PERSON, "off: both are the owner's cards again"


# ------------------------------------------------------------------------------------------------ D2 (b), (d): a check that proved nothing

def test_a_check_that_proved_nothing_is_measured_once_per_base_head(tmp_path, monkeypatch):
    _measure, onbase, _plan = _mods()
    spec = "packages/core/src/__tests__/assets.test.ts"
    root = _onbase_repo(tmp_path, COMPONENT, [spec], _component)
    text = _onbase_task("npx vitest run " + spec, [spec])
    sk, cache = _Sk(NO_FILES, NO_FILES), {}
    onbase._serverkit.sk_call = sk
    assert onbase.dispatch_verdict(COMPONENT, root, text, cache, True, once=True)[0] == "check_base_unmeasured"
    for entry in cache.values():
        entry["at"] -= onbase.RETRY_S + 1
    assert onbase.dispatch_verdict(COMPONENT, root, text, cache, True, once=True)[0] == "check_base_unmeasured"
    assert len(sk.calls) == 1, "the same head and command: never run again"
    assert onbase.dispatch_verdict(COMPONENT, root, text, cache, True)[0] == "check_base_unmeasured" and len(sk.calls) == 2, \
        "without `once` (the switch off): asked again after RETRY_S, as before"


def _proof_world(tmp_path, monkeypatch, by="split"):
    ad, mods = _load(tmp_path)
    ad.PROJECTS_ROOT = str(tmp_path / "projects")
    ad.GOAL_DIR = str(tmp_path / "goals")
    os.makedirs(ad.GOAL_DIR)
    project = "components/pie-js"
    _write(ad.PROJECTS_ROOT, project, "t-s1-a", PARENT_TEXT.format(id="t-s1-a", stages="t-s1-a-s1-x, t-s1-a-s2-y"))
    _write(ad.PROJECTS_ROOT, project, "t-s1-a-s1-x", STAGE_TEXT.format(id="t-s1-a-s1-x", parent="t-s1-a", by=by))
    why = "its check ran on the base and proved nothing (`npx vitest run a.test.ts`: код 1 - без жодного звіту про тести)"
    monkeypatch.setattr(mods["eligibility"], "check_verdict", lambda project, text, state, run, task="?": ("check_base_unmeasured", why, ""))
    ad.rig_onbase = type("O", (), {"checkout_head": staticmethod(lambda root: "d" * 40)})
    _fixes(monkeypatch, fn=mods["eligibility"].check_on_base)
    return ad, mods, project


def test_a_stage_the_rig_wrote_whose_check_proved_nothing_re_cuts_its_parent_once_per_base_head(tmp_path, monkeypatch, capsys):
    ad, mods, project = _proof_world(tmp_path, monkeypatch)
    state = {}
    assert ad.check_on_base((0, project, {"id": "t-s1-a-s1-x"}), state, True) is False
    assert state["proof"][project + "/t-s1-a-s1-x"]["base"] == "d" * 12 and parked.read_parks(ad.GOAL_DIR) == {}, "no owner card"
    assert "its parent t-s1-a is cut again" in capsys.readouterr().out
    asked = []

    def run_split(root, project_, task, complete, scratch, **kw):
        asked.append((task, kw))
        return {"status": "split", "stages": ["t-s1-a-s3-z"], "retired": ["t-s1-a-s1-x"]}
    ad.rig_split = type("S", (), {"run_split": staticmethod(run_split), "recut_note": staticmethod(
        lambda tasks_dir, task, burned, told="", why="": "RE-CUT %s %s: %s" % (burned, why, told))})
    ad.split_complete_for = ad.split_alt_complete_for = lambda task: None
    ad.tell = lambda *a, **k: True
    assert ad.recut_pass([], state, True) is True, "the stage is not a candidate any more: its finding names it"
    task, kw = asked[0]
    assert task == "t-s1-a" and kw["recut"] == {"stage": "t-s1-a-s1-x", "why": mods["picking"].PROOF_WHY} and kw["form_waits"] is True
    assert "proved nothing" in kw["extra"] and kw["burned"] == ""
    entry = parked.read_recuts(ad.GOAL_DIR)[project + "/t-s1-a"]
    assert entry["proof_status"] == "split" and "sig" not in entry, "kept beside the burned-stage re-cut, which it never uses up"
    assert ad.recut_pass([], state, True) is False and len(asked) == 1, "the same parent brief and base head: never twice"
    assert mods["taskstate"].proof_due(project, "t-s1-a-s1-x", state) == ("", {})


def test_an_owners_file_whose_check_proved_nothing_is_one_owner_card(tmp_path, monkeypatch):
    ad, mods, project = _proof_world(tmp_path, monkeypatch, by="review")
    state = {}
    assert ad.check_on_base((0, project, {"id": "t-s1-a-s1-x"}), state, True) is False
    park = parked.read_parks(ad.GOAL_DIR)[project + "/t-s1-a-s1-x"]
    assert park["kind"] == cause.PARK_CHECK_UNMEASURABLE and not state.get("proof")
    assert mods["explain"].hold_code(ad._LAST["held"][-1]["why"]) == "check_base_unmeasured"
    kind, _why = parked.owner_hold_detail([], parked.read_parks(ad.GOAL_DIR), project, "t-s1-a-s1-x", None, ad.PROJECTS_ROOT, folder=ad.GOAL_DIR)
    assert kind == cause.PARK_CHECK_UNMEASURABLE, "one card, held until the owner edits the file"


# ------------------------------------------------------------------------------------------------ D2 (c): a split refused for its form waits for the rig

def test_a_plan_refused_for_its_form_asks_no_person_and_writes_nothing(tmp_path):
    root = _repo(tmp_path, {"big-1": BIG})
    bad = _mut(lambda p: p["stages"][0]["files"].extend(["src/c.ts", "src/d.ts"]))
    res = _split().run_split(str(root), PROJECT, "big-1", _model(bad), str(tmp_path / "projects"), write=True, date="2026-11-04", form_waits=True)
    assert res["status"] == "refused" and "touches 5 files" in res["why"] and "a person decides" not in res["why"]
    assert "blocked_on" not in (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8"), "nothing written"
    res = _split().run_split(str(root), PROJECT, "big-1", _model("prose only"), str(tmp_path / "projects"), write=True, form_waits=True)
    assert res["status"] == "unavailable", "an unreadable answer is the planner's: retried, never a person"
    assert _split().run_split(str(root), PROJECT, "big-1", _model(GOOD), str(tmp_path / "projects"), write=False, form_waits=True)["status"] == "split"


def test_the_dispatcher_holds_a_refused_split_until_the_rig_or_the_brief_changes(tmp_path, monkeypatch):
    from test_task_split import _ad, _candidates
    root = _repo(tmp_path, {"big-1": BIG})
    ad = _ad(tmp_path)
    _fixes(monkeypatch, fn=ad.pick_after_split)
    model = _model(_mut(lambda p: p["stages"][0]["files"].extend(["src/c.ts", "src/d.ts"])))
    ad.split_complete_for = lambda task: model
    told = []
    ad.tell = lambda text, **kw: told.append(text) or True
    state = {}
    assert ad.pick_after_split(_candidates("big-1"), state, True) is None
    assert state["split"]["big-1"]["status"] == "refused" and told == [], "no person, no card"
    asked = len(model.calls)
    assert ad.pick_after_split(_candidates("big-1"), state, True) is None and len(model.calls) == asked, "the same key: no model call"
    assert ad.hold_code(ad._LAST["held"][-1]["why"]) == "split_refused"
    monkeypatch.setattr(ad.pick_after_split.__globals__["_parked"], "rig_version", lambda: "next")
    ad.pick_after_split(_candidates("big-1"), state, True)
    assert len(model.calls) > asked, "a new rig version cuts it again"
    assert "blocked_on" not in (root / "docs" / "TASKS" / "big-1.md").read_text(encoding="utf-8")


def test_the_splitters_own_person_mark_is_lifted_with_the_switch_on():
    s = _split()
    mark = "wants a split by a person: stage 1: steps must be 1-6 short lines - a person decides: what each stage's steps are (rig-autodispatch 2026-10-27)"
    assert s.is_parse_park(mark, form=True) and not s.is_parse_park(mark)
    assert not s.is_parse_park("needs a person: x", form=True) and not s.is_parse_park("waiting for the owner", form=True)


# ------------------------------------------------------------------------------------------------ the replay of the live data, 2026-11-04

# The independent review's blame of the same parks (docs/research/2026-11-03-task-lifecycle-independent-review.md, section 2): (task, rig, env, unclear)
REVIEW = {"ladder": (6, 3, 0, 1), "split_person": (0, 21, 1, 0), "check_green_on_base": (0, 13, 0, 0), "empty": (0, 3, 2, 3),
          "red_gate_same": (0, 4, 0, 0), "check_unmeasurable": (3, 0, 0, 0), "unread": (0, 2, 0, 0)}
RETRY_S = 600


@pytest.fixture(scope="module")
def live():
    with open(FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


def _live_tree(tmp_path, live):
    """The live task files' facts as a tree: who wrote each, its parent, whether that parent says it was split; the re-cuts made."""
    root, folder = tmp_path / "projects", tmp_path / "goals"
    folder.mkdir()
    split_parents = {}
    for key, f in live["tasks"].items():
        if f.get("parent") and f.get("parent_split"):
            split_parents.setdefault("%s/%s" % (key.rsplit("/", 1)[0], f["parent"]), []).append(key.rsplit("/", 1)[1])
    for key, f in live["tasks"].items():
        if f["place"] == "missing":
            continue
        project, task = key.rsplit("/", 1)
        head = "id: %s\n" % task + ("generated_by: %s\n" % f["generated_by"] if f.get("generated_by") else "") + (
            "parent: %s\n" % f["parent"] if f.get("parent") else "") + ("blocked_on: split into %s\n" % ", ".join(split_parents[key])
                                                                        if key in split_parents else "")
        _write(root, project, task, "---\n%s---\n# %s\n" % (head, task), "" if f["place"] == "open" else f["place"])
    for key, stages in split_parents.items():
        project, task = key.rsplit("/", 1)
        if key not in live["tasks"]:
            _write(root, project, task, PARENT_TEXT.format(id=task, stages=", ".join(stages)))
    for key, entry in live["recuts"].items():
        project, parent = key.rsplit("/", 1)
        text = parked._task_text(str(root), project, parent) or ""
        parked.note_recut(str(folder), project, parent, taskfile.brief_sig(text), entry.get("stage") or "", entry.get("status") or "")
    return str(root), str(folder)


def _head_at(heads, at):
    got = ""
    for stamp, sha in heads:
        if stamp <= at:
            got = sha
    return got


def test_replay_d1_agrees_with_the_independent_blame_of_the_live_parks(tmp_path, live, monkeypatch):
    monkeypatch.setattr(parked, "recut_on", lambda: True)
    root, folder = _live_tree(tmp_path, live)
    by_kind, fate = {}, []
    for key, park in live["parks"].items():
        project, task = key.rsplit("/", 1)
        actor = parked.hold_fix(park["kind"], park["why"], project, task, root, folder)["actor"]
        by_kind.setdefault(park["kind"], []).append(actor)
        if park["closed"] == "task done":
            fate.append(actor != cause.FIX_OWNER)
    weighted, total = 0.0, 0
    for kind, (task_, rig, env, _unclear) in REVIEW.items():
        actors = by_kind.get(kind) or []
        if not actors or task_ + rig + env == 0:
            continue
        p = sum(1 for a in actors if a == cause.FIX_OWNER) / float(len(actors))
        q = task_ / float(task_ + rig + env)
        weighted += len(actors) * (1.0 - abs(p - q))
        total += len(actors)
    agreement = weighted / total
    print("D1 replay: %d parks, owner share by kind %s; agreement with the review's blame %.1f %% over %d parks of its kinds; "
          "closed 'task done' parks the map gives a rig actor: %d of %d" % (
              len(live["parks"]), {k: "%d/%d" % (sum(1 for a in v if a == "owner"), len(v)) for k, v in sorted(by_kind.items())},
              100 * agreement, total, sum(fate), len(fate)))
    assert agreement >= 0.9


def test_replay_d2_counts_per_case(tmp_path, live, monkeypatch):
    monkeypatch.setattr(parked, "recut_on", lambda: True)
    monkeypatch.setattr(parked, "fixes_on", lambda: True)
    root, folder = _live_tree(tmp_path, live)
    tasks = live["tasks"]
    rig = {k for k, f in tasks.items() if f.get("generated_by") in taskfile.RIG_WRITERS}

    # (a) check_green_on_base: every park was a card while it held; with the switch on only an owner's file is one
    greens = [k for k, p in live["parks"].items() if p["kind"] == parked.CHECK_GREEN]
    old_a = len(greens)
    new_a, new_a_rig = 0, 0
    for key in greens:
        project, task = key.rsplit("/", 1)
        if tasks[key]["place"] == "open":          # a live park: does it still hold the task for the owner?
            store = {key: dict(live["parks"][key], sig=parked.task_sig(root, project, task), cid="")}
            card = bool(parked.owner_hold_detail([], store, project, task, None, root, folder=folder, write=False)[0])
        else:                                      # closed since: what the map says it would have been while it held
            card = parked.hold_fix(parked.CHECK_GREEN, live["parks"][key]["why"], project, task, root, folder)["actor"] == cause.FIX_OWNER
        new_a += card
        new_a_rig += card and key in rig
    # (b) "proved nothing": base runs in the 7 days before and after
    proved = live["held"].get("check_base_unmeasured") or {}
    old_b = new_b_once = new_b = new_b_week = 0
    start = live["at"] - 7 * 86400 + 3600              # a stage first held after the window's first hour is a new dead stage of this week
    for key, stamps in proved.items():
        heads = live["heads"].get(key.rsplit("/", 1)[0]) or []
        last, seen = None, set()
        for at in sorted(stamps):
            head = _head_at(heads, at)
            if last is None or at - last[0] > RETRY_S or head != last[1]:
                old_b += 1
                last = (at, head)
            seen.add(head)
        new_b_once += len(seen)
        f = tasks.get(key) or {}
        stage = key in rig and f.get("generated_by") == "split" and f.get("parent_split")
        runs = 1 if (stage or key not in rig) else len(seen)          # re-cut (the stage retires) or one owner card; else once per head
        new_b += runs                                                 # the install week: every dead stage measured once more
        new_b_week += runs if min(stamps) > start else 0              # a week after it: only the stages that died this week
    # (c) a split refused for its form: open split_person parks were owner cards; now none is
    persons = [k for k, p in live["parks"].items() if p["kind"] == parked.SPLIT_PERSON and not p["closed"]]
    new_c = sum(1 for k in persons if parked.hold_fix(parked.SPLIT_PERSON, live["parks"][k]["why"], *k.rsplit("/", 1), root=root,
                                                       folder=folder)["actor"] == cause.FIX_OWNER)
    # (d) an owner's file held silently at the door: no card before, one each now
    owners_d = sorted(k for k in proved if k not in rig and tasks.get(k, {}).get("place") == "open")
    aria = "components/vue-edit-form-inputs/efi-a11y-aria-on-wrapper-div-s6-aria-attributes-through-edit-form-s3-rewrite-aria-attributes-spec-control-lev"
    print("D2 replay: (a) check_green_on_base cards %d -> %d, of them on rig-written files %d -> %d (rig-written %d of %d); (b) 'proved nothing' "
          "base runs/7 d %d -> %d once per head, %d with the re-cut / owner card in the install week (%d tasks), %d a week after (stages that died "
          "that week); (c) split_person owner cards %d -> %d; (d) owner-written door holds with no card %d -> 0, cards %s; live card %s: "
          "generated_by %s, case %s" % (
              old_a, new_a, sum(1 for k in greens if k in rig), new_a_rig, sum(1 for k in greens if k in rig), len(greens), old_b, new_b_once,
              new_b, len(proved), new_b_week, len(persons), new_c, len(owners_d), owners_d, aria.rsplit("/", 1)[1][:40],
              tasks[aria]["generated_by"], "a" if aria in rig else "d"))
    assert new_a_rig == 0 and new_a == sum(1 for k in greens if k not in rig), "only an owner's file is a card"
    # one run per dead stage is the floor of this rule (34 in the replayed week against the plan's 25): fewer needs the splitter to stop cutting
    # stages whose check cannot report (efficiency plan step 2, the readiness rules per stage)
    assert new_b == len(proved) and new_b * 50 < old_b and new_b_once < old_b
    assert new_c == 0
    assert aria in rig, "the live card is case (a): the splitter wrote the stage"
