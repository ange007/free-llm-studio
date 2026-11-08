"""2026-11-08: efi-feature-missing-inputs-s3-tel-inputmode-mask merged twice (rooms c94ddfa8, 7fdc242c) and efi-a11y-combobox s9 too: a second room redid
work the base already had. The dispatcher asks the merge record before it opens a room: a task whose earlier attempt is merged into the base (or whose
file already sits in done/) gets no room, one line says so under a hold code the panel words (`stage_merged`); a task the owner re-opened after the merge
(the file moved back from done/, or a newer task file) is dispatched again."""
import importlib

import conftest  # noqa: F401
import pytest
import rigcore.panel.holds as holds

PROJECT = "demo"
TASK = "demo-s3-mask"
MERGED_AT = 2000.0
FILE = "---\nid: %s\nproject: demo\nsource: operator\nseverity: minor\nacceptance: \"tests/test_x.py::test_it passes\"\n---\n# T\n\nDo it.\n"
ROW = {"id": TASK, "severity": "minor", "boxes": 0, "todo": 0, "words": 50}
AUDIT = {"marks": {}, "judged": {}}


def _room(cid, merged, at=MERGED_AT, **extra):
    row = {"_cid": cid, "cid": cid, "project": PROJECT, "projects": [PROJECT], "task": TASK, "branch": "task/%s-%s" % (TASK, cid[:8]),
           "created": at - 100, "merged": merged, "merge_records": [{"at": at}] if merged else []}
    row.update(extra)
    return row


@pytest.fixture
def world(autodispatch, tmp_path, monkeypatch):
    ad = autodispatch
    elig = importlib.import_module("rigcore.dispatcher.eligibility")
    explain = importlib.import_module("rigcore.dispatcher.explain")
    monkeypatch.setattr(ad, "PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(ad, "GOAL_DIR", str(tmp_path / "goals"))
    (tmp_path / "goals").mkdir()
    rows = []
    monkeypatch.setattr(ad, "run_read", lambda what: rows if what == "rows" else {})
    tasks = tmp_path / "projects" / PROJECT / "docs" / "TASKS"
    (tasks / "done").mkdir(parents=True)
    reopened = [0.0]
    monkeypatch.setattr(elig, "_reopened_at", lambda tasks_dir, task: reopened[0])
    return ad, elig, explain, rows, tasks, reopened


def _judge(ad):
    return ad.judge_task(PROJECT, dict(ROW), AUDIT, {}, {})


def test_a_task_whose_earlier_attempt_merged_gets_no_room_and_says_so_in_one_line(world):
    ad, elig, explain, rows, tasks, reopened = world
    (tasks / (TASK + ".md")).write_text(FILE % TASK, encoding="utf-8")
    rows.extend([_room("c94ddfa8aaaa", True), _room("7fdc242cbbbb", False, created=MERGED_AT + 50)])
    ok, why, category = _judge(ad)
    assert ok is False and "\n" not in why and "c94ddfa8" in why and "merged" in why, why
    assert explain.hold_code(why) == "stage_merged"
    assert category == "other"


def test_the_task_file_already_in_done_gets_no_room_even_with_no_merge_record(world):
    ad, elig, explain, rows, tasks, reopened = world
    (tasks / "done" / (TASK + ".md")).write_text(FILE % TASK, encoding="utf-8")
    (tasks / (TASK + ".md")).write_text(FILE % TASK, encoding="utf-8")      # both copies: the owner's move was half done
    why = elig.merged_stage_hold(PROJECT, TASK)
    assert why and explain.hold_code(why) == "stage_merged", why


def test_a_task_reopened_after_the_merge_is_dispatched_again(world):
    ad, elig, explain, rows, tasks, reopened = world
    (tasks / (TASK + ".md")).write_text(FILE % TASK, encoding="utf-8")
    rows.append(_room("c94ddfa8aaaa", True))
    reopened[0] = MERGED_AT + 10                      # moved back from done/ (or written anew) after the merge
    assert elig.merged_stage_hold(PROJECT, TASK) == ""
    ok, why, _category = _judge(ad)
    assert explain.hold_code(why) != "stage_merged", why
    reopened[0] = MERGED_AT - 10                      # the file is older than the merge: nothing re-opened it
    assert explain.hold_code(elig.merged_stage_hold(PROJECT, TASK)) == "stage_merged"


def test_a_task_with_no_merged_attempt_is_not_held_by_this_rule(world):
    ad, elig, explain, rows, tasks, reopened = world
    (tasks / (TASK + ".md")).write_text(FILE % TASK, encoding="utf-8")
    rows.append(_room("c94ddfa8aaaa", False))
    other = _room("11111111aaaa", True)
    other["task"] = "another-task"
    rows.append(other)
    assert elig.merged_stage_hold(PROJECT, TASK) == ""


def test_the_panel_has_a_line_and_an_unblock_for_the_code():
    sentence = "room c94ddfa8 already merged this task into the base (branch task/x): it gets no second room - edit the file or move it back to open to re-open it"
    assert holds.line("stage_merged", sentence)
    assert holds.UNBLOCK.get("stage_merged")
