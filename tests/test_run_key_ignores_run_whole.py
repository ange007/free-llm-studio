"""B1 remaining path: the splitter writes `run_whole:` itself when a plan comes back as one stage. That key must not move the run key
(`run_sig`), or the run restarts and the spend leaves the budget window. `brief_sig` keeps seeing it (an owner decision for its readers)."""
import pytest

import rigcore.common.runstate as runstate
import rigcore.common.taskfile as taskfile

OWNER = "---\ntitle: T\nfiles: a.py\n---\nDo the thing in a.py.\n"


@pytest.fixture
def runs(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    root.mkdir()
    monkeypatch.setenv("AUTODISPATCH_RUNS_DIR", str(root))
    return root


def _whole(text):
    return taskfile.set_fields(text, {taskfile.RUN_WHOLE: "2026-11-18 by the splitter (its plan was one stage)"})


def test_run_sig_ignores_run_whole_but_brief_sig_sees_it():
    assert taskfile.run_sig(_whole(OWNER)) == taskfile.run_sig(OWNER)
    assert taskfile.brief_sig(_whole(OWNER)) != taskfile.brief_sig(OWNER)


def test_a_task_the_splitter_marks_run_whole_keeps_its_run_and_since(runs):
    runstate.note_route("P", "T", OWNER, lane="code")
    first = runstate.read_run("P", "T")
    runstate.note_route("P", "T", _whole(OWNER), lane="code")
    assert runstate.ensure_run("P", "T", _whole(OWNER)) is False
    rec = runstate.read_run("P", "T")
    assert rec["since"] == first["since"]
    assert rec["brief_sig"] == first["brief_sig"]
