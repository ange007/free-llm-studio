"""rig-review-2026-11-03-an-improvement-task-with-nothing-left-to-do-lands-on-the-owner.

2026-11-03: 4 of 15 "rig gave up" cards were review-improvement tasks (`generated_by: review-improvements`): one parked `check_green_on_base` (its check names an
existing test), two `empty` (the room found the list already in the code and left no commit). An improvement list is checked by tests that already pass, and
the reviewer's applied edits make more of it already done. One reading of "an improvement task" (`taskfile.is_improvement_task`: the `generated_by` mark, never the
id's suffix) now decides the three points: a room that says every item is in place closes the task as done (`audit.judge.close_nothing_left`), its check on an
existing test is a regression check (`measure.base_class`, read by `onbase.dispatch_verdict` and the readiness door), and an item the reviewer's applied edit made
is not listed (`improvements.without_applied`, read by the filing sweep and `render_improvement_task`). An ordinary task keeps its parks.
"""
import json
import os
import subprocess
import sys
import time

import pytest

import conftest  # noqa: F401
from rigcore.common import editsig

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_check_measurable_before_dispatch as measurable                    # noqa: E402 - the dispatch guard's own fixtures
import test_room_outcome_audit_by_cause as audit                              # noqa: E402 - the audit's own fixtures

SPEC = "packages/core/src/__tests__/assets.test.ts"
IMPROVE = "generated_by: review-improvements\n"
ITEMS = [{"kind": "refactor", "where": "app/a.py:5", "what": "the loop builds the list twice -> build it once"},
         {"kind": "tests", "where": "app/b.py:2", "what": "nothing tests the new file -> add one"}]


def _improvements():
    import importlib
    conftest._reassert_rigcore_path_priority()
    return importlib.import_module("rigcore.review.improvements")


def _task_text(improvements, generated_by=True):
    text = improvements.render_improvement_task("kontrl", "t", ITEMS, "2026-11-03")
    return text if generated_by else text.replace("generated_by: review-improvements", "generated_by: owner")


# ----------------------------------------------------------------------------------------------- (1) the room found nothing to do

def _closed_world(m, tmp_path, text, note):
    root, _start = audit.setup(m, tmp_path, {"left_work_state": "clean", "left_work_at": time.time(), "outcome_note": note})
    audit.commit(root, "owner", "docs/TASKS/t.md", text)
    verdict = m.judge_room(audit.CID, "kontrl", "task/x", time.time() - 3600)
    assert verdict["kind"] == "empty"
    known = {"told": {}}
    m.save = lambda data: None
    return root, verdict, known


ALL_IN_PLACE = "1. already applied in app/a.py; 2. not applicable, the file was removed"


def test_an_improvement_task_whose_room_says_every_item_is_in_place_is_closed_as_done(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    root, verdict, known = _closed_world(m, tmp_path, _task_text(_improvements()), ALL_IN_PLACE)
    assert m.note_verdict(known, "t", "kontrl", audit.CID, "code", verdict, time.time() - 3600) == "closed"
    assert not (root / "docs" / "TASKS" / "t.md").exists()
    done = (root / "docs" / "TASKS" / "done" / "t.md").read_text(encoding="utf-8")
    assert "## Outcome (rig, " in done and "1. `app/a.py:5` (refactor)" in done and "2. `app/b.py:2` (tests)" in done and ALL_IN_PLACE in done
    assert audit.git(root, "log", "-1", "--format=%s").startswith("close: t has nothing left to do")
    assert "t" not in known["told"], "no mark, no park"
    assert editsig.empties_of(editsig.read_sig_store(m.GOAL_DIR, editsig.SIGS_FILE).get("kontrl/t")) == []


@pytest.mark.parametrize("note", ["1. already applied", "I looked and made some changes", "1. already applied; 2. still open", "",
                                  "all items already applied except the second"])
def test_a_claim_that_does_not_name_every_item_as_in_place_is_still_an_empty_room(room_outcome_audit, tmp_path, note):
    m = room_outcome_audit
    root, verdict, known = _closed_world(m, tmp_path, _task_text(_improvements()), note)
    assert m.note_verdict(known, "t", "kontrl", audit.CID, "code", verdict, time.time() - 3600) == "empty"
    assert (root / "docs" / "TASKS" / "t.md").exists() and known["told"]["t"]["kind"] == "empty"


def test_the_same_claim_on_an_ordinary_task_or_a_look_alike_id_keeps_the_empty_rule(room_outcome_audit, tmp_path):
    m = room_outcome_audit
    ordinary = "---\nid: t\nacceptance: x\n---\n# T\n\n1. `app/a.py:5` (refactor) - a\n2. `app/b.py:2` (tests) - b\n"
    root, verdict, known = _closed_world(m, tmp_path, ordinary, ALL_IN_PLACE)
    assert m.note_verdict(known, "t", "kontrl", audit.CID, "code", verdict, time.time() - 3600) == "empty"
    assert (root / "docs" / "TASKS" / "t.md").exists() and known["told"]["t"]["kind"] == "empty"


def test_an_improvement_task_is_told_by_its_mark_not_by_the_id_suffix(tmp_path):
    improvements = _improvements()
    import rigcore.common.taskfile as taskfile
    assert taskfile.is_improvement_task(_task_text(improvements)) and taskfile.is_improvement_task({"generated_by": "review-improvements"})
    assert not taskfile.is_improvement_task(_task_text(improvements, generated_by=False).replace("id: t-improvements", "id: x-improvements"))
    assert improvements.nothing_left(_task_text(improvements, generated_by=False), ALL_IN_PLACE) == []
    assert len(improvements.nothing_left(_task_text(improvements), "all 2 items are already in place")) == 2


# ----------------------------------------------------------------------------------------------- (2) its check is a regression check

def _verdict(tmp_path, text, *answers):
    _measure, onbase, _plan = measurable._mods()
    root = measurable._repo(tmp_path, measurable.COMPONENT, [SPEC], measurable._component)
    sk = measurable._Sk(*answers)
    return measurable._verdict(onbase, sk, measurable.COMPONENT, root, text, {}), sk


def test_an_improvement_tasks_check_on_an_existing_test_is_a_regression_not_green_on_base(tmp_path):
    text = measurable._task("npx vitest run " + SPEC, [SPEC], IMPROVE)
    got, sk = _verdict(tmp_path, text, measurable.GREEN)
    assert got == ("", "", "regression") and len(sk.calls) == 1, "measured once, like a whole-suite check"


def test_an_improvement_tasks_check_that_is_red_on_the_base_is_held_as_a_base_that_does_not_run(tmp_path):
    text = measurable._task("npx vitest run " + SPEC, [SPEC], IMPROVE)
    code, _why, _mark = _verdict(tmp_path, text, measurable.RED_REPORTED)[0]
    assert code == "check_base_unrunnable"


def test_an_ordinary_task_keeps_check_green_on_base(tmp_path):
    for extra in ("", "generated_by: owner\n"):
        got, _sk = _verdict(tmp_path / ("x" + str(len(extra))), measurable._task("npx vitest run " + SPEC, [SPEC], extra), measurable.GREEN)
        assert got[0] == "check_green_on_base"


def test_the_readiness_door_does_not_refuse_an_improvement_tasks_existing_test(tmp_path):
    import importlib
    conftest._reassert_rigcore_path_priority()
    ready = importlib.import_module("rigcore.common.taskready")
    for rel, text in {"package.json": "{}", SPEC: ""}.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    meta = {"project": "components/pie-js", "acceptance": "ok", "check": "npx vitest run " + SPEC, "files": SPEC}
    codes = lambda m: [f["code"] for f in ready.check_ready(str(tmp_path), m, "", split_above_h=6)]            # noqa: E731
    assert "check_on_base" in codes(meta)
    assert "check_on_base" not in codes(dict(meta, generated_by="review-improvements"))


# ----------------------------------------------------------------------------------------------- (3) what the rig applied is not listed

def _log(items, verdict="applied"):
    improvements = _improvements()
    import rigcore.findings as findings
    return [{"round": 1, "state": "done", "items": [{"index": n, "hash": findings.finding_hash(i), "where": i["where"], "improvement": True, "verdict": verdict}
                                                    for n, i in enumerate(items)]}], improvements


def test_render_leaves_out_the_items_the_reviewers_applied_edit_made():
    log, improvements = _log(ITEMS[:1])
    text = improvements.render_improvement_task("kontrl", "t", ITEMS, "2026-11-03", patch_log=log)
    assert "app/b.py:2" in text and "app/a.py:5" not in text and "files: app/b.py" in text
    kept, _ = _log(ITEMS[:1], verdict="clean")
    assert "app/a.py:5" in improvements.render_improvement_task("kontrl", "t", ITEMS, "2026-11-03", patch_log=kept), "a shadow-mode `clean` was not applied"


def test_an_applied_item_a_later_sighting_replaced_is_still_not_listed():
    log, improvements = _log(ITEMS[1:])
    pending = improvements.merge_pending_improvements([dict(ITEMS[1], applied="abc")], [ITEMS[1]], 2)
    assert "applied" not in pending[0], "the newer sighting replaces the item and its mark"
    assert [i["where"] for i in improvements.to_file(pending, log)] == []
    assert [i["where"] for i in improvements.to_file(pending + [dict(ITEMS[0], hash="h")], log)] == ["app/a.py:5"]


def test_the_filing_sweep_reads_the_patch_log_of_the_reviewed_rooms():
    log, _improvements_mod = _log(ITEMS)
    import rigcore.panel.improvefile as improvefile
    rows = [{"_cid": "a1", "task": "t", "project": "kontrl", "merged": True, "review_improvements": [dict(i) for i in ITEMS], "review_patch_log": log}]
    assert improvefile.improvements_due(rows) == {}, "every item was applied: nothing to file"
    rows[0]["review_patch_log"] = _log(ITEMS[:1])[0]
    assert [i["where"] for i in improvefile.improvements_due(rows)[("kontrl", "t")]["items"]] == ["app/b.py:2"]
