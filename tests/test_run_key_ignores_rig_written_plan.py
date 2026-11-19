"""B1 (F1-F5 review, I2): the run budget restarted after every failed rung.

The run key was `brief_sig`, which hashes the body - including the `## Plan` the rig itself rewrites on every re-plan (`roomplan`, committed by
`scouting.before_room` through `note_route`). A re-plan gave a new signature, `runstate` started a fresh run with `since` = now, and the budget
reader's window (opened at `since`) forgot everything the earlier rungs had spent. The run key is now `taskfile.run_sig`: the rig's own `## Plan`
section is not part of it; an owner's edit still is.
"""
import json

import pytest

import rigcore.common.runstate as runstate
import rigcore.common.taskfile as taskfile

OWNER = "---\ntitle: T\nfiles: a.py\n---\nDo the thing in a.py.\n"


def _planned(text, plan, failed):
    return taskfile.set_fields(taskfile.with_plan(text, plan),
                               {"planned": "2026-11-18 (strong)", "plan_failed": str(failed)})


@pytest.fixture
def runs(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    root.mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(root))
    return root


def test_run_sig_ignores_the_plan_section_and_its_stamps_but_not_an_owner_edit():
    base = taskfile.run_sig(OWNER)
    assert taskfile.run_sig(_planned(OWNER, "1. read a.py\n2. change it", 0)) == base
    assert taskfile.run_sig(_planned(OWNER, "a different plan after a failed rung", 2)) == base
    assert taskfile.run_sig(OWNER.replace("Do the thing", "Do another thing")) != base
    assert taskfile.run_sig(OWNER.replace("a.py", "b.py")) != base


def test_brief_sig_still_sees_the_plan_for_its_other_readers():
    # the owner-edit watch, the assessment cache and the split waits keep their old meaning
    assert taskfile.brief_sig(_planned(OWNER, "a plan", 0)) != taskfile.brief_sig(OWNER)


def test_a_task_replanned_twice_keeps_one_run_and_one_since(runs):
    runstate.note_route("P", "T", OWNER, lane="code")
    first = runstate.read_run("P", "T")
    for failed in (1, 2):
        runstate.note_route("P", "T", _planned(OWNER, "plan after rung %d" % failed, failed), lane="strong")
    rec = runstate.read_run("P", "T")
    assert rec["since"] == first["since"]                         # the budget window never restarts
    assert rec["brief_sig"] == first["brief_sig"]
    store = json.loads((runs / "P" / "T.run.json").read_text())
    assert (store.get("history") or []) == []                    # no superseded run: there was only ever one


def test_an_owner_edit_of_the_body_still_starts_a_new_run(runs):
    runstate.note_route("P", "T", OWNER, lane="code")
    old = runstate.read_run("P", "T")
    runstate.note_route("P", "T", _planned(OWNER.replace("Do the thing", "Do the OTHER thing"), "p", 1), lane="code")
    rec = runstate.read_run("P", "T")
    assert rec["brief_sig"] != old["brief_sig"]
    store = json.loads((runs / "P" / "T.run.json").read_text())
    assert len(store["history"]) == 1


def _legacy_run(runs, text):
    """An in-flight run as the old code keyed it: its `brief_sig` is the task's own `brief_sig(text)` (the `## Plan` included)."""
    runstate.note_route("P", "T", text, lane="code")
    path = runs / "P" / "T.run.json"
    store = json.loads(path.read_text())
    store["current"]["brief_sig"] = taskfile.brief_sig(text)
    store["current"]["since"] = 1000.0
    path.write_text(json.dumps(store))


@pytest.mark.parametrize("door", ["note_route", "ensure_run", "note_split"])
def test_a_run_keyed_the_old_way_is_adopted_with_its_since(runs, door):
    text = _planned(OWNER, "1. read a.py", 1)
    assert taskfile.brief_sig(text) != taskfile.run_sig(text)
    _legacy_run(runs, text)
    if door == "note_route":
        runstate.note_route("P", "T", text, lane="strong")
    elif door == "ensure_run":
        assert runstate.ensure_run("P", "T", text) is False
    else:
        runstate.note_split("P", "T", ["T-1"], text=text)
    rec = runstate.read_run("P", "T")
    assert rec["since"] == 1000.0
    assert rec["brief_sig"] == taskfile.run_sig(text)
    store = json.loads((runs / "P" / "T.run.json").read_text())
    assert (store.get("history") or []) == []


def test_a_run_of_another_brief_is_still_superseded(runs):
    _legacy_run(runs, _planned(OWNER, "p", 1))
    runstate.note_route("P", "T", OWNER.replace("Do the thing", "Do the OTHER thing"), lane="code")
    assert runstate.read_run("P", "T")["since"] != 1000.0
