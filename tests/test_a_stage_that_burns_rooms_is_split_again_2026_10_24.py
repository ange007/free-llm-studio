"""rig-dispatch-2026-10-21-a-stage-that-burns-rooms-is-split-again-not-reopened (owner, 2026-10-24).

pie-js-30-s3 burned eight rooms on one brief (four out of steps, every review the same finding); its park was lifted with `cleared_on` and cost
three more rooms; the operator then cut s3 into s3-s5 by hand. 96ad2c31 (an efi stage) was ended by the action budget and parked for the owner.
Now: a stage whose rooms burned - its ladder ended, out of steps on the last rung, the action budget, the same failure in two rooms - is cut once
more into smaller stages by the rig, each with its own check and carrying what the burned rooms left; a stage of a stage is the bound and goes to
the owner; and a `cleared_on` alone never reopens the brief its rooms burned (an edit of the brief does)."""
import os

import pytest

import conftest

import test_rejected_task_ladder as R
import test_scout as T

from rigcore.common import attempts, basebranch, handover_note, i18n, ladder, parked


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)

STAGE = "t-1-s2-the-step"
DEEPER = STAGE + "-s1-a-part"
KEY = {"where": "src/doc.ts:40", "what": "paintStack computes the lowerStackKey from this.objects but paints the passed slice", "severity": "major"}
KEY2 = {"where": "src/doc.ts:210", "what": "the lowerStackKey is computed from this.objects, not the slice that paintStack paints", "severity": "major"}
LATER = 4102444800.0


def room(cid, created, findings, task=STAGE, lane="code", **extra):
    row = {"_cid": cid, "task": task, "project": "libs/x", "created": created, "review_verdict": "changes", "review_findings": list(findings),
           "review_rounds_history": [{"round": 1, "at": LATER, "verdict": "changes", "findings": list(findings)}],
           "model_ladder": {"own": "code", "lanes": ["code", "strong"]}, "model_failures": {lane: 1}}
    row.update(extra)
    return row


def repo(tmp_path, task, text=None):
    tasks = tmp_path / "libs" / "x" / "docs" / "TASKS"
    tasks.mkdir(parents=True, exist_ok=True)
    (tasks / (task + ".md")).write_text(text or "---\nid: %s\nacceptance: x\n---\n# T\n\nDo it.\n" % task, encoding="utf-8")
    return str(tmp_path)


# ---------------------------------------------------------------------------------------------------- the bound and the end of a ladder

def test_the_depth_of_a_cut_bounds_the_re_split():
    assert [ladder.cut_depth(t) for t in ("t-1", STAGE, DEEPER)] == [0, 1, 2]
    assert ladder.cuttable("t-1") and ladder.cuttable(STAGE) and not ladder.cuttable(DEEPER)
    assert [ladder.end_rung(t) for t in ("t-1", STAGE, DEEPER)] == ["split", "split", "park"]


def test_a_stage_whose_every_rung_failed_is_cut_once_more_and_a_stage_of_a_stage_goes_to_the_owner():
    lad = ["code", "strong", "last-chance"]
    spent = {"code": 1, "strong": 1, "last-chance": 1}
    once = ladder.next_step(lad, spent, 3, set(lad), STAGE)
    assert (once["rung"], once["lane"]) == ("split", "") and "smaller stages" in once["why"]
    assert ladder.next_step(lad, spent, 3, set(lad), DEEPER)["rung"] == "park"
    broke = ladder.next_step(lad, {"code": 1, "strong": 1}, 2, {"code", "strong"}, STAGE, money_why="the daily USD ceiling is spent")
    assert broke["rung"] == "split" and "smaller stages" in broke["why"], "a stage that can be cut is cut before any money question"
    broke = ladder.next_step(lad, {"code": 1, "strong": 1}, 2, {"code", "strong"}, DEEPER, money_why="the daily USD ceiling is spent")
    assert broke["rung"] == "park" and "no money" in broke["why"], "past the last cut, no money for the one paid attempt: the owner"


# ---------------------------------------------------------------------------------------------------- the same finding twice

def test_the_same_finding_after_the_strong_lane_cuts_a_stage_that_can_be_cut_and_parks_one_that_cannot(tmp_path):
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY]), room("b", "2026-10-02T00:00:00Z", [KEY2], lane="strong")]
    got = parked.attempt_decision(rows, "libs/x", STAGE, after=2, root=repo(tmp_path, STAGE))
    assert got["action"] == "split" and "src/doc.ts" in got["why"] and "code, strong" in got["why"]
    deep = [dict(r, task=DEEPER) for r in rows]
    got = parked.attempt_decision(deep, "libs/x", DEEPER, after=2, root=repo(tmp_path, DEEPER))
    assert got["action"] == "park" and "src/doc.ts" in got["why"]
    three = [room(c, "2026-10-0%dT00:00:00Z" % i, [{"where": "src/f%d.ts:1" % i, "what": "thing %d is wrong here" % i}], lane="strong")
             for i, c in enumerate("abc", 1)]
    assert attempts.decide_attempts([attempts.facts(r, r["review_rounds_history"], True) for r in three], 2, True)["action"] == "split", \
        "the backstop count of burned rooms cuts a task that can be cut"


# ---------------------------------------------------------------------------------------------------- clearing a park

def test_a_cleared_on_does_not_reopen_the_brief_its_rooms_burned_and_an_edit_of_the_brief_does(tmp_path, monkeypatch):
    monkeypatch.setattr(parked, "final_on", lambda: False)        # the card path (2026-11-11: it comes after the one final room)
    root = repo(tmp_path / "p", DEEPER)
    folder = tmp_path / "goals"
    folder.mkdir()
    state = {"rung": "park", "lane": "", "why": "every rung rejected this stage", "at": 1791800000.0, "rejections": 3}
    rows = [room("a", "2026-10-01T00:00:00Z", [KEY], task=DEEPER),
            room("b", "2026-10-02T00:00:00Z", [KEY2], task=DEEPER, lane="strong", ladder_state=state)]
    parks = {"libs/x/" + DEEPER: {"kind": "ladder", "why": "every rung rejected this stage", "cid": "b", "branch": "task/b", "at": 1791800000.0}}
    now = 1791900000.0
    kind, _why = parked.owner_hold_detail(rows, parks, "libs/x", DEEPER, None, root, folder=str(folder), now=now)
    assert kind == "ladder"
    kind, why = parked.owner_hold_detail(rows, parks, "libs/x", DEEPER, now - 10, root, folder=str(folder), now=now)
    assert kind in ("ladder", "rejected") and "src/doc.ts" in why, "the cleared_on lifted the stored park, the burned brief still holds the task"
    path = os.path.join(root, "libs", "x", "docs", "TASKS", DEEPER + ".md")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\nOnly the slice is painted: compute the key from it.\n")
    assert parked.owner_hold_detail(rows, parks, "libs/x", DEEPER, None, root, folder=str(folder), now=now + 60) == ("", ""), \
        "the owner rewrote the brief: the rooms of the old one count no more"
    assert parked.brief_since(str(folder), "libs/x", DEEPER) == now + 60


def test_a_stage_parked_before_the_re_split_is_cut_now_not_held(tmp_path):
    root = repo(tmp_path, STAGE)
    state = {"rung": "park", "lane": "", "why": "every rung rejected this stage", "at": 1791800000.0, "rejections": 3}
    rows = [room("b", "2026-10-02T00:00:00Z", [KEY2], lane="strong", ladder_state=state)]
    parks = {"libs/x/" + STAGE: {"kind": "ladder", "why": "every rung rejected this stage", "cid": "b", "branch": "task/b", "at": 1791800000.0}}
    assert parked.owner_hold_detail(rows, parks, "libs/x", STAGE, None, root) == ("", "")
    assert parked.ladder_end(rows, "libs/x", STAGE)[0] == "split"
    carried = repo(tmp_path / "c", STAGE, "---\nid: %s\ncarried_from: t-1-s0-make-the-check\n---\n# T\n" % STAGE)
    kind, why = parked.owner_hold_detail(rows, {}, "libs/x", STAGE, None, carried)
    assert kind == "ladder" and i18n.t("lanes.stage_not_cut") in why, "a stage the splitter cannot cut goes to the owner, never to another room on it"


# ---------------------------------------------------------------------------------------------------- what the new stages carry

def test_the_branch_of_the_burned_rooms_is_read_by_name_and_said_in_every_new_stage():
    asked = []

    def run(args):
        asked.append(args)
        if args[:2] == ["rev-parse", "--path-format=absolute"]:
            return 0, "/nowhere/.git\n"
        if args[0].startswith("--git-dir"):
            return 1, ""
        if args[0] == "rev-parse":
            return (0, "") if args[-1] == "refs/heads/main" else (1, "")
        if args[0] == "rev-list":
            return 0, "2\n"
        if args[0] == "log":
            return 0, "abc1234 combobox: aria on the trigger\nfff0000 test: trigger aria\n"
        return 0, "src/select-search/index.vue\ntests/a11y/trigger.spec.ts\n"
    work = basebranch.branch_work(run, head="task/burned")
    assert ["rev-list", "--count", "main..task/burned"] in asked and work["ahead"] == 2
    assert basebranch.branch_work(run, head="--upload-pack=x") is None, "a branch name is never an option"
    note = handover_note.burned_sections(STAGE, "task/burned", work, [KEY], "96ad2c31")
    assert note.startswith("## What the rooms of %s left before this cut" % STAGE)
    for said in ("task/burned", "2 commits ahead", "It is not merged", "abc1234 combobox", "src/select-search/index.vue", "96ad2c31",
                 "src/doc.ts:40"):
        assert said in note, said
    assert handover_note.burned_sections(STAGE, "", None, [], "") == ""


def test_the_dispatcher_cuts_a_stage_whose_ladder_ended_and_every_new_stage_carries_what_its_rooms_left(tmp_path):
    stage = "small-1-s2-the-step"
    root = T._repo(tmp_path, {stage: T.SMALL.replace("small-1", stage)})
    T._git(root, "checkout", "-q", "-b", "task/burned")
    (root / "src" / "a.ts").write_text("export const a = 2;\nexport function renderThing() {}\n", encoding="utf-8")
    T._git(root, "commit", "-q", "-am", "renderThing: the zoom, half done")
    T._git(root, "checkout", "-q", "main")
    (tmp_path / "goals").mkdir()
    ad = T._ad(tmp_path, env={"RIG_GOAL_DIR": str(tmp_path / "goals")})
    old_park = dict(R.SPLIT, rung="park", why="every rung rejected this stage")
    ad.run_read = lambda what: {} if what == "parks" else [R._room(stage, old_park, branch="task/burned")]
    scout_model, split_model = T._model(T.SMALL_PLAN), T._model(T.STAGES)
    ad.scout_complete_for = lambda task: scout_model
    ad.split_complete_for = lambda task: split_model
    state = {}
    assert ad.pick_after_split(T._cands(stage), state, True) is None, "no room on the burned brief: it is cut"
    assert state["split"][stage]["status"] == "split"
    prompt = split_model.calls[0][1]
    assert "renderThing ignores the zoom" in prompt and "renderThing: the zoom, half done" in prompt
    tasks = root / "docs" / "TASKS"
    made = sorted(n[:-3] for n in os.listdir(str(tasks)) if n.startswith(stage + "-s"))
    assert stage + "-s1-ab-pair" in made and stage + "-s2-cde-trio" in made
    for name in made:
        text = (tasks / (name + ".md")).read_text(encoding="utf-8")
        assert "parent: %s" % stage in text and "check: " in text
        assert "## What the rooms of %s left before this cut" % stage in text and "task/burned" in text and "renderThing ignores the zoom" in text
    assert "blocked_on" in (tasks / (stage + ".md")).read_text(encoding="utf-8")
    assert ad.ladder_split_why(T.PROJECT, stage, {}) == "", "its stages exist: not cut a second time"


def test_the_money_attempt_waits_for_the_last_cut():
    """Owner 2026-10-24, "спершу перерозбиття": a stage that can still be cut is cut before the paid last-chance attempt; only a stage of a stage
    (no cut left) gets it, and a whole task never does."""
    assert not ladder.money_rung("t") and not ladder.money_rung("t-s2-a")
    assert ladder.money_rung("t-s2-a-s1-b")
    assert ladder.build_ladder("code", "strong", True, (), ladder.money_rung("t-s2-a")) == ["code", "strong"]
    assert ladder.build_ladder("code", "strong", True, (), ladder.money_rung("t-s2-a-s1-b")) == ["code", "strong", "last-chance"]
    assert ladder.free_lanes(["code", "strong", "last-chance"], "t-s2-a") == ["code", "strong"]
    assert ladder.free_lanes(["code", "strong", "last-chance"], "t-s2-a-s1-b") == ["code", "strong", "last-chance"]
    assert ladder.next_step(["code", "strong"], {"code": 9, "strong": 9}, 18, set(), "t-s2-a")["rung"] == ladder.RUNG_SPLIT
