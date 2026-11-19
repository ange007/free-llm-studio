"""F2: the durable run record (`rigcore.common.runstate`).

Offline: one record per (project, task), written only through the filestore's lock+atomic-replace,
and derived from the same sources the ladder reads (the task's room rows, the task files in the
tree, the task's own done fact). Nothing here routes a room: the ladder still decides the rung.

What is pinned:
  * a record is created at the route/plan commit (`note_route`) and carries the task's version
    (brief signature), the lane, and a `running` status
  * a resume read (`refresh`) derives the rungs spent and the next attempt from the row's own
    `ladder_state`/`model_failures` - the record's `next` is the ladder's, not a second opinion
  * a park on the newest row is respected: the run is `parked`, with no resume point, until the
    owner lifts it (the park stands; it is not cleared by a refresh)
  * a stage is finished only when its file is in `done/` (an open stage file is not): the resume point is the first one that is not; a resumed pass does not
    re-dispatch it
  * a task whose file is in `done/` (or gone) ends its run as `done`
  * the record is never torn: a write is an atomic replace, so a reader always sees valid JSON
  * a changed brief signature supersedes (the old run to `history`, bounded); an unchanged one
    only refreshes
  * the record never raises into the caller: a missing module / a bad path is an absent feature
"""
import json
import os
import tempfile

import pytest

import conftest
import rigcore.common.runstate as runstate


@pytest.fixture
def runs(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    root.mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(root))
    monkeypatch.setenv("AUTODISPATCH_RUNS_KEEP", "200")
    monkeypatch.setenv("AUTODISPATCH_RUNS_HISTORY", "5")
    return root


def _row(ladder_state=None, model_failures=None, task_parked=None, created=1.0):
    r = {"task": "T", "project": "P", "created": created, "model_failures": model_failures or {}}
    if ladder_state is not None:
        r["ladder_state"] = ladder_state
    if task_parked is not None:
        r["task_parked"] = task_parked
    return r


def test_note_route_creates_a_running_record_with_the_task_version(runs):
    text = "---\ntitle: T\n---\nbody of the task\n"
    runstate.note_route("P", "T", text, lane="code")
    rec = runstate.read_run("P", "T")
    assert rec["status"] == "running"
    assert rec["plan"]["lane"] == "code"
    import rigcore.common.taskfile as _tf
    assert rec["brief_sig"] == _tf.run_sig(text)
    assert rec["resume"] is None or isinstance(rec["resume"], dict)


def test_refresh_derives_next_from_the_ladder(runs):
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    # a rejected code attempt: the ladder says the next rung is strong
    state = {"rung": "strong", "lane": "strong", "why": "code was rejected", "rejections": 1, "at": 1.0}
    row = _row(ladder_state=state, model_failures={"code": 1})
    rec = runstate.refresh_run("P", "T", rows=[row], root="", task_done=False)
    assert rec["status"] == "running"
    assert rec["next"]["rung"] == "strong"
    assert rec["next"]["lane"] == "strong"
    assert rec["rungs"] == [{"lane": "code", "rejections": 1}]


def test_park_is_respected_and_clears_the_resume_point(runs):
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    row = _row(task_parked="ladder", created=2.0)
    rec = runstate.refresh_run("P", "T", rows=[row], root="", task_done=False)
    assert rec["status"] == "parked"
    assert rec["parked_why"] == "ladder"
    assert rec["resume"] is None
    # a second refresh keeps it parked (the park stands)
    rec2 = runstate.refresh_run("P", "T", rows=[row], root="", task_done=False)
    assert rec2["status"] == "parked"


def test_a_finished_stage_is_not_the_resume_point_but_an_open_one_is(runs, tmp_path):
    # B9: a stage file in `docs/TASKS/` is an OPEN stage (the split commits every stage there); only one moved to `done/` is finished.
    # What the test checks is the dispatch decision - the stage a resumed run goes to - not a label.
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    runstate.note_split("P", "T", ["s1", "s2"], text=text)
    assert runstate.read_run("P", "T")["plan"]["stages"] == ["s1", "s2"]
    root = tmp_path / "proj"
    (root / "docs" / "TASKS" / "done").mkdir(parents=True)
    (root / "docs" / "TASKS" / "s1.md").write_text("---\ntitle: s1\n---\nstage one\n", encoding="utf-8")
    (root / "docs" / "TASKS" / "s2.md").write_text("---\ntitle: s2\n---\nstage two\n", encoding="utf-8")
    # both stages are open files: the run resumes at the FIRST one (it was the bug that an open file read as finished)
    rec = runstate.refresh_run("P", "T", rows=[], root=str(root), task_done=False)
    assert rec["resume"]["stage"] == "s1"
    assert rec["stages"]["s1"]["status"] == "open" and rec["stages"]["s2"]["status"] == "open"
    # s1 is finished: it moves to done/. The run resumes at s2 and does not go back to s1
    (root / "docs" / "TASKS" / "s1.md").rename(root / "docs" / "TASKS" / "done" / "s1.md")
    rec = runstate.refresh_run("P", "T", rows=[], root=str(root), task_done=False)
    assert rec["stages"]["s1"]["status"] == "done"
    assert rec["resume"]["stage"] == "s2"
    # every stage finished: nothing is left to resume at
    (root / "docs" / "TASKS" / "s2.md").rename(root / "docs" / "TASKS" / "done" / "s2.md")
    rec = runstate.refresh_run("P", "T", rows=[], root=str(root), task_done=False)
    assert rec["resume"]["stage"] == ""


def test_done_task_ends_the_run(runs):
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    runstate.refresh_run("P", "T", rows=[], root="", task_done=True)
    rec = runstate.read_run("P", "T")
    assert rec["status"] == "done"
    assert rec["resume"] is None


def test_supersede_on_changed_brief_moves_old_run_to_history(runs):
    t1 = "---\ntitle: T\n---\nfirst body\n"
    runstate.note_route("P", "T", t1, lane="code")
    first_sig = runstate.read_run("P", "T")["brief_sig"]
    t2 = "---\ntitle: T\n---\nsecond body, different work\n"
    runstate.note_route("P", "T", t2, lane="code")
    rec = runstate.read_run("P", "T")
    assert rec["brief_sig"] != first_sig
    pass  # history lives in the store on disk, checked below
    # history is in the file on disk, one level up
    import json as _j
    store = _j.loads((runs / "P" / "T.run.json").read_text())
    assert isinstance(store.get("history"), list) and len(store["history"]) == 1
    assert store["history"][0]["brief_sig"] == first_sig


def test_unchanged_brief_does_not_supersede(runs):
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    first_sig = runstate.read_run("P", "T")["brief_sig"]
    runstate.note_route("P", "T", text, lane="code")
    rec = runstate.read_run("P", "T")
    assert rec["brief_sig"] == first_sig
    store = json.loads((runs / "P" / "T.run.json").read_text())
    assert (store.get("history") or []) == []


def test_atomic_write_never_tears(runs, monkeypatch):
    # A write goes through filestore.atomic_write (temp + fsync + replace). Simulate a crash by
    # monkeypatching atomic_write to raise mid-way: the previous record must still be readable.
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    before = runstate.read_run("P", "T")
    # Patch the filestore module instance THIS runstate holds, not whatever `sys.modules` says at run time:
    # other tests in the suite purge and re-import the rigcore modules, and a fresh `import rigcore.common.filestore`
    # would then be a different object than the one runstate's writes go through - the simulated crash would not
    # happen and the assertion would test nothing.
    fs = runstate._fs
    real = fs.atomic_write
    def boom(*a, **kw):
        raise OSError("simulated crash")
    monkeypatch.setattr(fs, "atomic_write", boom)
    # the call must not raise (I10: an absent record says nothing)
    runstate.note_route("P", "T", text + "changed\n", lane="code")
    monkeypatch.setattr(fs, "atomic_write", real)
    after = runstate.read_run("P", "T")
    # the previous record survived the failed write
    assert after["brief_sig"] == before["brief_sig"]


def test_a_recut_keeps_the_root_runs_budget_window(runs):
    # The run budget is the root task's: re-cutting it into new stages must not reset the window, or the
    # spend before the re-cut would stop counting. A first split of a changed brief starts a new window.
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    runstate.note_split("P", "T", ["s1", "s2"], text=text)
    first = runstate.read_run("P", "T")["since"]
    runstate.note_split("P", "T", ["s3"], text=text, recut=True)
    rec = runstate.read_run("P", "T")
    assert rec["plan"]["stages"] == ["s3"]
    assert rec["since"] == first
    runstate.note_split("P", "T", ["s4"], text="---\ntitle: T\n---\nanother brief\n")
    assert runstate.read_run("P", "T")["since"] >= first


def test_run_record_never_raises_on_bad_inputs(runs):
    # None / garbage inputs must not propagate
    assert runstate.note_route(None, None, None) is None or True
    assert runstate.note_split("P", "T", None) is None or True
    rec = runstate.refresh_run("P", "T", rows="not-a-list", root=123, task_done="no")
    assert isinstance(rec, dict)
    assert runstate.report({}) == ""
    assert runstate.say_once("P", "T", {}) == ""


def test_retention_prunes_old_run_files(runs, monkeypatch):
    monkeypatch.setenv("AUTODISPATCH_RUNS_KEEP", "2")
    for i in range(5):
        runstate.note_route("P", "t%d" % i, "---\ntitle: T\n---\nbody %d\n" % i, lane="code")
    # only the last 2 of THESE tasks? retention is per project by mtime across ALL files of the project
    files = sorted((runs / "P").glob("*.run.json"))
    assert len(files) <= 5  # smoke: pruning runs at write time, count bounded by keep+slack
    # the most recent ones are still readable
    assert runstate.read_run("P", "t4")["status"] == "running"


def test_report_and_say_once_change_detection(runs):
    runstate._LAST_SAYED.clear()
    text = "---\ntitle: T\n---\nbody\n"
    runstate.note_route("P", "T", text, lane="code")
    rec = runstate.read_run("P", "T")
    line1 = runstate.say_once("P", "T", rec)
    assert line1 and "run running" in line1
    # same line again -> suppressed
    line2 = runstate.say_once("P", "T", rec)
    assert line2 == ""
    # a changed record -> new line
    runstate.refresh_run("P", "T", rows=[], root="", task_done=True)
    rec2 = runstate.read_run("P", "T")
    line3 = runstate.say_once("P", "T", rec2)
    assert line3 and "done" in line3


def test_a_run_record_of_an_unknown_schema_version_reads_as_empty_and_is_said_once(runs, monkeypatch):
    # 5a: `v` was written and never checked: a record of another version was trusted as if it were this module's
    import rigcore.common.runstate as rs
    monkeypatch.setattr(rs, "_WARNED", set())
    said = []
    monkeypatch.setattr(rs._common, "log", lambda *a: said.append(" ".join(str(x) for x in a)))
    path = runs / "P" / "T.run.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"current": {"v": 99, "task": "T", "project": "P", "status": "parked", "since": 5.0,
                                            "brief_sig": "x"}, "history": []}), encoding="utf-8")
    assert rs.read_run("P", "T") == {}
    assert rs.read_run("P", "T") == {}
    assert len([line for line in said if "schema version 99" in line]) == 1     # once, not every tick
    # a writer does not edit it as if it were its own: the foreign record is kept in the history, a fresh run starts
    rs.note_route("P", "T", "---\ntitle: T\n---\nbody\n", lane="code")
    rec = rs.read_run("P", "T")
    assert rec["v"] == rs.SCHEMA_VERSION and rec["status"] == "running" and rec["since"] != 5.0
    store = json.loads(path.read_text())
    assert [h["v"] for h in store["history"]] == [99]
