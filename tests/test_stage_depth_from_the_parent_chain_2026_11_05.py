"""The depth of a cut is the task files' `parent:` chain, and a stage its rejected rooms burned re-cuts its parent like a stage its ladder burned (2026-11-05).

Measured on CT 109 (parent-recuts.json, task-parks.json, the goal records and the task files; read only): the splitter let the planner's slug echo its
parent's id (5 of 16 re-cuts), and `ladder.cut_depth` counted every `-s<N>` in an id. efi-validation-errors-on-mount-s5-... is a FIRST cut of a task
(`parent:` the task itself) and was parked as a stage of a stage; ...-s2-snap-on-move-s4-... and ...-s8-e2e-multi-page-flow-s4-... read as three cuts,
so `parked.stage_parent` refused their real `parent:` and answered an id that names no file - `recut_state` said "" where the one re-cut was USED.
pie-js-touch-object-gestures-s1-...-s1-... (a stage of a stage) had its newest room still mid-ladder, so its end fell to the `rejected` hold, which
never asked for the parent's re-cut. The fixtures below are those files and records (front matter and the fields the rules read; no chat ids).
"""
import pytest
import copy

import conftest  # noqa: F401
from rigcore.common import ladder, parked, taskfile
from test_task_split import BIG, GOOD, PROJECT, _model, _repo, _split


@pytest.fixture(autouse=True)
def _two_cuts():
    """These tests hold the re-split of a stage: the depth bound of two cuts (`lifecycle.cut_depth_max` = 2). The default is one cut since 2026-11-20
    (tests/test_split_rules_2026_11_20.py)."""
    conftest.pin_setting("lifecycle.cut_depth_max", 2)

EFI_P, PIE = "components/vue-edit-form-inputs", "components/pie-js"
EFI = "efi-validation-errors-on-mount"
EFI_S5 = "efi-validation-errors-on-mount-s5-efi-validation-errors-on-mount-s1-red-mo"
SNAP = "pie-js-snapping-and-alignment-guides"
SNAP_S2 = SNAP + "-s2-snap-on-move"
SNAP_S4 = SNAP_S2 + "-s4-pie-js-snapping-and-alignment-guides-s2"
MULTI = "pie-js-multi-page-documents"
MULTI_S8 = MULTI + "-s8-e2e-multi-page-flow"
MULTI_S4 = MULTI_S8 + "-s4-pie-js-multi-page-documents-s8-e2e-multi"
TOUCH = "pie-js-touch-object-gestures"
TOUCH_S1 = TOUCH + "-s1-touch-handle-size-and-object-gesture"
TOUCH_S1S1 = TOUCH_S1 + "-s1-selection-overlay-touch-handles-and-pinc"
PARENTS = {EFI_S5: EFI, SNAP_S4: SNAP_S2, SNAP_S2: SNAP, MULTI_S4: MULTI_S8, MULTI_S8: MULTI, TOUCH_S1S1: TOUCH_S1, TOUCH_S1: TOUCH}


def _file(task, parent="", blocked="", extra=""):
    lines = ["---", "id: " + task] + (["parent: " + parent] if parent else []) + ["files: src/a.ts", "check: npx vitest run src/a.test.ts"]
    lines += (["generated_by: split"] if parent else ["generated_by: review"]) + ([extra] if extra else [])
    lines += ['blocked_on: "split into %s (rig-autodispatch 2026-11-04)"' % blocked] if blocked else []
    return "\n".join(lines + ["---", "# " + task, "", "Do it.", ""])


FILES = {
    EFI_P: {EFI: _file(EFI, blocked=EFI_S5), EFI_S5: _file(EFI_S5, EFI)},
    PIE: {SNAP: _file(SNAP, blocked=SNAP_S2), SNAP_S2: _file(SNAP_S2, SNAP, blocked=SNAP_S4), SNAP_S4: _file(SNAP_S4, SNAP_S2),
          MULTI: _file(MULTI, blocked=MULTI_S8), MULTI_S8: _file(MULTI_S8, MULTI, blocked=MULTI_S4), MULTI_S4: _file(MULTI_S4, MULTI_S8),
          TOUCH: _file(TOUCH, blocked=TOUCH_S1), TOUCH_S1: _file(TOUCH_S1, TOUCH, blocked=TOUCH_S1S1 + ", " + TOUCH_S1 + "-s2-route-two-finger"),
          TOUCH_S1S1: _file(TOUCH_S1S1, TOUCH_S1, extra='cleared_on: "2026-11-05T19:04Z"')},
}


def _tree(base):
    """The four cases' task files under a projects root, and a goal-records folder holding the two parents' one re-cut as the live store does."""
    root, folder = base / "projects", base / "goals"
    folder.mkdir(parents=True)
    for project, files in FILES.items():
        tasks = root / project / "docs" / "TASKS"
        tasks.mkdir(parents=True)
        for task, text in files.items():
            (tasks / (task + ".md")).write_text(text, encoding="utf-8")
    # parent-recuts.json, 2026-11-05: both re-cuts made for the parent's current brief (only `blocked_on:` moved since); none for the touch stage's parent
    parked.note_recut(str(folder), PIE, SNAP_S2, taskfile.brief_sig(FILES[PIE][SNAP_S2]), SNAP_S2 + "-s1-snap-single-object-drag", "split", [SNAP_S4])
    parked.note_recut(str(folder), PIE, MULTI_S8, taskfile.brief_sig(FILES[PIE][MULTI_S8]), MULTI_S8 + "-s1-e2e-multi-page-creation-and-duplication",
                      "split", [MULTI_S4])
    return str(root), str(folder)


def _burned(cid, task, project, created, at, **more):
    """A room the action budget ended (`handover._end_burned`): cut short, its ladder ended `park` (the id's depth at the time), its task parked."""
    return dict({"_cid": cid, "task": task, "project": project, "projects": [project], "created": created, "ceiling_cut": True, "task_parked": "ladder",
                 "test_green": False, "branch": "task/" + cid[:8], "action_budget_cut": {"steps": 143, "budget": 189, "at": at, "stalled": True},
                 "ladder_state": {"rung": "park", "lane": "", "why": "143 actions; merged rooms needed 189", "at": at, "by": "actions", "told": True}}, **more)


def _park(cid, at):
    return {"kind": "ladder", "why": "143 actions; merged rooms needed 189", "cid": cid[:8], "branch": "task/" + cid[:8], "at": at}


EFI_ROWS = [_burned("b3e9cba1-fixture", EFI_S5, EFI_P, "2026-11-05T02:55:25.930699Z", 1793849349.05)]
SNAP_ROWS = [{"_cid": "796a10bc-fixture", "task": SNAP_S4, "project": PIE, "projects": [PIE], "created": "2026-11-05T03:53:37.908408Z", "test_green": False},
             _burned("2d0cbf04-fixture", SNAP_S4, PIE, "2026-11-05T18:08:30.261077Z", 1793902108.18)]
MULTI_ROWS = [_burned("ac55b42d-fixture", MULTI_S4, PIE, "2026-11-05T04:12:00.532255Z", 1793851918.38)]
# the touch stage: rejected on strong, then a room the action budget cut (its own review rejected it too), then the first room's heir on the money rung
# that ran out of steps and was rejected - the newest room with a ladder state is mid-ladder (`last-chance`), so no ladder END is on record
TOUCH_ROWS = [
    {"_cid": "5e9b2c8c-6f93-474f-a128-979c4f5e9b62", "task": TOUCH_S1S1, "project": PIE, "projects": [PIE], "created": "2026-11-01T14:28:27.559880Z",
     "review_verdict": "changes", "review_rounds_history": [{"verdict": "changes", "at": 1793625547.84}], "handed_over": "c401fda1-d957-4896-a4d7-92ae9c83639a",
     "model_attributed": 1, "model_failures": {"strong": 1}, "outcome": "blocked", "test_green": False, "branch": "task/5e9b2c8c",
     "ladder_state": {"rung": "strong", "lane": "reasoning", "why": "1 counted rejection(s); the next attempt runs on reasoning", "rejections": 1,
                      "at": 1793759327.06}},
    dict(_burned("9098818e-fixture", TOUCH_S1S1, PIE, "2026-11-02T23:30:47.908351Z", 1793669671.29), review_verdict="changes",
         review_rounds_history=[{"verdict": "changes", "at": 1793774446.92}], outcome="done", test_green=True, superseded_by="c401fda1"),
    {"_cid": "c401fda1-d957-4896-a4d7-92ae9c83639a", "task": TOUCH_S1S1, "project": PIE, "projects": [PIE], "created": "2026-11-03T20:49:47.158572Z",
     "inherit_of": "5e9b2c8c-6f93-474f-a128-979c4f5e9b62", "review_verdict": "changes", "handovers": 1, "task_parked": "held", "outcome": "done",
     "review_rounds_history": [{"verdict": "changes", "at": 1793625547.84}, {"verdict": "changes", "at": 1793767752.36}],
     "steps_out": {"at": 1793759810.22, "why": "the room ran out of steps with no result", "lane": "reasoning"}, "model_attributed": 2,
     "model_failures": {"reasoning": 1}, "test_green": False, "branch": "task/5e9b2c8c",
     "ladder_state": {"rung": "last-chance", "lane": "last-chance", "why": "1 counted rejection(s); the next attempt runs on last-chance",
                      "rejections": 1, "at": 1793759831.22}},
]
PARKS = {"%s/%s" % (EFI_P, EFI_S5): _park("b3e9cba1", 1793849706.74), "%s/%s" % (PIE, SNAP_S4): _park("2d0cbf04", 1793902325.37),
         "%s/%s" % (PIE, MULTI_S4): _park("ac55b42d", 1793852302.95), "%s/%s" % (PIE, TOUCH_S1S1): _park("9098818e", 1793670493.87)}


def _recut_on(monkeypatch, *modules):
    for module in modules:
        monkeypatch.setattr(module, "recut_on", lambda: True)
        monkeypatch.setattr(module, "final_on", lambda: False)   # the re-cut and its card (the final room after it: test_a_park_ends_with_its_cause_2026_11_11)


# ------------------------------------------------------------------------------------------------ the depth: the parent chain, not the id

def test_the_depth_of_a_cut_is_its_parent_chain_never_the_marks_in_its_id():
    live = (EFI_S5, SNAP_S4, MULTI_S4, TOUCH_S1S1)
    assert [ladder.cut_depth(t) for t in live] == [2, 3, 3, 2], "the id alone: what the rig read before"
    assert [ladder.cut_depth(t, PARENTS.get) for t in live] == [1, 2, 2, 2]
    follow_up = {"t-s1-a-improvements": "t-s1-a", "t-s1-a": "t"}
    assert ladder.cut_depth("t-s1-a-improvements", follow_up.get) == 1, "a review's follow-up of a stage stands at its parent's depth: not a cut"
    assert ladder.cut_depth("t-s2-a-s1-b", {}.get) == 2, "a file with no `parent:` (written before the splitter wrote one): its id is counted"
    assert ladder.cut_depth("a-s1-x", {"a-s1-x": "a", "a": "a-s1-x"}.get) <= ladder.CHAIN_MAX, "a loop in the files ends"
    assert ladder.cuttable(EFI_S5, 1) and ladder.end_rung(EFI_S5, 1) == "split" and not ladder.money_rung(EFI_S5, 1)
    assert not ladder.cuttable(SNAP_S4, 2) and ladder.end_rung(SNAP_S4, 2) == "park" and ladder.money_rung(SNAP_S4, 2)
    assert ladder.next_step(["code", "strong", "last-chance"], {"code": 1, "strong": 1}, 2, {"code", "strong"}, task=EFI_S5, depth=1)["rung"] == "split"


def test_the_live_stages_read_their_depth_and_their_parent_from_the_files(tmp_path, monkeypatch):
    _recut_on(monkeypatch, parked)
    root, folder = _tree(tmp_path)
    assert parked.stage_depth(root, EFI_P, EFI_S5) == 1 and parked.cut_state(root, EFI_P, EFI_S5) == "yes", "a first cut is cut again, once"
    assert parked.stage_parent(root, EFI_P, EFI_S5) == "" and parked.recut_state(folder, root, EFI_P, EFI_S5) == ""
    for stage, parent in ((SNAP_S4, SNAP_S2), (MULTI_S4, MULTI_S8), (TOUCH_S1S1, TOUCH_S1)):
        assert parked.stage_depth(root, PIE, stage) == 2 and parked.cut_state(root, PIE, stage) == "no", stage
        assert parked.stage_parent(root, PIE, stage) == parent, "its real `parent:`, never the id cut at its last -s<N>"
    assert parked.recut_state(folder, root, PIE, SNAP_S4) == parked.RECUT_USED, "the parent's one re-cut was made for this brief"
    assert parked.recut_state(folder, root, PIE, MULTI_S4) == parked.RECUT_USED
    assert parked.recut_state(folder, root, PIE, TOUCH_S1S1) == parked.RECUT_DUE
    assert parked.stage_depth(str(tmp_path / "nowhere"), PIE, SNAP_S4) == 3, "no file to read: the id is all there is"


# ------------------------------------------------------------------------------------------------ what each live case gets

def _hold(rows, root, folder, project, task, parks=None):
    return parked.owner_hold_detail(rows, PARKS if parks is None else parks, project, task, None, root, folder=folder, write=False)


def test_a_first_cut_whose_rooms_burned_is_cut_again_not_parked(tmp_path, monkeypatch):
    _recut_on(monkeypatch, parked)
    root, folder = _tree(tmp_path)
    assert _hold(EFI_ROWS, root, folder, EFI_P, EFI_S5) == ("", ""), "its ladder park was the id's depth: no owner card"
    assert parked.ladder_end(EFI_ROWS, EFI_P, EFI_S5, root=root)[0] == "split", "the dispatcher cuts it into smaller stages"
    assert parked.ladder_end(EFI_ROWS, EFI_P, EFI_S5)[0] == "park", "(without the files: what the id said)"


def test_a_stage_of_a_stage_whose_parent_was_re_cut_once_is_the_owners_card_and_says_so(tmp_path, monkeypatch):
    _recut_on(monkeypatch, parked)
    root, folder = _tree(tmp_path)
    for rows, stage in ((SNAP_ROWS, SNAP_S4), (MULTI_ROWS, MULTI_S4)):
        kind, why = _hold(rows, root, folder, PIE, stage)
        assert kind == "ladder" and ("room " + rows[-1]["_cid"][:8]) in why, "its stored ladder park stands: the parent's one re-cut is used"
        assert parked.hold_fix(kind, why, PIE, stage, root=root, folder=folder)["actor"] == "owner"
        kind, why = _hold(rows, root, folder, PIE, stage, parks={})
        assert kind == "ladder" and "re-cut once already" in why, (stage, why)


def test_a_stage_of_a_stage_its_rejected_rooms_burned_re_cuts_its_parent_once(tmp_path, monkeypatch):
    _recut_on(monkeypatch, parked)
    root, folder = _tree(tmp_path)
    assert parked.burn_hold(TOUCH_ROWS, PIE, TOUCH_S1S1, root=root)[0] == "rejected", "no ladder end on record: the rejected rooms decide"
    assert _hold(TOUCH_ROWS, root, folder, PIE, TOUCH_S1S1) == ("", ""), "its parent is re-cut once: nobody's card"
    assert parked.hold_fix("rejected", "x", PIE, TOUCH_S1S1, root=root, folder=folder)["actor"] == "recut"
    parked.note_recut(folder, PIE, TOUCH_S1, taskfile.brief_sig(FILES[PIE][TOUCH_S1]), TOUCH_S1S1, "split", [TOUCH_S1 + "-s3-a"])
    assert _hold(TOUCH_ROWS, root, folder, PIE, TOUCH_S1S1)[0] == "ladder", "the re-cut used: its stored ladder park holds again"
    kind, why = _hold(TOUCH_ROWS, root, folder, PIE, TOUCH_S1S1, parks={})
    assert kind == "rejected" and "re-cut once already" in why, "a second burn after the one re-cut is the owner's one card"


def test_the_dispatcher_asks_the_same_reading_for_the_re_cut(tmp_path, monkeypatch):
    from test_rigcore_dispatcher import _load
    _ad, mods = _load(tmp_path)
    taskstate = mods["taskstate"]
    root, folder = _tree(tmp_path / "live")
    rows = TOUCH_ROWS + SNAP_ROWS + EFI_ROWS
    monkeypatch.setattr(taskstate._knobs, "GOAL_DIR", folder)
    monkeypatch.setattr(taskstate._knobs, "PROJECTS_ROOT", root)
    monkeypatch.setattr(taskstate, "run_read", lambda what: rows if what == "rows" else PARKS)
    _recut_on(monkeypatch, taskstate._parked)
    assert taskstate.recut_due(PIE, TOUCH_S1S1) == TOUCH_S1
    assert taskstate.recut_due(PIE, SNAP_S4) == "", "used once for this brief"
    assert taskstate.recut_due(EFI_P, EFI_S5) == "" and taskstate.ladder_split_why(EFI_P, EFI_S5).startswith("its ladder ended")


# ------------------------------------------------------------------------------------------------ the splitter writes one cut, no echo

def test_the_splitter_takes_a_parent_id_echo_and_cut_marks_off_the_planners_slug(tmp_path):
    sp = _split()
    cases = ((EFI, 5, "efi-validation-errors-on-mount-s1-red-mo", "red-mo"), (SNAP_S2, 4, "pie-js-snapping-and-alignment-guides-s2", "stage-4"),
             (MULTI_S8, 4, "pie-js-multi-page-documents-s8-e2e-multi", "stage-4"),
             ("pie-js-custom-field-renderer-in-plugin-api-s3-custom-field-boundary", 3, "pie-js-custom-field-renderer-in-plugin-a", "stage-3"),
             (SNAP_S2, 1, "snap-single-object-drag", "snap-single-object-drag"), ("t-1", 2, "upload-s3-files", "upload-files"))
    for parent, number, slug, want in cases:
        assert sp.stage_slug(parent, number, slug) == want, slug
        assert ladder.cut_depth(sp.stage_id(parent, number, {"slug": slug})) == ladder.cut_depth(parent) + 1, "one cut more than the parent, by its id too"
    root = _repo(tmp_path, {"big-1": BIG})
    plan = copy.deepcopy(GOOD)
    plan["stages"][0]["slug"], plan["stages"][1]["slug"] = "big-1-s1-ab-pair", "big-1"
    res = sp.run_split(str(root), PROJECT, "big-1", _model(plan), str(tmp_path / "projects"), write=False, date="2026-11-05")
    assert res["status"] == "split", res
    assert res["stages"] == ["big-1-s1-ab-pair", "big-1-s2-stage-2", "big-1-s3-e-alone"]
